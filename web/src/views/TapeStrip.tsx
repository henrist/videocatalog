import { useState } from "react"
import { formatLength } from "../dates"
import type { Clip, Tape } from "../types"
import { Frames } from "../ui"

/** The whole tape as one line: clips, events, hidden parts and where you are. */
export function TapeStrip({
  tape,
  clips,
  time,
  onSeek,
}: {
  tape: Tape
  clips: Clip[]
  time?: number
  onSeek: (clip: Clip, at: number) => void
}) {
  const [hover, setHover] = useState<number | null>(null)
  const pct = (t: number) => `${(t / tape.duration) * 100}%`
  const at = (e: React.PointerEvent | React.MouseEvent) => {
    const box = e.currentTarget.getBoundingClientRect()
    return Math.min(1, Math.max(0, (e.clientX - box.left) / box.width)) * tape.duration
  }
  const find = (t: number) => clips.find((c) => t < c.end) ?? clips.at(-1)
  const over = hover === null ? null : find(hover)
  const outline = (hidden: boolean) =>
    clips
      .filter((c) => (c.hidden !== null) === hidden)
      .map((c) => {
        const x = (c.start / tape.duration) * 1000
        const w = Math.max(0.4, ((c.end - c.start) / tape.duration) * 1000 - 0.3)
        return `M${x.toFixed(2)} 0h${w.toFixed(2)}v10h-${w.toFixed(2)}z`
      })
      .join("")
  return (
    <div className="strip-wrap">
      {over && hover !== null && (
        <div className="peek" style={{ left: `clamp(80px, ${pct(hover)}, calc(100% - 80px))` }}>
          <Frames clip={over} at={(hover - over.start) / (over.end - over.start)} scrub={false} />
          {formatLength(hover)}
        </div>
      )}
      <button
        type="button"
        className="strip"
        aria-label="Go to a place on the tape"
        onPointerMove={(e) => setHover(at(e))}
        onPointerLeave={() => setHover(null)}
        onClick={(e) => {
          const t = at(e)
          const clip = find(t)
          if (clip) onSeek(clip, t)
        }}
      >
        <svg viewBox="0 0 1000 10" preserveAspectRatio="none" aria-hidden="true">
          <path className="s-shown" d={outline(false)} />
          <path className="s-hidden" d={outline(true)} />
        </svg>
        {tape.edits.moments
          .filter((m) => !m.hidden && m.end - m.start > tape.duration / 400)
          .map((m) => (
            <i
              key={m.id}
              className="s-event"
              style={{ left: pct(m.start), width: pct(m.end - m.start) }}
            />
          ))}
        {time !== undefined && <i className="s-now" style={{ left: pct(time) }} />}
      </button>
    </div>
  )
}
