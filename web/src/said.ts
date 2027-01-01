import { useEffect, useRef, useState } from "react"
import { createStore, notify, refreshTape, useLibrary, useStore } from "./store"
import type { Tape } from "./types"

export interface Line {
  start: number
  end: number
  text: string
  confidence?: number
  /** When each word starts. */
  words?: number[]
  /** Which words are probably wrong. */
  unsure?: number[]
}

/** The whole line that is really said instead of `heard`, or null if nobody can tell. */
export interface Said {
  start: number
  end: number
  heard: string
  text: string | null
  /** Which word a question asked about. */
  ask?: number
}

export interface Question {
  tape: string
  start: number
  end: number
  line: Line
  /** Which word in the line is the first it asks about, and how many it asks about. */
  at: number
  count: number
  options: string[]
}

const post = async (tape: string, said: Said, undo = ""): Promise<Line[] | null> => {
  const res = await fetch(`/api/tapes/${tape}/said${undo}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(said),
  }).catch(() => null)
  const lines = res?.ok ? await res.json().catch(() => null) : null
  if (lines) {
    refreshTape(tape) // a corrected date moves its clips
    // Questions hold the line they are about, so an old one would bring back the old text.
    if (questions.get()) await loadQuestions()
    return lines
  }
  if (res?.status === 409) {
    notify("This line has changed since it was shown here. Reload to see it.")
    loadQuestions()
  } else notify("Could not save. Check the connection and try again.")
  return null
}

/** Save a correction, and give the new text. `onUndo` gets the text as it was before. */
export async function correct(
  tape: string,
  said: Said,
  done: string,
  onUndo?: (lines: Line[]) => void,
) {
  notify(done)
  const lines = await post(tape, said)
  if (lines)
    notify(done, async () => {
      const before = await post(tape, said, "/undo")
      if (before) onUndo?.(before)
    })
  return lines
}

export function useTranscript(tape: Tape) {
  const [lines, setLines] = useState<Line[]>([])
  const shown = useRef(tape.id)
  shown.current = tape.id
  useEffect(() => {
    setLines([])
    if (!tape.transcript) return
    const abort = new AbortController()
    fetch(`/api/tapes/${tape.id}/transcript`, { signal: abort.signal })
      .then((r) => r.json())
      .then(setLines)
      .catch(() => {})
    return () => abort.abort()
  }, [tape.id, tape.transcript])
  /** Put corrected lines in, unless another tape is playing by now. */
  const put = (of: string, fixed: Line[] | null) => {
    if (fixed && shown.current === of) setLines(fixed)
  }
  return [lines, put] as const
}

const questions = createStore<Question[] | null>(null)
export async function loadQuestions() {
  const res = await fetch("/api/questions").catch(() => null)
  const found = res?.ok ? await res.json().catch(() => null) : null
  if (found) questions.set(found)
}
/** Places where a few seconds of listening would help. */
export function useQuestions() {
  useEffect(() => {
    loadQuestions()
  }, [])
  const { tapes } = useLibrary()
  return useStore(questions)?.filter((q) => tapes.find((t) => t.id === q.tape)?.video)
}
