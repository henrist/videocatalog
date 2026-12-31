import { notify } from "./store"
import type { Clip, Moment } from "./types"

/** What to send: clips that follow each other as one stretch, and nothing outside the range. */
function stretches(clips: Clip[], within?: Moment): [number, number][] {
  const parts: [number, number][] = []
  for (const clip of clips) {
    let start = Math.max(clip.start, within?.start ?? 0)
    let end = Math.min(clip.end, within?.end ?? clip.end)
    // A hidden stretch may reach slightly into the clip next to it.
    for (const m of within ? clip.tape.edits.moments : [])
      if (m.hidden && m.start < end && m.end > start) {
        if (m.start <= start) start = m.end
        else end = m.start
      }
    if (end - start < 0.1) continue
    const last = parts.at(-1)
    if (last && Math.abs(last[1] - start) < 0.01) last[1] = end
    else parts.push([start, end])
  }
  return parts
}

/** Hand clips from one tape to the share menu, or save them as one file. */
export async function share(clips: Clip[], name: string, within?: Moment) {
  const [first] = clips
  if (!first) return
  const readyFile = !within && clips.length === 1 && first.file
  const tape = first.tape.id
  notify("Preparing the video…")
  const res = await (readyFile
    ? fetch(`/media/clips/${tape}/${readyFile}`)
    : fetch("/api/export", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ tape, parts: stretches(clips, within) }),
      })
  ).catch(() => null)
  if (!res?.ok) return notify("Could not prepare the video.")
  const file = new File([await res.blob()], `${name.replace(/[/\\:]/g, "-")}.mp4`, {
    type: "video/mp4",
  })
  if (matchMedia("(pointer: coarse)").matches && navigator.canShare?.({ files: [file] })) {
    try {
      await navigator.share({ files: [file] })
      return
    } catch (e) {
      if ((e as Error).name === "AbortError") return
    }
  }
  const link = document.createElement("a")
  link.href = URL.createObjectURL(file)
  link.download = file.name
  link.click()
  setTimeout(() => URL.revokeObjectURL(link.href), 60_000)
  notify("Saved to your downloads")
}
