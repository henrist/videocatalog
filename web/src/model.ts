import { between, when } from "./dates"
import type { Clip, Details, Event, Moment, Tape, When } from "./types"

export const emptyDetails: Details = {
  title: null,
  description: null,
  tags: [],
  date: null,
  approx: false,
  hidden: null,
  favorite: false,
}

const SAME = 0.5
const covers = (m: Moment, a: number, b: number) => m.start <= (a + b) / 2 && (a + b) / 2 < m.end
/** New cuts may move a clip slightly. Short clips have less room, or they would match the next. */
export const sameRange = (m: Moment, a: number, b: number) => {
  const room = Math.min(SAME, (b - a) / 4)
  return Math.abs(m.start - a) <= room && Math.abs(m.end - b) <= room
}

function clipWhen(tape: Tape, moments: Moment[], start: number, end: number): When | null {
  const dated = moments.find((m) => m.date)
  if (dated?.date) return when(dated.date, dated.approx)
  const filmed = tape.recordings.find((r) => r.start <= start + 1 && start < r.end)
  if (filmed) return when(filmed.filmed.slice(0, 10))
  const { date, approx } = tape.edits.tape
  const exact = date?.length === 10 && !approx
  // The date is shown or said when a new day begins, so it holds until the next one.
  const known = tape.dates.findLast((d) => d.time < end)
  if (known && !exact) return when(known.date, known.time < start)
  if (date) return when(date, approx)
  const { date_from, date_to } = tape.info
  if (date_from) return between(date_from, date_to, start / tape.duration)
  const first = tape.dates[0]
  return first ? between(first.date, null, 0) : null
}

export function tapeClips(tape: Tape): Clip[] {
  const { tape: whole, moments } = tape.edits
  const narrowFirst = [...moments].sort((a, b) => a.end - a.start - (b.end - b.start))
  return tape.clips.map((c, index) => {
    const own = narrowFirst.filter((m) => covers(m, c.start, c.end))
    return {
      ...c,
      key: `${tape.id}@${c.start.toFixed(2)}`,
      tape,
      index,
      tags: [...new Set([...own.flatMap((m) => m.tags), ...whole.tags])],
      when: clipWhen(tape, own, c.start, c.end),
      title: own.find((m) => m.title)?.title ?? null,
      hidden: own.find((m) => m.hidden)?.hidden ?? whole.hidden ?? (c.blank ? "noise" : null),
      favorite: own.some((m) => m.favorite),
      moment: own.find((m) => m.title) ?? own[0] ?? null,
    }
  })
}

export const tapeTitle = (t: Tape) =>
  t.edits.tape.title ??
  t.info.label ??
  `${t.info.format === "Film" ? "Film" : "Tape"} ${tapeNumber(t)}`
export const tapeNumber = (t: Tape) =>
  t.id.replace(/^[^_-]*[_-]/, "").replace(/-01$/, (m) => (t.id.includes("_") ? m : ""))

function momentTitle(m: Moment): string {
  return m.title ?? (m.tags.length ? m.tags.join(", ") : "Untitled")
}

/** Moments with a name, or that span several clips. Marks on a single clip are not events. */
export function tapeEvents(tape: Tape, clips: Clip[]): Event[] {
  return tape.edits.moments
    .filter((m) => !m.hidden && (m.title || m.tags.length))
    .map((moment) => {
      const own = clips.filter((c) => covers(moment, c.start, c.end))
      return {
        key: `${tape.id}/${moment.id}`,
        tape,
        moment,
        clips: own.filter((c) => !c.hidden),
        when: own[0]?.when ?? null,
        title: momentTitle(moment),
      }
    })
    .filter((e) => e.clips.length > 1 || (e.moment.title && e.clips.length))
    .sort((a, b) => a.moment.start - b.moment.start)
}

export interface Library {
  tapes: Tape[]
  byTape: Map<string, Clip[]>
  clips: Clip[]
  visible: Clip[]
  events: Event[]
  tags: Map<string, Clip[]>
  years: Map<number, Clip[]>
  days: Map<string, Clip[]>
}

export function buildLibrary(tapes: Tape[], previous?: Library): Library {
  const byTape = new Map<string, Clip[]>()
  for (const tape of tapes) {
    const old = previous?.byTape.get(tape.id)
    byTape.set(tape.id, old && old[0]?.tape === tape ? old : tapeClips(tape))
  }
  const clips = [...byTape.values()].flat()
  const visible = clips.filter((c) => !c.hidden && c.tape.split)
  const tags = new Map<string, Clip[]>()
  const years = new Map<number, Clip[]>()
  const days = new Map<string, Clip[]>()
  const add = <K>(map: Map<K, Clip[]>, key: K, clip: Clip) => {
    const list = map.get(key)
    if (list) list.push(clip)
    else map.set(key, [clip])
  }
  for (const clip of visible) {
    for (const tag of clip.tags) add(tags, tag, clip)
    if (clip.when?.day) add(days, clip.when.day, clip)
    if (clip.when) add(years, Math.floor(clip.when.value + 1e-9), clip)
  }
  const byDate = (a: { when: When | null }, b: { when: When | null }) =>
    (a.when?.value ?? 9999) - (b.when?.value ?? 9999)
  return {
    tapes,
    byTape,
    clips,
    visible,
    events: tapes.flatMap((t) => tapeEvents(t, byTape.get(t.id) ?? [])).sort(byDate),
    tags: new Map([...tags].sort((a, b) => b[1].length - a[1].length)),
    years: new Map([...years].sort((a, b) => a[0] - b[0])),
    days: new Map([...days].sort((a, b) => a[0].localeCompare(b[0]))),
  }
}

export const totalLength = (clips: { start: number; end: number }[]) =>
  clips.reduce((sum, c) => sum + c.end - c.start, 0)

export function shuffled<T>(items: T[]): T[] {
  const out = [...items]
  for (let i = out.length - 1; i > 0; i--) {
    const j = Math.floor(Math.random() * (i + 1))
    const a = out[i] as T
    out[i] = out[j] as T
    out[j] = a
  }
  return out
}

/** Clips long enough to be worth showing on their own. */
export const watchable = (clips: Clip[]) => clips.filter((c) => c.end - c.start >= 6)

/** The clips that represent a group best: people in view if that is known, else the longest. */
export function best(clips: Clip[], count: number): Clip[] {
  const score = (c: Clip) => (c.blank ? -2 : (c.lovely ?? -1))
  return [...clips]
    .sort((a, b) => score(b) - score(a) || b.end - b.start - (a.end - a.start))
    .slice(0, count)
}

const HIGHLIGHT_SECS = 8

/** The part of a clip to show in highlights, around its best picture. */
export function highlight(c: Clip): { start: number; end: number } {
  const middle = c.poster ?? c.start + 0.35 * (c.end - c.start)
  const start = Math.max(c.start, Math.min(middle - HIGHLIGHT_SECS / 2, c.end - HIGHLIGHT_SECS))
  return { start, end: Math.min(c.end, start + HIGHLIGHT_SECS) }
}

/** The best clip from every part of a list, in the same order. */
export function highlights(clips: Clip[]): Clip[] {
  const good = watchable(clips)
  const count = Math.min(30, Math.ceil(good.length / 3))
  return Array.from({ length: count }, (_, i) =>
    best(good.slice((i * good.length) / count, ((i + 1) * good.length) / count), 1),
  ).flat()
}
