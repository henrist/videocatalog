import { useEffect, useMemo, useState } from "react"
import { formatHours, yearOf } from "../dates"
import { Icon } from "../icons"
import { toScenes, useList } from "../looks"
import { best, shuffled, tapeTitle, totalLength, watchable } from "../model"
import { useNamed, usePeople } from "../people"
import { useResumable } from "../resume"
import { useQuestions } from "../said"
import { navigate, play, useLibrary } from "../store"
import type { Clip } from "../types"
import { Button, ClipCard, EventCard, Frames, go, Row, TagLink } from "../ui"
import { loadSeen } from "../watched"
import { Persons } from "./People"
import type { Theme } from "./Search"
import { YearBars } from "./Years"

export const caption = (c: Clip) => c.title ?? (c.tags.join(", ") || tapeTitle(c.tape))

/** Clips that open with someone who is seen often, or null while that is being looked up. */
function useFriendly(clips: Clip[]): Clip[] | null {
  const people = usePeople()
  const [late, setLate] = useState(false)
  useEffect(() => {
    const timer = setTimeout(() => setLate(true), 1500)
    return () => clearTimeout(timer)
  }, [])
  return useMemo(() => {
    if (!people) return late ? clips : null
    const faces = Map.groupBy(
      people.flatMap((g) => g.faces),
      (f) => f.tape,
    )
    const friendly = clips.filter(({ tape, poster }) =>
      faces.get(tape.id)?.some((f) => poster !== null && Math.abs(f.time - poster) < 3),
    )
    return friendly.length > 20 ? friendly : clips
  }, [people, late, clips])
}

function Hero({ pool }: { pool: Clip[] }) {
  const [picks] = useState(() => shuffled(best(pool, 400)))
  const [n, setN] = useState(0)
  const clip = picks[n % picks.length]
  if (!clip) return null
  const middle = Math.max(
    clip.start,
    (clip.poster ?? clip.start + Math.min(20, (clip.end - clip.start) * 0.3)) - 1,
  )
  const src = clip.file
    ? `/media/clips/${clip.tape.id}/${clip.file}#t=${(middle - clip.start).toFixed(1)}`
    : `/media/tapes/${clip.tape.id}.mp4#t=${middle.toFixed(1)}`
  return (
    <section className="hero">
      <Frames clip={clip} scrub={false} />
      <video key={clip.key} src={src} autoPlay muted loop playsInline />
      <div className="hero-text">
        <h1>{clip.when?.text ?? caption(clip)}</h1>
        {clip.when && <p>{caption(clip)}</p>}
        <div className="actions">
          <Button primary icon="play" onClick={() => play(picks, n % picks.length, "Surprise me")}>
            Watch from here
          </Button>
          <Button icon="shuffle" onClick={() => setN(n + 1)}>
            Another one
          </Button>
        </div>
      </div>
    </section>
  )
}

function seasonal(clips: Clip[]) {
  const now = new Date()
  const today = now.getMonth() / 12 + (now.getDate() - 1) / 372
  return clips
    .filter((c) => c.when?.day)
    .map((c) => {
      const d = Math.abs(((c.when?.value ?? 0) % 1) - today)
      return { c, distance: Math.min(d, 1 - d) }
    })
    .filter((x) => x.distance < 0.045)
    .map((x) => x.c)
}

export function Themes() {
  const lib = useLibrary()
  const { list } = useList<Theme>("/api/themes")
  const themes = useMemo(() => {
    const covers = new Set<string>()
    return list.flatMap(({ name, hits }) => {
      const scenes = toScenes(lib, hits)
      const cover = scenes.find((s) => !covers.has(s.clip.key))
      if (scenes.length < 4 || !cover) return []
      covers.add(cover.clip.key)
      return [{ name, count: scenes.length, ...cover }]
    })
  }, [list, lib])
  if (!themes.length) return null
  return (
    <Row title="What there is to see">
      {themes.map(({ name, count, clip, time }) => (
        <a key={name} className="theme" href={`/theme/${encodeURIComponent(name)}`} onClick={go}>
          <Frames clip={clip} at={time} scrub={false} />
          <b>{name}</b>
          <small>{count} clips</small>
        </a>
      ))}
    </Row>
  )
}

/** What only someone who was there can answer. */
function HelpOut() {
  const unnamed = (usePeople() ?? []).filter((g) => !g.name).length
  const unclear = useQuestions()?.length ?? 0
  if (!unnamed && !unclear) return null
  return (
    <section className="row">
      <header>
        <h2>Do you remember?</h2>
      </header>
      <div className="help-out">
        {unnamed > 0 && (
          <Button icon="people" onClick={() => navigate("/ask")}>
            Who is this? {unnamed} to go
          </Button>
        )}
        {unclear > 0 && (
          <Button icon="words" onClick={() => navigate("/listen")}>
            What do they say? {unclear} to go
          </Button>
        )}
      </div>
    </section>
  )
}

export function Home() {
  const lib = useLibrary()
  const good = useMemo(() => watchable(lib.visible), [lib.visible])
  const friendly = useFriendly(good)
  const [seen] = useState(loadSeen)
  const [picks] = useState(() => shuffled(good))
  const favorites = lib.visible.filter((c) => c.favorite)
  const unseen = useMemo(() => picks.filter((c) => !seen.has(c.key)).slice(0, 24), [picks, seen])
  const season = useMemo(() => shuffled(seasonal(good)).slice(0, 24), [good])
  const events = lib.events.filter((e) => e.moment.title)
  const resumable = useResumable(lib)
  const named = useNamed()
  const row = (clips: Clip[], name: string) =>
    clips.map((c, i) => (
      <ClipCard key={c.key} clip={c} caption={caption(c)} onOpen={() => play(clips, i, name)} />
    ))

  return (
    <div className="page home">
      {friendly ? <Hero pool={friendly} /> : <section className="hero" />}
      {resumable.length > 0 && (
        <Row title="Carry on watching">
          {resumable.map(({ key, name, clip, time, resume }) => (
            <ClipCard key={key} clip={clip} at={time} caption={name} onOpen={resume} />
          ))}
        </Row>
      )}
      <section className="row">
        <header>
          <h2>
            {formatHours(totalLength(lib.visible))} from {[...lib.years.keys()][0]} to{" "}
            {[...lib.years.keys()].at(-1)}
          </h2>
        </header>
        <YearBars />
      </section>
      <Themes />
      {named.length > 0 && (
        <section className="row">
          <header>
            <h2>People</h2>
            <a href="/people" onClick={go}>
              See all
            </a>
          </header>
          <Persons groups={named.slice(0, 16)} />
        </section>
      )}
      <HelpOut />
      {season.length > 3 && <Row title="This time of year">{row(season, "This time of year")}</Row>}
      {events.length > 0 && (
        <Row
          title="Events"
          more={
            <a href="/events" onClick={go}>
              See all
            </a>
          }
        >
          {events.map((e) => (
            <EventCard key={e.key} event={e} />
          ))}
        </Row>
      )}
      {favorites.length > 0 && <Row title="Favourites">{row(favorites, "Favourites")}</Row>}
      <section className="row">
        <header>
          <h2>People, places and things</h2>
        </header>
        <div className="tags">
          {[...lib.tags].slice(0, 40).map(([tag, clips]) => (
            <TagLink key={tag} tag={tag} count={clips.length} />
          ))}
        </div>
      </section>
      <Row title="Not watched yet">{row(unseen, "Not watched yet")}</Row>
      <p className="hint">
        <Icon name="shuffle" /> Press S anywhere for a random memory.
      </p>
    </div>
  )
}

export function Events() {
  const lib = useLibrary()
  const groups = Map.groupBy(lib.events, (e) => (e.when ? yearOf(e.when) : null))
  return (
    <div className="page">
      <h1>Events</h1>
      {[...groups].map(([year, events]) => (
        <section key={year} className="block">
          <h2>{year ?? "Without a date"}</h2>
          <div className="events">
            {events.map((e) => (
              <EventCard key={e.key} event={e} />
            ))}
          </div>
        </section>
      ))}
    </div>
  )
}
