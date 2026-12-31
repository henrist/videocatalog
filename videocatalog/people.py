"""Who is where: named people, and groups of faces that are still waiting for a name.

people.json only holds what a person has said: which faces belong to which name. Everything else
follows from how alike the faces are, so new tapes find the people that are already named.
"""

import os
import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
from pydantic import BaseModel, Field

PEOPLE_FILE = "people.json"
MIN_QUALITY = 20
SAME_PERSON = 0.5  # as someone who has a name
SAME_GROUP = 0.42  # as each other, on average
MAYBE_SAME = 0.35
MIN_GROUP = 3
MAX_UNNAMED = 60


class FaceRef(BaseModel):
    """A face is known by its place, so it can be found again if faces are read anew."""

    tape: str
    time: float


class Person(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    faces: list[FaceRef] = Field(default_factory=list)
    not_faces: list[FaceRef] = Field(default_factory=list)


class People(BaseModel):
    version: int = 1
    people: list[Person] = Field(default_factory=list)
    ignored: list[FaceRef] = Field(default_factory=list)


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


def group_faces(vectors: np.ndarray, quality: np.ndarray, least: float) -> list[np.ndarray]:
    """Put alike faces together, starting from the clearest ones.

    Two groups are as alike as their faces are on average. Comparing one average face with another
    would make large groups look alike, and turn siblings into one person.
    """
    means = np.zeros((0, vectors.shape[1]), np.float32)
    members: list[list[int]] = []
    for i in np.argsort(-quality):
        alike = means @ vectors[i]
        if len(alike) and alike.max() >= least:
            g = int(alike.argmax())
            members[g].append(int(i))
            means[g] += (vectors[i] - means[g]) / len(members[g])
        else:
            means = np.vstack([means, vectors[i]])
            members.append([int(i)])
    while len(members) > 1:
        alike = means @ means.T
        np.fill_diagonal(alike, -1)
        a, b = np.unravel_index(alike.argmax(), alike.shape)
        if alike[a, b] < least:
            break
        size_a, size_b = len(members[a]), len(members[b])
        means[a] = (means[a] * size_a + means[b] * size_b) / (size_a + size_b)
        members[a] += members[b]
        del members[b]
        means = np.delete(means, b, 0)
    return [np.array(m) for m in sorted(members, key=len, reverse=True)]


@dataclass
class _Faces:
    sightings: list[Sighting]
    quality: np.ndarray
    vectors: np.ndarray

    def find(self, refs: list[FaceRef]) -> list[int]:
        """The numbers of the faces at these places."""
        found = []
        for ref in refs:
            near = [i for i, s in enumerate(self.sightings) if s.tape == ref.tape]
            if near:
                i = min(near, key=lambda i: abs(self.sightings[i].time - ref.time))
                if abs(self.sightings[i].time - ref.time) <= 1:
                    found.append(i)
        return found


def _read_faces(data_dir: Path) -> _Faces:
    sightings: list[Sighting] = []
    quality, vectors = [np.zeros(0, np.float32)], [np.zeros((0, 512), np.float32)]
    for path in sorted(data_dir.glob("*/faces.npz")):
        with np.load(path) as saved:
            places = zip(saved["spans"].tolist(), saved["best"].tolist(), strict=True)
            quality.append(saved["quality"])
            vectors.append(saved["vectors"].astype(np.float32))
        for i, ((start, end), time) in enumerate(places):
            tape = path.parent.name
            sightings.append(Sighting(tape=tape, start=start, end=end, time=time, face=i))
    return _Faces(sightings, np.concatenate(quality), np.concatenate(vectors))


def sort_faces(faces: _Faces, known: People) -> list[Group]:
    """Everyone with a name, then the largest groups without one."""
    count = len(faces.sightings)
    owner = np.full(count, -1)
    alike = np.full((len(known.people), count), -1, np.float32)
    given = [faces.find(p.faces) for p in known.people]
    for n, (person, own) in enumerate(zip(known.people, given, strict=True)):
        if own:
            # One face alone may look like a sibling, so ask for a few that agree.
            every = np.sort(faces.vectors[own] @ faces.vectors.T, axis=0)
            alike[n] = every[-3:].mean(0)
        alike[n, faces.find(person.not_faces)] = -1
    if len(alike) and count:
        owner = np.where(alike.max(0) >= SAME_PERSON, alike.argmax(0), -1)
    for n, own in enumerate(given):
        owner[own] = n

    def group(members: np.ndarray, name: str | None, maybe: str | None = None) -> Group:
        best = members[np.argsort(-faces.quality[members])]
        return Group(name=name, maybe=maybe, faces=[faces.sightings[i] for i in best])

    named = [group(np.flatnonzero(owner == n), p.name) for n, p in enumerate(known.people)]
    left = np.flatnonzero((owner == -1) & (faces.quality >= MIN_QUALITY))
    ignored = set(faces.find(known.ignored))
    unnamed = []
    for members in group_faces(faces.vectors[left], faces.quality[left], SAME_GROUP):
        found = left[members]
        if len(found) < MIN_GROUP or ignored & set(found.tolist()):
            continue
        maybe = None
        if len(alike):
            closest = np.median(alike[:, found], axis=1)
            if closest.max() >= MAYBE_SAME:
                maybe = known.people[int(closest.argmax())].name
        unnamed.append(group(found, None, maybe))
    return named + unnamed[:MAX_UNNAMED]


@dataclass
class PeopleIndex:
    data_dir: Path
    _stamp: tuple = ()
    _faces: _Faces | None = None
    _groups: list[Group] | None = None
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
            files = self.data_dir.glob("*/faces.npz")
            stamp = tuple(sorted((str(f), f.stat().st_mtime_ns) for f in files))
            if self._faces is None or stamp != self._stamp:
                self._faces, self._stamp, self._groups = _read_faces(self.data_dir), stamp, None
            if self._groups is None:
                self._groups = sort_faces(self._faces, self._read())
            return self._groups

    def _change(self, change: Callable[[People], None]) -> list[Group]:
        with self._lock:
            people = self._read()
            change(people)
            tmp = self._path.with_suffix(".tmp")
            tmp.write_text(people.model_dump_json(indent=2))
            os.replace(tmp, self._path)
            self._groups = None
        return self.groups()

    def name(self, name: str, faces: list[FaceRef]) -> list[Group]:
        """Say that these faces are this person. Whatever was said about them before is dropped."""

        def change(known: People) -> None:
            for person in known.people:
                person.faces = [f for f in person.faces if f not in faces]
            person = next((p for p in known.people if p.name == name), None)
            if not person:
                person = Person(name=name)
                known.people.append(person)
            person.faces += faces
            person.not_faces = [f for f in person.not_faces if f not in faces]
            known.people = [p for p in known.people if p.faces]

        return self._change(change)

    def reject(self, name: str, faces: list[FaceRef]) -> list[Group]:
        """Say that these faces are not this person."""

        def change(known: People) -> None:
            for person in known.people:
                if person.name == name:
                    person.faces = [f for f in person.faces if f not in faces]
                    person.not_faces += [f for f in faces if f not in person.not_faces]

        return self._change(change)

    def ignore(self, faces: list[FaceRef]) -> list[Group]:
        """Never ask who these are again."""
        return self._change(lambda known: known.ignored.extend(faces))
