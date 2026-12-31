import { useSyncExternalStore } from "react"
import { buildLibrary, emptyDetails, highlights, type Library, sameRange } from "./model"
import type { Clip, Details, Edits, Tape } from "./types"

export function createStore<T>(initial: T) {
  let value = initial
  const listeners = new Set<() => void>()
  return {
    get: () => value,
    set(next: T) {
      value = next
      for (const l of listeners) l()
    },
    subscribe(l: () => void) {
      listeners.add(l)
      return () => listeners.delete(l)
    },
  }
}

export function useStore<T>(store: ReturnType<typeof createStore<T>>): T {
  return useSyncExternalStore(store.subscribe, store.get)
}

const library = createStore<Library | null>(null)
export const useLibrary = () => useStore(library) as Library
export const useMaybeLibrary = () => useStore(library)

export async function loadLibrary() {
  const res = await fetch("/api/library")
  if (!res.ok) throw new Error(`The server answered ${res.status}`)
  library.set(buildLibrary(await res.json()))
}

export interface Toast {
  text: string
  undo?: () => void
}
const toast = createStore<Toast | null>(null)
export const useToast = () => useStore(toast)
let toastTimer = 0
export function notify(text: string, undo?: () => void) {
  clearTimeout(toastTimer)
  toast.set({ text, undo })
  toastTimer = window.setTimeout(() => toast.set(null), undo ? 7000 : 3500)
}

function replaceTape(tape: Tape) {
  const current = library.get()
  if (current)
    library.set(
      buildLibrary(
        current.tapes.map((t) => (t.id === tape.id ? tape : t)),
        current,
      ),
    )
}

const currentTape = (id: string) => library.get()?.tapes.find((t) => t.id === id)

let queue: Promise<unknown> = Promise.resolve()

/** Save a change to one tape. Changes run one at a time, each on top of the last saved version. */
export function editTape(tapeId: string, change: (edits: Edits) => Edits, done?: string) {
  const run = async () => {
    const tape = currentTape(tapeId)
    if (!tape) return
    const before = tape.edits
    const edits = change(structuredClone(before))
    const res = await fetch(`/api/tapes/${tapeId}/edits`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(edits),
    }).catch(() => null)
    if (res?.ok) {
      replaceTape(await res.json())
      if (done)
        notify(done, () => editTape(tapeId, (now) => ({ ...before, rev: now.rev }), "Undone"))
      // Undo brings back everything from before its change, so it must not outlive the next one.
      else if (toast.get()?.undo) toast.set(null)
    } else if (res?.status === 409) {
      replaceTape(await (await fetch(`/api/tapes/${tapeId}`)).json())
      notify("Changed on another device. Showing the latest, please try again.")
    } else notify("Could not save. Check the connection and try again.")
  }
  queue = queue.then(run)
  return queue
}

export interface Range {
  tape: Tape
  start: number
  end: number
}

const newId = () => Math.random().toString(36).slice(2, 10)

/** Change the details of a stretch of tape, adding a moment for it if there is none. */
export function editRange(range: Range, patch: (d: Details) => Partial<Details>, done?: string) {
  return editTape(
    range.tape.id,
    (edits) => {
      const existing = edits.moments.find((m) => sameRange(m, range.start, range.end))
      const base = existing ?? { ...emptyDetails, id: newId(), start: range.start, end: range.end }
      const next = { ...base, ...patch(base) }
      const empty =
        !next.title &&
        !next.description &&
        !next.tags.length &&
        !next.date &&
        !next.hidden &&
        !next.favorite
      edits.moments = edits.moments.filter((m) => m !== existing)
      if (!empty) edits.moments.push(next)
      return edits
    },
    done,
  )
}

export const clipRange = (c: Clip): Range => ({ tape: c.tape, start: c.start, end: c.end })

export function joinWithPrevious(clip: Clip) {
  return editTape(
    clip.tape.id,
    (e) => ({
      ...e,
      cuts_added: e.cuts_added.filter((t) => Math.abs(t - clip.start) > 0.01),
      cuts_removed: e.cuts_added.some((t) => Math.abs(t - clip.start) <= 0.01)
        ? e.cuts_removed
        : [...e.cuts_removed, clip.start],
    }),
    "Joined with the clip before",
  )
}

export function splitAt(tape: Tape, time: number) {
  return editTape(tape.id, (e) => ({ ...e, cuts_added: [...e.cuts_added, time] }), "Split here")
}

// What is playing: a list of clips and a place in it.
export interface Playing {
  clips: Clip[]
  index: number
  at?: number
  name: string
  /** Show only the best seconds of each clip. */
  short?: boolean
}
const playing = createStore<Playing | null>(null)
export const usePlaying = () => useStore(playing)
export function play(clips: Clip[], index = 0, name = "", at?: number) {
  if (clips.length) playing.set({ clips, index, name, at })
}
export function playHighlights(clips: Clip[], name: string) {
  const chosen = highlights(clips)
  if (chosen.length) playing.set({ clips: chosen, index: 0, name, short: true })
}
export const stop = () => playing.set(null)
export const goTo = (index: number, at?: number) => {
  const p = playing.get()
  if (p?.clips[index]) playing.set({ ...p, index, at })
}

// Paths
const path = createStore(location.pathname + location.search)
addEventListener("popstate", () => path.set(location.pathname + location.search))
export const usePath = () => useStore(path)
export function navigate(to: string, replace = false) {
  history[replace ? "replaceState" : "pushState"](null, "", to)
  path.set(to)
  if (!replace) scrollTo(0, 0)
}
