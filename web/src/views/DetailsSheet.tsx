import { type FormEvent, useEffect, useRef, useState } from "react"
import { formatHours } from "../dates"
import { Icon } from "../icons"
import { emptyDetails, sameRange, tapeTitle } from "../model"
import { editRange, editTape, type Range, useLibrary } from "../store"
import type { Details, HiddenReason, Tape } from "../types"
import { Button } from "../ui"

const isTape = (t: Range | Tape): t is Tape => "edits" in t

/** Name, date and tags for a tape or any stretch of it. */
export function DetailsSheet({ target, onClose }: { target: Range | Tape; onClose: () => void }) {
  const lib = useLibrary()
  const dialog = useRef<HTMLDialogElement>(null)
  const existing = isTape(target)
    ? target.edits.tape
    : target.tape.edits.moments.find((m) => sameRange(m, target.start, target.end))
  const [d, setD] = useState<Details>(existing ?? emptyDetails)
  const [tag, setTag] = useState("")
  const set = (patch: Partial<Details>) => setD({ ...d, ...patch })
  const name = useRef<HTMLInputElement>(null)
  useEffect(() => {
    dialog.current?.showModal()
    name.current?.focus()
  }, [])

  const add = (name: string) => {
    const clean = name.trim()
    if (clean && !d.tags.includes(clean)) set({ tags: [...d.tags, clean] })
    setTag("")
  }
  const typed = tag.trim().toLocaleLowerCase("nb")
  const tape = isTape(target) ? target : target.tape
  const nearby = new Set(tape.edits.moments.flatMap((m) => m.tags))
  const suggestions = [...lib.tags.keys()]
    .sort((a, b) => Number(nearby.has(b)) - Number(nearby.has(a)))
    .filter((t) => !d.tags.includes(t) && t.toLocaleLowerCase("nb").includes(typed))
    .slice(0, typed ? 8 : 14)
  const validDate = !d.date || /^\d{4}(-\d{2}(-\d{2})?)?$/.test(d.date)

  const save = (e: FormEvent) => {
    e.preventDefault()
    if (!validDate) return
    const pending = tag.trim()
    const next = {
      ...d,
      title: d.title?.trim() || null,
      description: d.description?.trim() || null,
      date: d.date || null,
      tags: pending && !d.tags.includes(pending) ? [...d.tags, pending] : d.tags,
    }
    if (isTape(target)) editTape(target.id, (x) => ({ ...x, tape: next }), "Saved")
    else editRange(target, () => next, "Saved")
    onClose()
  }

  return (
    <dialog ref={dialog} className="sheet" onClose={onClose} onKeyDown={(e) => e.stopPropagation()}>
      <form onSubmit={save}>
        <header>
          <h2>
            {isTape(target)
              ? "Whole tape"
              : `${formatHours(target.end - target.start)} on ${tapeTitle(target.tape)}`}
          </h2>
          <Button icon="close" aria-label="Close" onClick={onClose} />
        </header>
        <label>
          Name
          <input
            ref={name}
            value={d.title ?? ""}
            onChange={(e) => set({ title: e.target.value })}
            placeholder={isTape(target) ? (target.info.label ?? "") : "What is happening?"}
          />
        </label>
        <label>
          People, places and things
          <span className="tagfield">
            {d.tags.map((t) => (
              <button
                key={t}
                type="button"
                className="tag on"
                onClick={() => set({ tags: d.tags.filter((x) => x !== t) })}
              >
                {t}
                <Icon name="close" />
              </button>
            ))}
            <input
              value={tag}
              onChange={(e) => setTag(e.target.value)}
              onKeyDown={(e) => {
                if ((e.key === "Enter" || e.key === ",") && tag.trim()) {
                  e.preventDefault()
                  const known = suggestions.find((s) => s.toLocaleLowerCase("nb") === typed)
                  add(known ?? tag)
                } else if (e.key === "Backspace" && !tag) set({ tags: d.tags.slice(0, -1) })
              }}
              placeholder="Add"
              enterKeyHint="done"
            />
          </span>
        </label>
        <div className="tags">
          {suggestions.map((t) => (
            <button key={t} type="button" className="tag" onClick={() => add(t)}>
              {t}
            </button>
          ))}
        </div>
        <div className="pair">
          <label>
            Date
            <input
              value={d.date ?? ""}
              onChange={(e) => set({ date: e.target.value })}
              placeholder="1983 or 1983-05-17"
              aria-invalid={!validDate}
            />
          </label>
          <label className="check">
            <input
              type="checkbox"
              checked={d.approx}
              onChange={(e) => set({ approx: e.target.checked })}
            />
            Not sure
          </label>
        </div>
        {!validDate && <p className="error">Write a year, or a date like 1983-05-17.</p>}
        <label>
          Notes
          <textarea
            rows={3}
            value={d.description ?? ""}
            onChange={(e) => set({ description: e.target.value })}
          />
        </label>
        <label>
          Show it?
          <select
            value={d.hidden ?? ""}
            onChange={(e) => set({ hidden: (e.target.value || null) as HiddenReason | null })}
          >
            <option value="">Yes</option>
            <option value="tv">No, it is a TV recording</option>
            <option value="noise">No, it is noise or blank</option>
            <option value="other">No, other reason</option>
          </select>
        </label>
        <footer>
          <Button type="submit" primary icon="check">
            Save
          </Button>
        </footer>
      </form>
    </dialog>
  )
}
