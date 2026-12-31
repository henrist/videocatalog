import { type FormEvent, useMemo, useState } from "react"
import { yearOf } from "../dates"
import { toScenes } from "../looks"
import {
  changePeople,
  faceUrl,
  type Group,
  type Sighting,
  useNamed,
  usePeople,
  usePerson,
} from "../people"
import { navigate, play, useLibrary } from "../store"
import { Button, go, PlayButtons, Scenes } from "../ui"

const Face = ({ face }: { face: Sighting }) => <img loading="lazy" alt="" src={faceUrl(face)} />

/** Named people, each opening their page. */
export function Persons({ groups }: { groups: Group[] }) {
  if (!groups.length) return null
  return (
    <div className="people">
      {groups.map((g) => (
        <a key={g.name} href={`/person/${encodeURIComponent(g.name ?? "")}`} onClick={go}>
          {g.faces[0] && <Face face={g.faces[0]} />}
          <b>{g.name}</b>
        </a>
      ))}
    </div>
  )
}

/** Faces to choose the wrong ones from. */
function FaceGrid({
  faces,
  wrong,
  onChange,
}: {
  faces: Sighting[]
  wrong: Sighting[]
  onChange: (wrong: Sighting[]) => void
}) {
  return (
    <div className="allfaces">
      {faces.map((f) => (
        <button
          key={`${f.tape}/${f.face}`}
          type="button"
          aria-label="Someone else"
          aria-pressed={wrong.includes(f)}
          onClick={() => onChange(wrong.includes(f) ? wrong.filter((x) => x !== f) : [...wrong, f])}
        >
          <Face face={f} />
        </button>
      ))}
    </div>
  )
}

export function People() {
  const groups = usePeople()
  const named = useNamed()
  if (!groups)
    return (
      <div className="page" aria-busy="true">
        <h1>People</h1>
        <p className="notice">Sorting the faces…</p>
      </div>
    )
  const unnamed = groups.filter((g) => !g.name)
  return (
    <div className="page">
      <h1>People</h1>
      {!groups.length && (
        <p className="notice">No faces have been found yet. The faces command looks for them.</p>
      )}
      <Persons groups={named} />
      {unnamed.length > 0 && (
        <section className="block">
          <h2>Who is this?</h2>
          <p>Name someone once, and they are found on all tapes.</p>
          <div className="unnamed">
            {unnamed.map((g) => (
              <Unnamed key={`${g.faces[0]?.tape}/${g.faces[0]?.face}`} group={g} />
            ))}
          </div>
        </section>
      )}
    </div>
  )
}

function Unnamed({ group }: { group: Group }) {
  const lib = useLibrary()
  const groups = usePeople()
  const [name, setName] = useState("")
  const [saving, setSaving] = useState(false)
  const [others, setOthers] = useState<Sighting[]>([])
  // The best faces are enough to recognize the rest by.
  const shown = group.faces.slice(0, 8)
  const known = useMemo(
    () => new Set([...(groups ?? []).flatMap((g) => g.name ?? []), ...lib.tags.keys()]),
    [groups, lib],
  )
  const save = async (as: string) => {
    if (!as.trim()) return
    setSaving(true)
    // With someone else among them, only trust the faces that were looked at.
    const same = others.length ? shown.filter((f) => !others.includes(f)) : group.faces.slice(0, 40)
    await changePeople("name", same, as.trim())
    if (others.length) await changePeople("reject", others, as.trim())
    setOthers([])
    setSaving(false)
  }
  const watch = () => {
    const scenes = toScenes(lib, group.faces)
    play(
      scenes.map((s) => s.clip),
      0,
      "Who is this?",
      scenes[0]?.time,
    )
  }
  return (
    <form
      className="who"
      aria-busy={saving}
      onSubmit={(e: FormEvent) => {
        e.preventDefault()
        save(name)
      }}
    >
      <FaceGrid faces={shown} wrong={others} onChange={setOthers} />
      {group.maybe && (
        <Button primary icon="check" onClick={() => save(group.maybe ?? "")}>
          It is {group.maybe}
        </Button>
      )}
      <div className="pair">
        <input
          value={name}
          onChange={(e) => setName(e.target.value)}
          list="known-people"
          placeholder={group.maybe ? "Someone else" : "Name"}
          aria-label="Name"
        />
        <Button type="submit" disabled={!name.trim() || saving}>
          Save
        </Button>
        <Button
          icon="close"
          aria-label="Do not ask about this person"
          title="Do not ask about this person"
          onClick={() => changePeople("ignore", group.faces.slice(0, 1))}
        />
      </div>
      <datalist id="known-people">
        {[...known].map((n) => (
          <option key={n} value={n} />
        ))}
      </datalist>
      <div className="tools-row">
        <small>
          {others.length
            ? "The dimmed ones are left out"
            : `Seen ${group.faces.length} times. Tap those that are someone else.`}
        </small>
        <Button icon="play" onClick={watch}>
          Watch
        </Button>
      </div>
    </form>
  )
}

export function PersonPage({ name }: { name: string }) {
  const lib = useLibrary()
  const loaded = usePeople()
  const { faces, scenes } = usePerson(name)
  const [wrong, setWrong] = useState<Sighting[]>([])
  const clips = scenes.map((s) => s.clip)

  // Faces come with the best first, so the first of every year is that year's best.
  const years = useMemo(() => {
    const found = new Map<number, Sighting>()
    for (const face of faces) {
      const [scene] = toScenes(lib, [face])
      const year = scene?.clip.when && yearOf(scene.clip.when)
      if (year && !found.has(year)) found.set(year, face)
    }
    return [...found].sort((a, b) => a[0] - b[0])
  }, [faces, lib])

  if (!loaded) return <div className="page" aria-busy="true" />
  return (
    <div className="page">
      <div className="title-row">
        <div>
          <h1>{name}</h1>
          <p>In {clips.length} clips</p>
        </div>
        <div className="actions">
          <PlayButtons clips={clips} name={name} label="Play all" />
        </div>
      </div>
      {years.length > 1 && (
        <section className="block">
          <h2>Through the years</h2>
          <div className="people">
            {years.map(([year, face]) => (
              <button
                key={year}
                type="button"
                onClick={() => {
                  const index = scenes.findIndex((s) => s.clip.when && yearOf(s.clip.when) === year)
                  play(clips, index, name, scenes[index]?.time)
                }}
              >
                <Face face={face} />
                <b>{year}</b>
              </button>
            ))}
          </div>
        </section>
      )}
      <Scenes title="Scenes" scenes={scenes} name={name} />
      {faces.length > 0 && (
        <section className="block">
          <div className="title-row">
            <h2>Every face</h2>
            <div className="actions">
              {wrong.length ? (
                <Button
                  primary
                  onClick={async () => {
                    await changePeople("reject", wrong, name)
                    setWrong([])
                    if (wrong.length === faces.length) navigate("/people")
                  }}
                >
                  These {wrong.length} are not {name}
                </Button>
              ) : (
                <p>Choose the ones that are someone else.</p>
              )}
            </div>
          </div>
          <FaceGrid faces={faces.slice(0, 300)} wrong={wrong} onChange={setWrong} />
        </section>
      )}
    </div>
  )
}
