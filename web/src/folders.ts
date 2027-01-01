import { useEffect, useState } from "react"
import { yearOf } from "./dates"
import { type Library, tapeTitle, totalLength } from "./model"
import { notify } from "./store"
import type { Clip, Event } from "./types"

export interface FolderFile {
  folders: string[]
  tape: string
  start: number
  end: number
  title: string | null
}

/** A folder for every year, and in it one for every event, or else for every day on a tape. */
export function folderFiles(lib: Library): FolderFile[] {
  const eventOf = new Map<Clip, Event>()
  // An event inside a longer one comes last, so that it wins.
  for (const event of [...lib.events].sort((a, b) => totalLength(b.clips) - totalLength(a.clips)))
    for (const clip of event.clips) eventOf.set(clip, event)
  return lib.visible
    .filter((c) => c.tape.video || c.file)
    .map((c) => {
      const event = eventOf.get(c)
      const when = event ? event.when : c.when
      const name = event?.title ?? tapeTitle(c.tape)
      const year = when ? String(yearOf(when)) : "Unknown year"
      return {
        folders: [year, [when && (when.day ?? year), name].filter(Boolean).join(" ")],
        tape: c.tape.id,
        start: c.start,
        end: c.end,
        title: c.title === name ? null : c.title,
      }
    })
}

interface Progress {
  running: boolean
  done: number
  total: number
  failed: number
}

/** How far the server is, checked every other second while it works. */
export function useFolders() {
  const [progress, setProgress] = useState<Progress | null>(null)
  const running = progress?.running
  const ask = async (init?: RequestInit) => {
    const res = await fetch("/api/folders", init).catch(() => null)
    if (res?.ok) return res.json()
    if (init) notify("Could not reach the place for the files.")
    return null
  }
  const look = async () => {
    const now = await ask()
    if (now) setProgress(now)
  }
  useEffect(() => {
    look()
    const timer = running ? setInterval(look, 2000) : 0
    return () => clearInterval(timer)
  }, [running])
  return {
    progress,
    start: async (files: FolderFile[]) => {
      const now = await ask({
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(files),
      })
      if (now) setProgress(now)
    },
    stop: async () => {
      await ask({ method: "DELETE" })
      look()
    },
  }
}
