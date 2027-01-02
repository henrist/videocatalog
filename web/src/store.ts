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
  const once = () => {
    toast.set(null) // so that a second click does not undo something else
    undo?.()
  }
  toast.set({ text, undo: undo && once })
  toastTimer = window.setTimeout(() => toast.set(null), undo ? 7000 : 3500)
}

function replaceTape(tape: Tape) {
  const current = library.get()
  if (!current) return
  const next = buildLibrary(
    current.tapes.map((t) => (t.id === tape.id ? tape : t)),
    current,
  )
  library.set(next)
  requeue(next.byTape.get(tape.id) ?? [])
}

/** Read a tape again after something other than its edits changed. */
export function refreshTape(id: string) {
  const run = async () => {
    const res = await fetch(`/api/tapes/${id}`)
    if (!res.ok) throw new Error(`The server answered ${res.status}`)
    replaceTape(await res.json())
  }
  queue = queue.then(run).catch(() => notify("Saved, but reload to see everything up to date."))
}

/** Put clips that were just cut or joined in place of the ones that were waiting to play. */
function requeue(fresh: Clip[]) {
  const p = playing.get()
  const here = p?.clips[p.index]
  const same = (c: Clip) =>
    c.tape.id !== fresh[0]?.tape.id || fresh.some((f) => f.start === c.start && f.end === c.end)
  if (!p || !here || p.clips.every(same)) return
  const clips = p.clips.flatMap((c) =>
    same(c) ? c : fresh.filter((f) => f.start < c.end - 0.01 && f.end > c.start + 0.01),
  )
  const unique = [...new Map(clips.map((c) => [c.key, c])).values()]
  const at = playhead.time
  const index = unique.findIndex((c) => c.tape.id === here.tape.id && c.start <= at && at < c.end)
  if (index >= 0) playing.set({ ...p, clips: unique, index, at })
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
    // A second click on the same thing must not take the place of what can be undone.
    if (JSON.stringify(edits) === JSON.stringify(before)) return
    const res = await fetch(`/api/tapes/${tapeId}/edits`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(edits),
    }).catch(() => null)
    if (res?.ok) {
      const saved: Tape = await res.json()
      replaceTape(saved)
      // Another device may have saved since, so do not trust the number that came back.
      const rev = before.rev + 1
      // Undo brings back everything from before its change, so it must not undo later ones too.
      const undo = () =>
        currentTape(tapeId)?.edits.rev === rev
          ? editTape(tapeId, () => ({ ...before, rev }), "Undone")
          : notify("There are newer changes, so this can no longer be undone.")
      if (done) notify(done, undo)
      else if (toast.get()?.undo) toast.set(null)
    } else if (res?.status === 409) {
      replaceTape(await (await fetch(`/api/tapes/${tapeId}`)).json())
      notify("Changed on another device. Showing the latest, please try again.")
    } else notify("Could not save. Check the connection and try again.")
  }
  queue = queue.then(run).catch(() => notify("Lost the connection. Reload to see what was saved."))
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
      if (empty) edits.moments = edits.moments.filter((m) => m !== existing)
      else if (existing) edits.moments[edits.moments.indexOf(existing)] = next
      else edits.moments.push(next)
      return edits
    },
    done,
  )
}

export const clipRange = (c: Clip): Range => ({ tape: c.tape, start: c.start, end: c.end })

export function joinWithPrevious(clip: Clip) {
  const others = (times: number[]) => times.filter((t) => t !== clip.start)
  return editTape(
    clip.tape.id,
    // Also removes a found cut that the hand-made one stood in for. Asking twice changes nothing.
    (e) => ({
      ...e,
      cuts_added: others(e.cuts_added),
      cuts_removed: [...others(e.cuts_removed), clip.start],
    }),
    "Joined with the clip before",
  )
}

export function splitAt(tape: Tape, time: number) {
  return editTape(
    tape.id,
    (e) => ({ ...e, cuts_added: [...new Set([...e.cuts_added, time])] }),
    "Split here",
  )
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
export const playing = createStore<Playing | null>(null)
/** Where the player is on the tape right now. */
export const playhead = { time: 0 }
export const usePlaying = () => useStore(playing)
/** The player gets its own place in the history, so that going back closes it. */
export function open(next: Playing) {
  if (!next.clips.length) return
  if (!history.state?.player) history.pushState({ player: true }, "")
  playing.set(next)
}
export const play = (clips: Clip[], index = 0, name = "", at?: number) =>
  open({ clips, index, name, at })
export const playHighlights = (clips: Clip[], name: string) =>
  open({ clips: highlights(clips), index: 0, name, short: true })
export function stop() {
  playing.set(null)
  if (history.state?.player) history.back()
}
export const goTo = (index: number, at?: number) => {
  const p = playing.get()
  if (p?.clips[index]) playing.set({ ...p, index, at })
}

// Paths
const path = createStore(location.pathname + location.search)
/** Nothing plays after going forward or a reload, so leave the place of the player. */
function syncPlayer() {
  if (!history.state?.player) playing.set(null)
  else if (!playing.get()) history.back()
}
addEventListener("popstate", () => {
  syncPlayer()
  path.set(location.pathname + location.search)
})
syncPlayer()
export const usePath = () => useStore(path)
export function navigate(to: string, replace = false) {
  // The new page takes the place of the player, so going back from it does not open an empty one.
  const leaving = !replace && history.state?.player
  history[replace || leaving ? "replaceState" : "pushState"](replace ? history.state : null, "", to)
  if (leaving) playing.set(null)
  path.set(to)
  if (!replace) scrollTo(0, 0)
}
