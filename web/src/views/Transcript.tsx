import { type MouseEvent, memo, useCallback, useEffect, useMemo, useRef, useState } from "react"
import { formatLength } from "../dates"
import { Icon } from "../icons"
import type { Line, Said } from "../said"

const UNSURE = 0.65
const LONG_PAUSE = 20
/** How long to leave the text alone after someone has scrolled in it. */
const HANDS_OFF_MS = 5000

const startOf = (line: Line, words: string[], i: number) =>
  line.words?.[i] ?? line.start + ((line.end - line.start) * i) / words.length

/** Apart from the rest, since a long tape has tens of thousands of words. */
/** What was typed but not saved. */
const drafts = new Map<string, string>()
const draftKey = (tape: string, line: Line) => `${tape}/${line.start}/${line.text}`

const Lines = memo(
  ({
    tape,
    lines,
    keys,
    editing,
    onEdited,
  }: {
    tape: string
    lines: Line[]
    /** Each line's key, the same after other lines change. */
    keys: string[]
    editing: string | null
    onEdited: (line: Line, text: string | null) => void
  }) =>
    lines.map((line, n) => {
      const words = line.text.split(/\s+/)
      const pause = line.start - (lines[n - 1]?.end ?? Number.NEGATIVE_INFINITY) > LONG_PAUSE
      return (
        <div key={keys[n]}>
          {pause && <time>{formatLength(line.start)}</time>}
          {keys[n] === editing ? (
            <LineField
              line={line}
              draft={drafts.get(draftKey(tape, line))}
              onDone={(text) => onEdited(line, text)}
            />
          ) : (
            <p data-line={n} className={(line.confidence ?? 1) < UNSURE ? "unsure" : ""}>
              {words.map((word, i) => (
                <span
                  key={`${i}/${word}`}
                  data-at={startOf(line, words, i)}
                  className={line.unsure?.includes(i) ? "doubt" : undefined}
                >
                  {word}{" "}
                </span>
              ))}
            </p>
          )}
        </div>
      )
    }),
)

function keysOf(lines: Line[]) {
  const seen = new Map<string, number>()
  return lines.map((line) => {
    const key = `${line.start}/${line.text}`
    seen.set(key, (seen.get(key) ?? 0) + 1)
    return `${key}/${seen.get(key)}`
  })
}

/** Enter or leaving the field saves, Escape does not. */
function LineField({
  line,
  draft = line.text,
  onDone,
}: {
  line: Line
  draft?: string
  onDone: (text: string | null) => void
}) {
  return (
    <textarea
      autoFocus
      defaultValue={draft}
      rows={Math.ceil(draft.length / 32) || 1}
      aria-label="What is really said"
      enterKeyHint="done"
      onFocus={(e) => e.target.setSelectionRange(draft.length, draft.length)}
      onBlur={(e) => onDone(e.target.value.trim().replace(/\s+/g, " "))}
      onKeyDown={(e) => {
        e.stopPropagation()
        if (e.key === "Escape") onDone(null)
        if (e.key === "Enter") e.currentTarget.blur()
      }}
    />
  )
}

export function Transcript({
  tape,
  lines,
  time,
  onSeek,
  onCorrect,
  onClose,
}: {
  tape: string
  lines: Line[]
  time: number
  onSeek: (time: number) => void
  /** Gives whether it was saved. */
  onCorrect: (said: Said) => Promise<boolean>
  onClose: () => void
}) {
  const list = useRef<HTMLDivElement>(null)
  const [correcting, setCorrecting] = useState(false)
  const [editing, setEditing] = useState<string | null>(null)
  const keys = useMemo(() => keysOf(lines), [lines])
  const save = useRef(onCorrect)
  save.current = onCorrect
  const edited = useCallback(
    (line: Line, now: string | null) => {
      const { start, end, text } = line
      const key = draftKey(tape, line)
      setEditing(null)
      drafts.delete(key)
      if (now === null || now === text) return
      drafts.set(key, now)
      save.current({ start, end, text: now, heard: text }).then((saved) => {
        if (saved) drafts.delete(key)
      })
    },
    [tape],
  )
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
        <button
          type="button"
          className={correcting ? "round on" : "round"}
          onClick={() => setCorrecting(!correcting)}
          aria-pressed={correcting}
          aria-label="Correct the text"
          title="Correct the text"
        >
          <Icon name="edit" />
        </button>
        <button type="button" className="round" onClick={onClose} aria-label="Close the text">
          <Icon name="close" />
        </button>
      </header>
      {correcting && <p className="hint">Tap a line to correct it. Leave it empty to remove it.</p>}
      {/* biome-ignore lint/a11y/useKeyWithClickEvents: arrow keys already move in the video */}
      {/* biome-ignore lint/a11y/noStaticElementInteractions: a button for each word is too many */}
      <div
        ref={list}
        onWheel={touched}
        onTouchMove={touched}
        onClick={(e: MouseEvent) => {
          const { at } = (e.target as HTMLElement).dataset
          if (at && !correcting) onSeek(Number(at))
        }}
        onMouseDown={(e: MouseEvent) => {
          const target = e.target as HTMLElement
          const own = target.closest<HTMLElement>("[data-line]")
          if (!correcting || !own) return
          // Leaving the last line may move the text, so do not wait for the click.
          e.preventDefault()
          if (document.activeElement instanceof HTMLElement) document.activeElement.blur()
          setEditing(keys[Number(own.dataset.line)] ?? null)
          if (target.dataset.at) onSeek(Number(target.dataset.at))
        }}
      >
        <Lines tape={tape} lines={lines} keys={keys} editing={editing} onEdited={edited} />
      </div>
    </aside>
  )
}
