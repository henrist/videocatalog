import { notify } from "./store"
import type { Clip } from "./types"

/** Clips that follow each other become one stretch. */
function stretches(clips: Clip[]): [number, number][] {
  const parts: [number, number][] = []
  for (const { start, end } of clips) {
    const last = parts.at(-1)
    if (last && Math.abs(last[1] - start) < 0.01) last[1] = end
    else parts.push([start, end])
  }
  return parts
}

/** Hand clips from one tape to the share menu, or save them as one file. */
export async function share(clips: Clip[], name: string) {
  const [first] = clips
  if (!first) return
  const readyFile = clips.length === 1 && first.file
  const tape = first.tape.id
  notify("Preparing the video…")
  const res = await (readyFile
    ? fetch(`/media/clips/${tape}/${readyFile}`)
    : fetch("/api/export", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ tape, parts: stretches(clips) }),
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
