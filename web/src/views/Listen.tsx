import { type FormEvent, useEffect, useRef, useState } from "react"
import { Icon } from "../icons"
import { tapeTitle } from "../model"
import { correct, type Question, useQuestions } from "../said"
import { navigate, play, useLibrary } from "../store"
import { Button, go } from "../ui"

const BEFORE = 2
const AFTER = 1.5

const wordsOf = (q: Question) => q.line.text.trim().split(/\s+/)
const askedOf = (q: Question) =>
  wordsOf(q)
    .slice(q.at, q.at + q.count)
    .join(" ")
const keyOf = (q: Question) => `${q.tape}/${q.start}/${askedOf(q)}`

/** One question at a time about what someone says, with a few seconds to listen to. */
export function Listen() {
  const all = useQuestions()
  const [done, setDone] = useState<string[]>([])
  const left = (all ?? []).filter((q) => !done.includes(keyOf(q)))
  const [question] = left
  return (
    <div className="ask">
      <header>
        <a className="round" href="/" onClick={go} aria-label="Back to the front page">
          <Icon name="close" />
        </a>
        <p>{left.length > 0 && `${left.length} left`}</p>
      </header>
      {question ? (
        <Heard
          key={keyOf(question)}
          question={question}
          onNext={() => setDone([...done, keyOf(question)])}
        />
      ) : (
        all && (
          <div className="asked">
            <h1>Nothing more to listen to</h1>
            <Button primary onClick={() => navigate("/")}>
              Back to the videos
            </Button>
          </div>
        )
      )}
    </div>
  )
}

function Heard({ question: q, onNext }: { question: Question; onNext: () => void }) {
  const lib = useLibrary()
  const tape = lib.tapes.find((t) => t.id === q.tape)
  const video = useRef<HTMLVideoElement>(null)
  const [other, setOther] = useState("")
  const from = Math.max(0, q.start - BEFORE)
  const clips = lib.byTape.get(q.tape) ?? []
  const saving = useRef(false)
  const before = wordsOf(q).slice(0, q.at).join(" ")
  const asked = askedOf(q)
  const after = wordsOf(q)
    .slice(q.at + q.count)
    .join(" ")

  const listen = () => {
    const el = video.current
    if (!el) return
    el.currentTime = from
    el.play().catch(() => {})
  }
  useEffect(() => {
    listen()
    let frame = 0
    const tick = () => {
      const el = video.current
      if (el && el.currentTime > q.end + AFTER) el.pause()
      frame = requestAnimationFrame(tick)
    }
    frame = requestAnimationFrame(tick)
    return () => cancelAnimationFrame(frame)
  }, [])

  const skip = () => {
    if (!saving.current) onNext()
  }
  const answer = async (answered: string | null) => {
    if (saving.current) return
    saving.current = true
    const mark = asked.match(/[.,!?…]+$/)?.[0] ?? ""
    const text = answered && `${before} ${answered.replace(/[.,!?…]+$/, "")}${mark} ${after}`.trim()
    const { start, end, text: heard } = q.line
    const said = { start, end, heard, text, ask: q.at }
    await correct(q.tape, said, answered ?? "Will not ask again")
    saving.current = false
  }
  useEffect(() => {
    const down = (e: KeyboardEvent) => {
      if (e.repeat || e.metaKey || e.ctrlKey || document.body.classList.contains("playing")) return
      if ((e.target as HTMLElement).closest("input")) return
      const option = q.options[Number(e.key) - 1]
      const action = option ? () => answer(option) : { " ": listen, s: skip }[e.key]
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
      <div className="heard">
        <video
          ref={video}
          src={`/media/tapes/${q.tape}.mp4#t=${from}`}
          playsInline
          onClick={listen}
        />
        <div className="rest">
          <Button icon="play" onClick={listen}>
            Listen again
          </Button>
          {tape && (
            <Button
              onClick={() => {
                video.current?.pause()
                const index = clips.findIndex((c) => from < c.end)
                play(clips, Math.max(0, index), tapeTitle(tape), from)
              }}
            >
              See more of it
            </Button>
          )}
        </div>
      </div>
      <div className="answer">
        <h1>What do they say?</h1>
        <p className="line">
          {before} <mark>{asked}</mark> {after}
        </p>
        <div className="options">
          {q.options.map((o) => (
            <Button key={o} onClick={() => answer(o)}>
              {o}
            </Button>
          ))}
        </div>
        <form
          onSubmit={(e: FormEvent) => {
            e.preventDefault()
            if (other.trim()) answer(other.trim())
          }}
        >
          <div className="pair">
            <input
              value={other}
              onChange={(e) => setOther(e.target.value)}
              placeholder="Something else"
              aria-label="Something else"
              autoComplete="off"
              enterKeyHint="done"
            />
            <Button type="submit" primary disabled={!other.trim()}>
              Save
            </Button>
          </div>
        </form>
        <div className="rest">
          <Button icon="next" onClick={skip}>
            Skip
          </Button>
          <Button icon="hide" onClick={() => answer(null)}>
            Cannot tell
          </Button>
        </div>
      </div>
    </div>
  )
}
