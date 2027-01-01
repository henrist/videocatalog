import { useMemo, useState } from "react"
import { yearOf } from "../dates"
import { toScenes } from "../looks"
import {
  changePeople,
  faceUrl,
  type Group,
  type Sighting,
  undoPeople,
  useNamed,
  usePeople,
  usePerson,
} from "../people"
import { navigate, notify, play, useLibrary } from "../store"
import { Button, go, PlayButtons, Scenes } from "../ui"

export const Face = ({ face }: { face: Sighting }) => (
  <img loading="lazy" alt="" src={faceUrl(face)} />
)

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
          <div className="title-row">
            <div>
              <h2>Who are they?</h2>
              <p>Name someone once, and they are found on all tapes.</p>
            </div>
            <Button primary icon="people" onClick={() => navigate("/ask")}>
              Name them one by one
            </Button>
          </div>
          <div className="unnamed">
            {unnamed.map((g) => {
              const first = g.faces[0] as Sighting
              return (
                <a
                  key={`${first.tape}/${first.face}`}
                  href={`/ask?first=${first.tape}/${first.face}`}
                  onClick={go}
                >
                  {g.faces.slice(0, 4).map((f) => (
                    <Face key={`${f.tape}/${f.face}`} face={f} />
                  ))}
                  <small>{g.maybe ? `${g.maybe}?` : `Seen ${g.faces.length} times`}</small>
                </a>
              )
            })}
          </div>
        </section>
      )}
    </div>
  )
}

export function PersonPage({ name }: { name: string }) {
  const lib = useLibrary()
  const loaded = usePeople()
  const { faces, scenes } = usePerson(name)
  const [wrong, setWrong] = useState<Sighting[]>([])
  const [saving, setSaving] = useState(false)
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
                  disabled={saving}
                  onClick={async () => {
                    setSaving(true)
                    const saved = await changePeople({ action: "reject", faces: wrong, name })
                    setSaving(false)
                    if (!saved) return
                    notify(`Not ${name}`, () => undoPeople(saved))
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
