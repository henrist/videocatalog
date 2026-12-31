import { type ReactNode, useEffect, useRef, useState } from "react"
import { formatHours, formatLength } from "./dates"
import { Icon, type IconName } from "./icons"
import type { Scene } from "./looks"
import { best, totalLength } from "./model"
import { navigate, play, playHighlights } from "./store"
import type { Clip, Event, Tape } from "./types"

/** A picture from a tape. Analyzed tapes have one for every second. */
export function pictureUrl(tape: Tape, time: number): string {
  return `/media/pictures/${tape.id}/${tape.pictures ? Math.floor(time) : time.toFixed(1)}.webp`
}

/** One frame of a clip. Moving the pointer across it shows the rest of the clip. */
export function Frames({
  clip,
  at = clip.poster ?? clip.start + 0.35 * (clip.end - clip.start),
  scrub = true,
}: {
  clip: Clip
  /** The time on the tape to show. */
  at?: number
  scrub?: boolean
}) {
  const [share, setShare] = useState<number | null>(null)
  const time = share === null ? at : clip.start + share * (clip.end - clip.start)
  return (
    <div
      className="frames"
      onPointerMove={
        scrub
          ? (e) => {
              if (e.pointerType === "touch") return
              const box = e.currentTarget.getBoundingClientRect()
              setShare((e.clientX - box.left) / box.width)
            }
          : undefined
      }
      onPointerLeave={() => setShare(null)}
    >
      <img
        loading="lazy"
        decoding="async"
        alt=""
        src={pictureUrl(clip.tape, time)}
        onError={(e) => e.currentTarget.classList.add("missing")}
        onLoad={(e) => e.currentTarget.classList.remove("missing")}
      />
    </div>
  )
}

export function ClipCard({
  clip,
  at,
  onOpen,
  selected,
  caption,
}: {
  clip: Clip
  at?: number
  onOpen: () => void
  selected?: boolean
  caption?: ReactNode
}) {
  const label = caption ?? clip.title ?? clip.tags.join(", ")
  return (
    <button
      type="button"
      className={`clip${clip.hidden ? " is-hidden" : ""}${selected ? " selected" : ""}`}
      onClick={onOpen}
      aria-label={`${label || "Clip"}, ${formatLength(clip.end - clip.start)}`}
    >
      <Frames clip={clip} at={at} />
      <span className="length">{formatLength(clip.end - clip.start)}</span>
      {clip.favorite && (
        <span className="fav">
          <Icon name="heart" filled />
        </span>
      )}
      {(label || clip.when) && (
        <span className="caption">
          <b>{label}</b>
          {clip.when && <span>{clip.when.text}</span>}
        </span>
      )}
    </button>
  )
}

/** Clips found by how they look, each shown and played from the place that matched. */
export function Scenes({
  title,
  scenes,
  name,
  big = false,
}: {
  title?: string
  scenes: Scene[]
  name: string
  big?: boolean
}) {
  const [limit, setLimit] = useState(24)
  const clips = scenes.map((s) => s.clip)
  const Heading = big ? "h1" : "h2"
  return (
    <section className="block">
      <div className="title-row">
        {title && <Heading>{title}</Heading>}
        <div className="actions">
          <Button primary={big} icon="play" onClick={() => play(clips, 0, name)}>
            Play all
          </Button>
        </div>
      </div>
      <div className="grid">
        {scenes.slice(0, limit).map(({ clip, time }, i) => (
          <ClipCard
            key={clip.key}
            clip={clip}
            at={time}
            onOpen={() => play(clips, i, name, Math.max(clip.start, time - 2))}
          />
        ))}
      </div>
      {scenes.length > limit && <Button onClick={() => setLimit(limit + 48)}>Show more</Button>}
    </section>
  )
}

/** A card that opens a page of clips, showing the longest ones. */
export function Collage({
  href,
  title,
  about,
  clips,
}: {
  href: string
  title: string
  about: string
  clips: Clip[]
}) {
  const shown = best(clips, 3)
  return (
    <a className="event" href={href} onClick={go}>
      <div className={`collage n${shown.length}`}>
        {shown.map((c) => (
          <Frames key={c.key} clip={c} scrub={shown.length === 1} />
        ))}
      </div>
      <b>{title}</b>
      <span>{about}</span>
    </a>
  )
}

export function EventCard({ event }: { event: Event }) {
  const length = formatHours(totalLength(event.clips))
  return (
    <Collage
      href={`/event/${event.key}`}
      title={event.title}
      about={event.when ? `${event.when.text} · ${length}` : length}
      clips={event.clips}
    />
  )
}

/** Shows more of a long list as the reader gets near its end. */
export function ClipGrid({ clips, name }: { clips: Clip[]; name: string }) {
  const [count, setCount] = useState(60)
  const end = useRef<HTMLDivElement>(null)
  useEffect(() => {
    const el = end.current
    if (!el || count >= clips.length) return
    const io = new IntersectionObserver(([e]) => e?.isIntersecting && setCount((n) => n + 90), {
      rootMargin: "1200px",
    })
    io.observe(el)
    return () => io.disconnect()
  }, [count, clips.length])
  return (
    <>
      <div className="grid">
        {clips.slice(0, count).map((c, i) => (
          <ClipCard key={c.key} clip={c} onOpen={() => play(clips, i, name)} />
        ))}
      </div>
      <div ref={end} />
    </>
  )
}

export function Row({
  title,
  more,
  children,
}: {
  title: string
  more?: ReactNode
  children: ReactNode
}) {
  return (
    <section className="row">
      <header>
        <h2>{title}</h2>
        {more}
      </header>
      <div className="scroller">{children}</div>
    </section>
  )
}

export function go(e: React.MouseEvent<HTMLAnchorElement>) {
  if (e.metaKey || e.ctrlKey || e.shiftKey || e.button) return
  e.preventDefault()
  navigate(e.currentTarget.getAttribute("href") ?? "/")
}

export function Button({
  icon,
  children,
  primary,
  ...rest
}: { icon?: IconName; primary?: boolean } & React.ButtonHTMLAttributes<HTMLButtonElement>) {
  return (
    <button type="button" className={primary ? "btn primary" : "btn"} {...rest}>
      {icon && <Icon name={icon} />}
      {children}
    </button>
  )
}

export function TagLink({ tag, count }: { tag: string; count?: number }) {
  return (
    <a className="tag" href={`/search?tag=${encodeURIComponent(tag)}`} onClick={go}>
      {tag}
      {count !== undefined && <small>{count}</small>}
    </a>
  )
}

/** Play all of a list, or only its best seconds. */
export function PlayButtons({
  clips,
  name,
  label,
}: {
  clips: Clip[]
  name: string
  label: string
}) {
  return (
    <>
      <Button primary icon="play" onClick={() => play(clips, 0, name)}>
        {label}
      </Button>
      {clips.length > 8 && (
        <Button icon="star" onClick={() => playHighlights(clips, name)}>
          Highlights
        </Button>
      )}
    </>
  )
}
