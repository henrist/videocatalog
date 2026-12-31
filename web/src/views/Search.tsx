import { useEffect, useMemo, useState } from "react"
import { formatHours, yearOf } from "../dates"
import { Icon } from "../icons"
import { type Look, toScenes, useList } from "../looks"
import { shuffled, tapeTitle, totalLength, watchable } from "../model"
import { navigate, play, type Range, useLibrary } from "../store"
import { Button, ClipCard, ClipGrid, EventCard, Frames, Scenes, TagLink } from "../ui"

interface Hit {
  tape: string
  start: number
  end: number
  text: string
}

const fold = (s: string) => s.toLocaleLowerCase("nb")

export function Search({ params }: { params: URLSearchParams }) {
  const lib = useLibrary()
  const tags = params.getAll("tag")
  const [q, setQ] = useState(params.get("q") ?? "")
  const query = q.trim().length > 1 ? `?q=${encodeURIComponent(q.trim())}` : null
  const { list: hits } = useList<Hit>(query && `/api/search${query}`, 180)
  const looks = useList<Look>(query && `/api/looks${query}`, 400)

  useEffect(() => {
    const url = new URLSearchParams(tags.map((t) => ["tag", t]))
    if (q) url.set("q", q)
    navigate(`/search?${url}`, true)
  }, [q, tags.join("\n")])

  const words = fold(q).split(/\s+/).filter(Boolean)
  const clips = useMemo(() => {
    if (!words.length && !tags.length) return []
    return lib.visible.filter((c) => {
      if (!tags.every((t) => c.tags.includes(t))) return false
      if (!words.length) return true
      const text = fold(
        [
          c.title,
          c.moment?.description,
          tapeTitle(c.tape),
          c.when && yearOf(c.when),
          ...c.tags,
        ].join(" "),
      )
      return words.every((w) => text.includes(w))
    })
  }, [lib, words.join(" "), tags.join("\n")])

  const said = useMemo(
    () =>
      hits.flatMap((h) => {
        const clip = lib.byTape.get(h.tape)?.find((c) => h.start < c.end)
        return clip && !clip.hidden && tags.every((t) => clip.tags.includes(t))
          ? [{ ...h, clip }]
          : []
      }),
    [hits, lib, tags.join("\n")],
  )
  const seen = useMemo(
    () => toScenes(lib, looks.list).filter(({ clip }) => tags.every((t) => clip.tags.includes(t))),
    [looks.list, lib, tags.join("\n")],
  )
  const events = lib.events.filter(
    (e) =>
      words.length &&
      words.every((w) =>
        fold(`${e.title} ${e.moment.description ?? ""} ${e.moment.tags.join(" ")}`).includes(w),
      ),
  )
  // Tags that would narrow the current result further.
  const related = useMemo(() => {
    const count = new Map<string, number>()
    for (const c of tags.length ? clips : lib.visible)
      for (const t of c.tags) if (!tags.includes(t)) count.set(t, (count.get(t) ?? 0) + 1)
    return [...count].sort((a, b) => b[1] - a[1]).slice(0, 40)
  }, [clips, lib, tags.join("\n")])

  const [allSaid, setAllSaid] = useState(false)

  const name = [...tags, q].filter(Boolean).join(", ")
  const withTag = (t: string) =>
    `/search?${new URLSearchParams([...tags, t].map((x) => ["tag", x]))}`

  return (
    <div className="page">
      <label className="searchbox">
        <Icon name="search" />
        {tags.map((t) => (
          <button
            key={t}
            type="button"
            className="tag on"
            onClick={() =>
              navigate(
                `/search?${new URLSearchParams(tags.filter((x) => x !== t).map((x) => ["tag", x]))}`,
              )
            }
          >
            {t}
            <Icon name="close" />
          </button>
        ))}
        <input
          type="search"
          value={q}
          onChange={(e) => setQ(e.target.value)}
          placeholder="A name, a year, something said or something to see"
          autoFocus={!tags.length}
          aria-label="Search"
        />
      </label>
      {(tags.length > 0 || !q) && related.length > 0 && (
        <div className="tags">
          {related.map(([t, n]) => (
            <a
              key={t}
              className="tag"
              href={withTag(t)}
              onClick={(e) => {
                e.preventDefault()
                navigate(withTag(t))
              }}
            >
              {t}
              <small>{n}</small>
            </a>
          ))}
        </div>
      )}
      {events.length > 0 && (
        <div className="events">
          {events.map((e) => (
            <EventCard key={e.key} event={e} />
          ))}
        </div>
      )}
      {said.length > 0 && (
        <section className="block">
          <h2>Said on tape</h2>
          <div className="quotes">
            {said.slice(0, allSaid ? said.length : 6).map((h, i) => (
              <button
                type="button"
                key={`${h.tape}${h.start}`}
                className="quote"
                onClick={() =>
                  play(
                    said.map((s) => s.clip),
                    i,
                    name,
                    h.start - 1,
                  )
                }
              >
                <Frames
                  clip={h.clip}
                  at={(h.start - h.clip.start) / (h.clip.end - h.clip.start)}
                  scrub={false}
                />
                <span>
                  <q>{h.text}</q>
                  <small>
                    {[h.clip.when?.text, h.clip.title ?? tapeTitle(h.clip.tape)]
                      .filter(Boolean)
                      .join(" · ")}
                  </small>
                </span>
              </button>
            ))}
          </div>
          {said.length > 6 && !allSaid && (
            <Button onClick={() => setAllSaid(true)}>Show all {said.length}</Button>
          )}
        </section>
      )}
      {clips.length > 0 && (
        <section className="block">
          <div className="title-row">
            <h2>
              {clips.length} clips, {formatHours(totalLength(clips))}
            </h2>
            <div className="actions">
              <Button primary icon="play" onClick={() => play(clips, 0, name)}>
                Play all
              </Button>
              <Button icon="shuffle" onClick={() => play(shuffled(watchable(clips)), 0, name)}>
                Shuffle
              </Button>
            </div>
          </div>
          <ClipGrid key={name} clips={clips} name={name} />
        </section>
      )}
      {seen.length > 0 && <Scenes title="In the picture" scenes={seen} name={name} />}
      {query && looks.loading && <p className="notice">Looking through the pictures…</p>}
      {query &&
        !looks.loading &&
        !clips.length &&
        !said.length &&
        !events.length &&
        !seen.length && (
          <p className="notice">Nothing found for “{q}”. Try a shorter word, or a tag:</p>
        )}
      {q && !clips.length && !seen.length && !tags.length && (
        <div className="tags">
          {[...lib.tags].slice(0, 20).map(([t, c]) => (
            <TagLink key={t} tag={t} count={c.length} />
          ))}
        </div>
      )}
    </div>
  )
}

export function EventPage({ id, onEdit }: { id: string; onEdit: (r: Range) => void }) {
  const lib = useLibrary()
  const event = lib.events.find((e) => e.key === id)
  if (!event) return <div className="page">There is no such event.</div>
  const { clips, moment } = event
  return (
    <div className="page">
      <div className="title-row">
        <div>
          <h1>{event.title}</h1>
          <p>
            {[event.when?.text, formatHours(totalLength(clips)), tapeTitle(event.tape)]
              .filter(Boolean)
              .join(" · ")}
          </p>
          {moment.description && <p className="prose">{moment.description}</p>}
          <div className="tags">
            {moment.tags.map((t) => (
              <TagLink key={t} tag={t} />
            ))}
          </div>
        </div>
        <div className="actions">
          <Button primary icon="play" onClick={() => play(clips, 0, event.title)}>
            Play
          </Button>
          <Button
            icon="edit"
            onClick={() => onEdit({ tape: event.tape, start: moment.start, end: moment.end })}
          >
            Edit
          </Button>
          <Button icon="tapes" onClick={() => navigate(`/tape/${event.tape.id}`)}>
            On the tape
          </Button>
        </div>
      </div>
      <div className="grid">
        {clips.map((c, i) => (
          <ClipCard key={c.key} clip={c} onOpen={() => play(clips, i, event.title)} />
        ))}
      </div>
    </div>
  )
}

/** Scenes that look like the one at a time on a tape. */
export function Similar({ tape, time }: { tape: string; time: number }) {
  const lib = useLibrary()
  const { list, loading } = useList<Look>(`/api/similar/${tape}?time=${time}`)
  const [origin, ...rest] = useMemo(
    () => toScenes(lib, [{ tape, time }, ...list]),
    [lib, list, tape, time],
  )
  if (!origin) return <div className="page">There is no such scene.</div>
  return (
    <div className="page">
      <div className="like">
        <Frames
          clip={origin.clip}
          at={(time - origin.clip.start) / (origin.clip.end - origin.clip.start)}
          scrub={false}
        />
        <h1>More like this</h1>
      </div>
      {rest.length > 0 && <Scenes scenes={rest} name="More like this" />}
      {!loading && !rest.length && <p className="notice">Nothing else looks like this.</p>}
    </div>
  )
}

export interface Theme {
  name: string
  hits: Look[]
}

export function ThemePage({ name }: { name: string }) {
  const lib = useLibrary()
  const { list, loading } = useList<Theme>("/api/themes")
  const scenes = useMemo(
    () => toScenes(lib, list.find((t) => t.name === name)?.hits ?? []),
    [lib, list, name],
  )
  return (
    <div className="page">
      {scenes.length > 0 ? (
        <Scenes title={name} scenes={scenes} name={name} big />
      ) : (
        <p className="notice">{loading ? "Looking through the pictures…" : "Nothing here yet."}</p>
      )}
    </div>
  )
}
