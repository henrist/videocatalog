"""Who is where: named people, and groups of faces that are still waiting for a name.

people.json only holds what a person has said: which faces belong to which name. Everything else
follows from how alike the faces are, so new tapes find the people that are already named.
"""

import base64
import os
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal, Self
from uuid import uuid4

import numpy as np
from pydantic import BaseModel, Field, model_validator

from .arrays import load_arrays

PEOPLE_FILE = "people.json"
MIN_QUALITY = 20
CLEAR_QUALITY = 100  # blurry faces of different people may look alike
SAME_PERSON = 0.5  # as someone who has a name
SAME_FACE = 0.8  # when the same moment is read again
SAME_GROUP = 0.42  # as each other, on average
MAYBE_SAME = 0.35
MIN_GROUP = 3
MAX_UNNAMED = 60


class FaceRef(BaseModel):
    """A face in the app."""

    tape: str
    time: float
    face: int


class SavedFace(BaseModel):
    """A face as it is remembered. Numbers change when faces are read anew, but looks do not."""

    tape: str
    time: float
    look: str  # the vector, as base64 of 512 half-precision numbers


class Person(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    faces: list[SavedFace] = Field(default_factory=list)
    not_faces: list[SavedFace] = Field(default_factory=list)


class People(BaseModel):
    version: int = 1
    people: list[Person] = Field(default_factory=list)
    ignored: list[SavedFace] = Field(default_factory=list)


class Sighting(BaseModel):
    tape: str
    start: float
    end: float
    time: float  # the best picture
    face: int  # its number in faces.zip


class Group(BaseModel):
    name: str | None
    maybe: str | None = None  # the named person they look most like
    faces: list[Sighting]  # the best pictures first


class Change(BaseModel):
    """Who some faces are, or are not, or that nobody should ask about them again."""

    action: Literal["name", "reject", "ignore"]
    name: str = Field(default="", max_length=80)
    faces: list[FaceRef] = Field(min_length=1, max_length=500)

    @model_validator(mode="after")
    def has_name(self) -> Self:
        self.name = self.name.strip()
        if self.action != "ignore" and not self.name:
            raise ValueError("A name is needed")
        return self


class Answer(BaseModel):
    groups: list[Group]
    id: str  # to undo this


class OutdatedError(Exception):
    """What the app showed has changed since."""


def group_faces(vectors: np.ndarray, quality: np.ndarray, least: float) -> list[np.ndarray]:
    """Put alike faces together, starting from the clearest ones.

    Two groups are as alike as their faces are on average. Comparing one average face with another
    would make large groups look alike, and turn siblings into one person.
    """
    means = np.empty_like(vectors)
    sizes = np.zeros(len(vectors))
    owner = np.empty(len(vectors), int)
    count = 0
    order = np.argsort(-quality)
    for start in range(0, len(order), 256):
        some = vectors[order[start : start + 256]]
        # Compared all at once, which is faster, and again with each group that changes.
        alike = np.full((len(some), count + len(some)), -1, np.float32)
        alike[:, :count] = some @ means[:count].T
        for n, vector in enumerate(some):
            g = int(alike[n].argmax())
            if alike[n, g] < least:
                g = count
                count += 1
                means[g] = 0
            sizes[g] += 1
            means[g] += (vector - means[g]) / sizes[g]
            alike[n + 1 :, g] = some[n + 1 :] @ means[g]
            owner[order[start + n]] = g
    means, sizes = means[:count], sizes[:count]

    # Merging all pairs that are closest to each other gives the same groups as one pair at a time.
    closest, alike = _closest(means, np.arange(len(means)))
    while len(means) > 1:
        every = np.arange(len(means))
        a = every[(alike >= least) & (closest[closest] == every) & (every < closest)]
        if not len(a):
            break
        b = closest[a]
        total = sizes[a] + sizes[b]
        means[a] = (means[a] * sizes[a, None] + means[b] * sizes[b, None]) / total[:, None]
        sizes[a] = total
        left = np.delete(every, b)
        number = np.empty(len(every), int)
        number[left] = np.arange(len(left))
        number[b] = number[a]
        owner, means, sizes = number[owner], means[left], sizes[left]
        # Only those that were merged, or were closest to one that was, have a new closest. A merged
        # group is never more like a third one than the more alike of its two halves was.
        stale = np.isin(closest, np.concatenate([a, b])) | np.isin(every, a)
        closest, alike, stale = number[closest[left]], alike[left], np.flatnonzero(stale[left])
        closest[stale], alike[stale] = _closest(means, stale)
    in_order = np.argsort(owner, kind="stable")
    groups = np.split(in_order, np.cumsum(np.bincount(owner))[:-1])
    return [np.array(g) for g in sorted(groups, key=len, reverse=True)]


def _closest(
    means: np.ndarray, some: np.ndarray, step: int = 4096
) -> tuple[np.ndarray, np.ndarray]:
    """For some of the groups, which other group is most like each, and how much."""
    closest, best = np.empty(len(some), int), np.empty(len(some), np.float32)
    for start in range(0, len(some), step):
        part = some[start : start + step]
        alike = means[part] @ means.T
        rows = np.arange(len(part))
        alike[rows, part] = -1
        closest[start : start + step] = found = alike.argmax(1)
        best[start : start + step] = alike[rows, found]
    return closest, best


@dataclass
class _Faces:
    sightings: list[Sighting]
    quality: np.ndarray
    vectors: np.ndarray
    groups: list[np.ndarray]  # of faces clear enough to tell who it is
    by_tape: dict[str, tuple[int, np.ndarray]]  # the first number, and the times, on each tape

    def find(self, saved: list[SavedFace]) -> list[int]:
        """The numbers of remembered faces, for those that are still there."""
        found = []
        for face in saved:
            first, times = self.by_tape.get(face.tape, (0, np.zeros(0)))
            near = first + np.flatnonzero(np.abs(times - face.time) <= 1)
            if len(near):
                look = np.frombuffer(base64.b64decode(face.look), np.float16).astype(np.float32)
                alike = self.vectors[near] @ look
                if alike.max() >= SAME_FACE:
                    found.append(int(near[alike.argmax()]))
        return found

    def remember(self, refs: list[FaceRef]) -> list[SavedFace]:
        wanted = {(r.tape, r.face, round(r.time, 1)) for r in refs}
        found = [
            SavedFace(
                tape=s.tape,
                time=s.time,
                look=base64.b64encode(v.astype(np.float16).tobytes()).decode(),
            )
            for s, v in zip(self.sightings, self.vectors, strict=True)
            if (s.tape, s.face, round(s.time, 1)) in wanted
        ]
        if len(found) < len(wanted):
            raise OutdatedError
        return found


def _read_faces(data_dir: Path) -> _Faces:
    sightings: list[Sighting] = []
    quality, vectors = [np.zeros(0, np.float32)], [np.zeros((0, 512), np.float32)]
    by_tape = {}
    for path, saved in load_arrays(sorted(data_dir.glob("*/faces.npz"))):
        with saved:
            places = zip(saved["spans"].tolist(), saved["best"].tolist(), strict=True)
            quality.append(saved["quality"])
            vectors.append(saved["vectors"].astype(np.float32))
            by_tape[path.parent.name] = (len(sightings), saved["best"])
        for i, ((start, end), time) in enumerate(places):
            tape = path.parent.name
            sightings.append(Sighting(tape=tape, start=start, end=end, time=time, face=i))
    all_quality, all_vectors = np.concatenate(quality), np.concatenate(vectors)
    clear = np.flatnonzero(all_quality >= MIN_QUALITY)
    groups = group_faces(all_vectors[clear], all_quality[clear], SAME_GROUP)
    return _Faces(sightings, all_quality, all_vectors, [clear[g] for g in groups], by_tape)


def sort_faces(faces: _Faces, known: People) -> list[Group]:
    """Everyone with a name, then groups without one.

    Those seen clearly on many tapes come first. Someone seen a lot on one tape is often from
    television.
    """
    count = len(faces.sightings)
    owner = np.full(count, -1)
    alike = np.full((len(known.people), count), -1, np.float32)
    given = [faces.find(p.faces) for p in known.people]
    refused = [set(faces.find(p.not_faces)) for p in known.people]
    for n, own in enumerate(given):
        if own:
            # One face alone may look like a sibling, so ask for a few that agree.
            every = np.sort(faces.vectors[own] @ faces.vectors.T, axis=0)
            alike[n] = every[-3:].mean(0)
        alike[n, list(refused[n])] = -1
    if len(alike) and count:
        owner = np.where(alike.max(0) >= SAME_PERSON, alike.argmax(0), -1)
    for n, own in enumerate(given):
        owner[own] = n

    def group(members: np.ndarray, name: str | None, maybe: str | None = None) -> Group:
        best = members[np.argsort(-faces.quality[members])]
        return Group(name=name, maybe=maybe, faces=[faces.sightings[i] for i in best])

    named = [group(np.flatnonzero(owner == n), p.name) for n, p in enumerate(known.people)]
    ignored = set(faces.find(known.ignored))
    unnamed: list[tuple[int, Group]] = []
    for members in faces.groups:
        found = members[owner[members] == -1]
        if len(found) < MIN_GROUP or ignored & set(members.tolist()):
            continue
        maybe = None
        if len(alike):
            closest = np.median(alike[:, found], axis=1)
            # Do not ask again when the answer was no for some of them.
            closest[[bool(no & set(found.tolist())) for no in refused]] = -1
            if closest.max() >= MAYBE_SAME:
                maybe = known.people[int(closest.argmax())].name
        clear = found[faces.quality[found] >= CLEAR_QUALITY]
        tapes = len({faces.sightings[i].tape for i in clear})
        unnamed.append((tapes, group(found, None, maybe)))
    unnamed.sort(key=lambda u: (u[0], len(u[1].faces)), reverse=True)
    return named + [g for _, g in unnamed[:MAX_UNNAMED]]


@dataclass
class PeopleIndex:
    data_dir: Path
    _stamp: tuple = ()
    _faces: _Faces | None = None
    _groups: list[Group] | None = None
    _last: tuple[str, str, str] | None = None  # the last answer, and people.json before and after
    _lock: threading.Lock = field(default_factory=threading.Lock)

    @property
    def _path(self) -> Path:
        return self.data_dir / PEOPLE_FILE

    def _read(self) -> People:
        if not self._path.exists():
            return People()
        return People.model_validate_json(self._path.read_text())

    def groups(self) -> list[Group]:
        with self._lock:
            return self._sorted()

    def _load(self) -> _Faces:
        files = self.data_dir.glob("*/faces.npz")
        stamp = tuple(sorted((str(f), f.stat().st_mtime_ns) for f in files))
        if self._faces is None or stamp != self._stamp:
            self._faces, self._stamp, self._groups = _read_faces(self.data_dir), stamp, None
        return self._faces

    def _sorted(self) -> list[Group]:
        faces = self._load()
        if self._groups is None:
            self._groups = sort_faces(faces, self._read())
        return self._groups

    def apply(self, changes: list[Change]) -> Answer:
        """Save all that one answer says, or nothing."""
        with self._lock:
            known = self._read()
            for change in changes:
                faces = self._load().remember(change.faces)
                if change.action == "name":
                    self._name(known, change.name, faces)
                elif change.action == "reject":
                    self._reject(known, change.name, faces)
                else:
                    known.ignored += faces
            before = self._path.read_text() if self._path.exists() else People().model_dump_json()
            after = known.model_dump_json(indent=2)
            self._write(after)
            self._last = (uuid4().hex, before, after)
            return Answer(groups=self._sorted(), id=self._last[0])

    def undo(self, answer: str) -> list[Group]:
        """Take back the last answer, if it is this one."""
        with self._lock:
            last, before, after = self._last or (None, "", "")
            if last != answer or self._path.read_text() != after:
                raise OutdatedError
            self._write(before)
            self._last = None
            return self._sorted()

    def _write(self, text: str) -> None:
        tmp = self._path.with_suffix(".tmp")
        tmp.write_text(text)
        os.replace(tmp, self._path)
        self._groups = None

    def _without(self, saved: list[SavedFace], gone: list[SavedFace]) -> list[SavedFace]:
        """Compared by who they are now, since a face read anew is not saved exactly alike."""
        faces = self._load()
        numbers = set(faces.find(gone))
        return [f for f in saved if not numbers & set(faces.find([f]))]

    def _name(self, known: People, name: str, faces: list[SavedFace]) -> None:
        """These faces are this person, whoever they were before."""
        for person in known.people:
            person.faces = self._without(person.faces, faces)
        person = next((p for p in known.people if p.name == name), None)
        if not person:
            person = Person(name=name)
            known.people.append(person)
        person.faces += faces
        person.not_faces = self._without(person.not_faces, faces)
        known.people = [p for p in known.people if p.faces or p.not_faces]

    def _reject(self, known: People, name: str, faces: list[SavedFace]) -> None:
        """These faces are not this person."""
        for person in known.people:
            if person.name == name:
                person.faces = self._without(person.faces, faces)
                person.not_faces += [f for f in faces if f not in person.not_faces]
