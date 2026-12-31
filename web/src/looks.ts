import { useEffect, useState } from "react"
import type { Library } from "./model"
import type { Clip } from "./types"

/** A place on a tape that looks like what was asked for. */
export interface Look {
  tape: string
  time: number
}

export interface Scene {
  clip: Clip
  time: number
}

/** The clips behind some places on tapes, best first. */
export function toScenes(lib: Library, looks: Look[]): Scene[] {
  const scenes = new Map<string, Scene>()
  for (const { tape, time } of looks) {
    const clip = lib.byTape.get(tape)?.find((c) => c.start <= time && time < c.end)
    if (clip && !clip.hidden && !scenes.has(clip.key)) scenes.set(clip.key, { clip, time })
  }
  return [...scenes.values()]
}

/** Fetch a list, starting over when the address changes. No address means an empty list. */
export function useList<T>(url: string | null, delay = 0): { list: T[]; loading: boolean } {
  const [state, setState] = useState<{ url: string | null; list: T[] }>({ url: null, list: [] })
  useEffect(() => {
    if (!url) return setState({ url, list: [] })
    const abort = new AbortController()
    const timer = setTimeout(async () => {
      const res = await fetch(url, { signal: abort.signal }).catch(() => null)
      if (!abort.signal.aborted) setState({ url, list: res?.ok ? await res.json() : [] })
    }, delay)
    return () => {
      abort.abort()
      clearTimeout(timer)
    }
  }, [url, delay])
  return { list: state.list, loading: state.url !== url }
}
