import { notify, type Range } from "./store"
import type { Clip } from "./types"

/** Hand a stretch of tape to the share menu, or save it as a file. */
export async function share(range: Range, name: string, readyFile?: Clip["file"]) {
  notify("Preparing the video…")
  const res = await (readyFile
    ? fetch(`/media/clips/${range.tape.id}/${readyFile}`)
    : fetch("/api/export", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ tape: range.tape.id, start: range.start, end: range.end }),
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
