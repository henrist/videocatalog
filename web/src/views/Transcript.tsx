import { type MouseEvent, memo, useEffect, useRef } from "react"
import { formatLength } from "../dates"
import { Icon } from "../icons"

export interface Line {
  start: number
  end: number
  text: string
  confidence?: number
  words?: number[]
}

const UNSURE = 0.65
const LONG_PAUSE = 20
/** How long to leave the text alone after someone has scrolled in it. */
const HANDS_OFF_MS = 5000

const startOf = (line: Line, words: string[], i: number) =>
  line.words?.[i] ?? line.start + ((line.end - line.start) * i) / words.length

/** Apart from the rest, since a long tape has tens of thousands of words. */
const Lines = memo(({ lines }: { lines: Line[] }) =>
  lines.map((line, n) => {
    const words = line.text.split(/\s+/)
    const pause = line.start - (lines[n - 1]?.end ?? Number.NEGATIVE_INFINITY) > LONG_PAUSE
    return (
      <div key={`${n}/${line.start}`}>
        {pause && <time>{formatLength(line.start)}</time>}
        <p className={(line.confidence ?? 1) < UNSURE ? "unsure" : ""}>
          {words.map((word, i) => (
            <span key={`${i}/${word}`} data-at={startOf(line, words, i)}>
              {word}{" "}
            </span>
          ))}
        </p>
      </div>
    )
  }),
)

export function Transcript({
  lines,
  time,
  onSeek,
  onClose,
}: {
  lines: Line[]
  time: number
  onSeek: (time: number) => void
  onClose: () => void
}) {
  const list = useRef<HTMLDivElement>(null)
  const scrolled = useRef(0)
  const current = lines.findLastIndex((l) => l.start <= time + 0.1)
  const line = lines[current]
  const words = line?.text.split(/\s+/) ?? []
  const word = line ? words.findLastIndex((_, i) => startOf(line, words, i) <= time + 0.1) : -1

  useEffect(() => {
    const p = list.current?.children[current]?.querySelector("p")
    if (!p) return
    p.classList.add("now")
    if (Date.now() - scrolled.current > HANDS_OFF_MS) p.scrollIntoView({ block: "center" })
    return () => p.classList.remove("now")
  }, [current, lines])
  useEffect(() => {
    const span = list.current?.children[current]?.querySelector("p")?.children[word]
    span?.classList.add("now")
    return () => span?.classList.remove("now")
  }, [current, word, lines])

  const touched = () => {
    scrolled.current = Date.now()
  }
  return (
    <aside className="transcript" aria-label="What is said">
      <header>
        <h2>What is said</h2>
        <button type="button" className="round" onClick={onClose} aria-label="Close the text">
          <Icon name="close" />
        </button>
      </header>
      {/* biome-ignore lint/a11y/useKeyWithClickEvents: arrow keys already move in the video */}
      {/* biome-ignore lint/a11y/noStaticElementInteractions: a button for each word is too many */}
      <div
        ref={list}
        onWheel={touched}
        onTouchMove={touched}
        onClick={(e: MouseEvent) => {
          const at = (e.target as HTMLElement).dataset.at
          if (at) onSeek(Number(at))
        }}
      >
        <Lines lines={lines} />
      </div>
    </aside>
  )
}
