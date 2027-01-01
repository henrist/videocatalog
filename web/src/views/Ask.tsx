import { type FormEvent, useEffect, useMemo, useRef, useState } from "react"
import { yearOf } from "../dates"
import { Icon } from "../icons"
import { type Scene, toScenes } from "../looks"
import {
  type Change,
  changePeople,
  type Group,
  type Sighting,
  undoPeople,
  usePeople,
} from "../people"
import { navigate, notify, play, useLibrary } from "../store"
import { Button, Frames, go } from "../ui"
import { Face } from "./People"

const SHOWN = 12
/** The best faces are enough to recognize the rest by. */
const ENOUGH = 40

const idOf = (f: Sighting | undefined) => `${f?.tape}/${f?.face}`
const keyOf = (g: Group) => idOf(g.faces[0])

/** The best faces, from as many tapes as possible, so that a mix of people shows. */
function spread(faces: Sighting[], count: number): Sighting[] {
  const tapes = new Set<string>()
  const first = faces.filter((f) => !tapes.has(f.tape) && tapes.add(f.tape))
  return [...new Set([...first, ...faces])].slice(0, count)
}

/** One question at a time about who someone is. */
export function Ask({ start }: { start: string | null }) {
  const groups = usePeople()
  const [done, setDone] = useState<string[]>([])
  // A face in the group that is asked about, since answers to earlier ones may change the groups.
  const [current, setCurrent] = useState<string | null>(null)
  const waiting = useMemo(
    () => (groups ?? []).filter((g) => !g.name && !done.includes(keyOf(g))),
    [groups, done],
  )
  const group =
    waiting.find((g) => g.faces.some((f) => idOf(f) === current)) ??
    waiting.find((g) => keyOf(g) === start) ??
    waiting[0]
  const key = group?.faces.some((f) => idOf(f) === current) ? current : group && keyOf(group)
  useEffect(() => setCurrent(key ?? null), [key])

  const next = () => {
    if (group) setDone([...done, keyOf(group)])
    setCurrent(null)
  }
  const back = (to: Group) => {
    setDone((d) => d.filter((k) => k !== keyOf(to)))
    setCurrent(keyOf(to))
  }

  const named = (groups ?? []).filter((g) => g.name && g.faces.length)
  return (
    <div className="ask">
      <header>
        <a className="round" href="/people" onClick={go} aria-label="Back to people">
          <Icon name="close" />
        </a>
        <p>
          {groups && `${named.length} named`}
          {waiting.length > 0 && ` · ${waiting.length} left`}
        </p>
      </header>
      {group ? (
        <Question key={key} group={group} named={named} onNext={next} onBack={back} />
      ) : (
        <div className="asked">
          <h1>{groups ? "That was everyone" : "Sorting the faces…"}</h1>
          {groups && (
            <Button primary onClick={() => navigate("/people")}>
              See the people
            </Button>
          )}
        </div>
      )}
    </div>
  )
}

function Question({
  group,
  named,
  onNext,
  onBack,
}: {
  group: Group
  named: Group[]
  onNext: () => void
  onBack: (to: Group) => void
}) {
  const lib = useLibrary()
  const [name, setName] = useState("")
  const [declined, setDeclined] = useState<string | null>(null)
  // Not while a name is being typed, since an answer to an earlier question may bring a suggestion.
  const maybe = name || group.maybe === declined ? null : group.maybe
  const [dimmed, setDimmed] = useState<string[]>([])
  const field = useRef<HTMLInputElement>(null)
  const shown = useMemo(() => spread(group.faces, SHOWN), [group])
  const others = shown.filter((f) => dimmed.includes(idOf(f)))
  const scenes = useMemo(() => toScenes(lib, shown), [lib, shown])
  const typed = name.trim().toLowerCase()
  const people = named.map((g) => g.name as string)
  const known = typed ? [...new Set([...people, ...lib.tags.keys()])] : people
  const fits = known.filter((n) => n.toLowerCase().includes(typed))
  const yearly = useMemo(
    () =>
      new Map(
        shown.map((f) => {
          const when = toScenes(lib, [f])[0]?.clip.when
          return [f, when ? yearOf(when) : null]
        }),
      ),
    [lib, shown],
  )
  const years = [...yearly.values()].filter((y) => y !== null)
  const [from, to] = [Math.min(...years), Math.max(...years)]

  const answer = async (text: string, changes: Change[], again: () => void) => {
    notify(text) // in place of the last one, whose Undo no longer works
    const state = await changePeople(...changes)
    if (!state) return again()
    notify(text, async () => {
      if (await undoPeople(state)) again()
    })
  }
  const settle = (text: string, ...changes: Change[]) => {
    onNext()
    answer(text, changes, () => onBack(group))
  }
  const say = (as: string) => {
    if (!as.trim()) return
    // With someone else among them, only trust the faces that were looked at.
    const same = others.length
      ? shown.filter((f) => !others.includes(f))
      : [...new Set([...shown, ...group.faces])].slice(0, ENOUGH)
    const person = as.trim()
    const named: Change = { action: "name", faces: same, name: person }
    if (others.length) settle(person, named, { action: "reject", faces: others, name: person })
    else settle(person, named)
  }
  const no = () => {
    if (!maybe) return
    const faces = shown.filter((f) => !others.includes(f))
    setDeclined(maybe)
    answer(`Not ${maybe}`, [{ action: "reject", faces, name: maybe }], () => {
      setDeclined(null)
      onBack(group)
    })
  }
  const toggle = (face: Sighting) => {
    if (others.includes(face)) setDimmed(dimmed.filter((id) => id !== idOf(face)))
    else if (others.length < shown.length - 1) setDimmed([...dimmed, idOf(face)])
  }
  const watch = (at: Scene | undefined) =>
    at &&
    play(
      scenes.map((s) => s.clip),
      scenes.indexOf(at),
      "Who is this?",
      at.time,
    )

  useEffect(() => {
    const down = (e: KeyboardEvent) => {
      if (e.repeat || e.metaKey || e.ctrlKey || document.body.classList.contains("playing")) return
      if ((e.target as HTMLElement).closest("input")) return
      const action = { y: maybe && (() => say(maybe)), n: maybe && no, s: onNext }[e.key]
      if (!action) return
      e.preventDefault()
      e.stopImmediatePropagation()
      action()
    }
    addEventListener("keydown", down, true)
    return () => removeEventListener("keydown", down, true)
  })

  return (
    <div className="question">
      <div className="seen">
        <div className="allfaces">
          {shown.map((f) => (
            <button
              key={idOf(f)}
              type="button"
              aria-label="Someone else"
              aria-pressed={others.includes(f)}
              onClick={() => toggle(f)}
            >
              <Face face={f} />
              <small>{yearly.get(f)}</small>
            </button>
          ))}
        </div>
        <p>
          {others.length
            ? "The dimmed ones are left out."
            : "Is someone else among them? Tap their face."}
        </p>
      </div>

      <div className="answer">
        <h1>{maybe ? `Is this ${maybe}?` : "Who is this?"}</h1>
        <p>
          Seen {group.faces.length} times
          {years.length > 0 && (from === to ? `, in ${from}` : `, ${from} to ${to}`)}
        </p>
        {maybe ? (
          <div className="yesno">
            <Button primary icon="check" onClick={() => say(maybe)}>
              Yes
            </Button>
            <Button icon="close" onClick={no}>
              No
            </Button>
          </div>
        ) : (
          <form
            onSubmit={(e: FormEvent) => {
              e.preventDefault()
              say(name)
            }}
          >
            <div className="pair">
              <input
                ref={field}
                value={name}
                onChange={(e) => setName(e.target.value)}
                placeholder="Name"
                aria-label="Name"
                autoComplete="off"
                autoCapitalize="words"
                enterKeyHint="done"
              />
              <Button type="submit" primary disabled={!name.trim()}>
                Save
              </Button>
            </div>
            {fits.length > 0 && (
              <div className="tags">
                {fits.slice(0, 12).map((n) => (
                  <button key={n} type="button" className="tag" onClick={() => say(n)}>
                    {n}
                  </button>
                ))}
              </div>
            )}
          </form>
        )}
        <div className="rest">
          <Button icon="next" onClick={onNext}>
            Skip
          </Button>
          <Button
            icon="hide"
            onClick={() =>
              settle("Will not ask again", { action: "ignore", faces: group.faces.slice(0, 1) })
            }
          >
            Do not ask again
          </Button>
        </div>
        <h2>Where they were seen</h2>
        <div className="where">
          {scenes.slice(0, 4).map((s) => (
            <button key={`${s.clip.key}/${s.time}`} type="button" onClick={() => watch(s)}>
              <Frames clip={s.clip} at={s.time} scrub={false} />
              <small>{s.clip.when?.text}</small>
            </button>
          ))}
        </div>
      </div>
    </div>
  )
}
