import { useMemo } from "react"
import { highlight, type Library } from "./model"
import { createStore, open, type Playing, playhead, playing, useStore } from "./store"

const KEY = "resume"
/** So that a quick look at something does not end up in the list. */
const WATCHED_MS = 30_000
const KEPT = 6

interface Place {
  name: string
  short?: boolean
  /** Tape, start and end of each clip. Cuts may have changed when they are played again. */
  clips: [string, number, number][]
  index: number
  time: number
}

function load(): Place[] {
  try {
    return JSON.parse(localStorage.getItem(KEY) ?? "[]")
  } catch {
    return []
  }
}

const places = createStore(load())
addEventListener("storage", () => places.set(load()))

type Named = Pick<Playing, "name" | "short">
const same = (a: Named | null, b: Named | null) => a?.name === b?.name && a?.short === b?.short

let current: Playing | null = null
let opened = 0

function remember(p: Playing) {
  const { name, short, clips, index } = p
  const clip = clips[index]
  if (!clip) return
  const saved = load()
  const others = saved.filter((s) => !same(s, p))
  if (others.length === saved.length && Date.now() - opened < WATCHED_MS) return
  const { time } = playhead
  const finished = index === clips.length - 1 && time > (short ? highlight(clip).end : clip.end) - 1
  const ranges = clips.map((c): Place["clips"][0] => [c.tape.id, c.start, c.end])
  places.set(
    finished ? others : [{ name, short, clips: ranges, index, time }, ...others].slice(0, KEPT),
  )
  try {
    localStorage.setItem(KEY, JSON.stringify(places.get()))
  } catch {
    // Private windows may refuse storage. Then nothing is remembered.
  }
}

playing.subscribe(() => {
  const next = playing.get()
  if (!same(current, next)) {
    if (current) remember(current)
    opened = Date.now()
  }
  current = next
})
document.addEventListener("visibilitychange", () => {
  if (document.hidden && current) remember(current)
})

/** What was left half watched on this device, the latest first. */
export function useResumable(lib: Library) {
  const left = useStore(places)
  return useMemo(
    () =>
      left.flatMap(({ name, short, clips, index, time }) => {
        const found = clips.flatMap(([id, start, end], from) =>
          (lib.byTape.get(id) ?? [])
            .filter((c) => !c.hidden && c.start < end - 0.01 && c.end > start + 0.01)
            .map((clip) => ({ clip, from })),
        )
        // Two clips that were joined are found twice.
        const list = found.filter((f, i) => f.clip !== found[i - 1]?.clip)
        const at = list.findLastIndex(
          ({ clip, from }) => from <= index && clip.start <= time && time < clip.end,
        )
        const clip = list[at]?.clip
        if (!clip) return []
        const queue = list.map((f) => f.clip)
        const resume = () => open({ clips: queue, index: at, name, short, at: time })
        return { key: `${name}${short ?? ""}`, name, clip, time, resume }
      }),
    [left, lib],
  )
}
