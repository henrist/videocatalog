export type HiddenReason = "tv" | "noise" | "other"

export interface Details {
  title: string | null
  description: string | null
  tags: string[]
  date: string | null
  approx: boolean
  hidden: HiddenReason | null
  favorite: boolean
}

export interface Moment extends Details {
  id: string
  start: number
  end: number
}

export interface Edits {
  version: 2
  rev: number
  tape: Details
  moments: Moment[]
  cuts_removed: number[]
  cuts_added: number[]
}

export interface ClipData {
  start: number
  end: number
  file: string | null
  blank: boolean
  poster: number | null
  lovely: number | null
}

export interface Tape {
  id: string
  info: {
    label: string | null
    format: string | null
    date_from: string | null
    date_to: string | null
  }
  duration: number
  split: boolean
  video: boolean
  pictures: boolean
  transcript: boolean
  clips: ClipData[]
  spoken: { time: number; date: string }[]
  recordings: { start: number; end: number; filmed: string }[]
  edits: Edits
}

/** A date with a sortable value, and whether it is a guess. */
export interface When {
  value: number
  text: string
  approx: boolean
  /** The full date, when it is known to the day. */
  day: string | null
}

/** One clip with everything that applies to it, from its tape and moments. */
export interface Clip extends ClipData {
  key: string
  tape: Tape
  index: number
  tags: string[]
  when: When | null
  title: string | null
  hidden: HiddenReason | null
  favorite: boolean
  moment: Moment | null
}

/** A moment worth browsing to, with its clips. */
export interface Event {
  key: string
  tape: Tape
  moment: Moment
  clips: Clip[]
  when: When | null
  title: string
}
