import type { When } from "./types"

const MONTHS =
  "January February March April May June July August September October November December".split(" ")

/** "1983", "1983-05" and "1983-05-17" as a fractional year. */
export function dateValue(date: string): number {
  const [year = 0, month, day] = date.split(/[-T]/).map(Number)
  return year + (month ? (month - 1) / 12 : 0) + (day ? (day - 1) / 372 : 0)
}

export function formatDate(date: string): string {
  const [year, month, day] = date.split(/[-T]/)
  if (!month) return year ?? ""
  const name = MONTHS[Number(month) - 1] ?? ""
  return day ? `${Number(day)} ${name} ${year}` : `${name} ${year}`
}

export function when(date: string, approx = false): When {
  return {
    value: dateValue(date),
    text: `${approx ? "c. " : ""}${formatDate(date)}`,
    approx,
    day: date.length === 10 ? date : null,
  }
}

/** A guess for a spot on a tape whose label only says when it starts and ends. */
export function between(from: string, to: string | null, share: number): When {
  const a = dateValue(from)
  const b = to ? Math.max(a, to.length === 4 ? dateValue(to) + 0.99 : dateValue(to)) : a
  const value = a + (b - a) * share
  return { value, text: `c. ${Math.floor(value)}`, approx: true, day: null }
}

/** "Saturday 14 August 1982" */
export const formatDay = (day: string) =>
  `${new Date(`${day}T12:00`).toLocaleDateString("en", { weekday: "long" })} ${formatDate(day)}`

export const yearOf = (w: When) => Math.floor(w.value + 1e-9)

export function formatLength(seconds: number): string {
  const s = Math.round(seconds)
  const h = Math.floor(s / 3600)
  const m = Math.floor((s % 3600) / 60)
  const pad = (n: number) => String(n).padStart(2, "0")
  return h ? `${h}:${pad(m)}:${pad(s % 60)}` : `${m}:${pad(s % 60)}`
}

export function formatHours(seconds: number): string {
  if (seconds < 60) return `${Math.round(seconds)} s`
  const m = Math.round(seconds / 60)
  return m < 60 ? `${m} min` : `${Math.floor(m / 60)} h${m % 60 ? ` ${m % 60} min` : ""}`
}
