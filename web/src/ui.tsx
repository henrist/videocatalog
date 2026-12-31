import { type ReactNode, useEffect, useRef, useState } from "react"
import { formatHours, formatLength } from "./dates"
import { Icon, type IconName } from "./icons"
import { totalLength } from "./model"
import { navigate, play } from "./store"
import type { Clip, Event } from "./types"

const FRAMES = 12

/** One frame of a clip. Moving the pointer across it shows the rest of the clip. */
export function Frames({
  clip,
  at = 0.35,
  scrub = true,
}: {
  clip: Clip
  at?: number
  scrub?: boolean
}) {
  const [frame, setFrame] = useState<number | null>(null)
  if (!clip.sprite) return <div className="frames empty">{formatLength(clip.start)}</div>
  const span = clip.sprite_end - clip.sprite_start || 1
  const share = (s: number) => {
    const time = clip.start + s * (clip.end - clip.start)
    return Math.min(
      FRAMES - 1,
      Math.max(0, Math.floor(((time - clip.sprite_start) / span) * FRAMES)),
    )
  }
  const n = frame ?? share(at)
  const x = (n % 4) * (322 / 1286) * 100
  const y = Math.floor(n / 4) * (182 / 544) * 100
  return (
    <div
      className="frames"
      onPointerMove={
        scrub
          ? (e) => {
              if (e.pointerType === "touch") return
              const box = e.currentTarget.getBoundingClientRect()
              setFrame(share((e.clientX - box.left) / box.width))
            }
          : undefined
      }
      onPointerLeave={() => setFrame(null)}
    >
      <img
        loading="lazy"
        decoding="async"
        alt=""
        src={`/media/thumbs/${clip.tape.id}/${clip.sprite}`}
        style={{ transform: `translate(-${x}%, -${y}%)` }}
      />
    </div>
  )
}

export function ClipCard({
  clip,
  onOpen,
  selected,
  caption,
}: {
  clip: Clip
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
      <Frames clip={clip} />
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

export function EventCard({ event }: { event: Event }) {
  const shown = [...event.clips].sort((a, b) => b.end - b.start - (a.end - a.start)).slice(0, 3)
  return (
    <a className="event" href={`/event/${event.key}`} onClick={go}>
      <div className={`collage n${shown.length}`}>
        {shown.map((c) => (
          <Frames key={c.key} clip={c} scrub={shown.length === 1} />
        ))}
      </div>
      <b>{event.title}</b>
      <span>
        {event.when ? `${event.when.text} · ` : ""}
        {formatHours(totalLength(event.clips))}
      </span>
    </a>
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
