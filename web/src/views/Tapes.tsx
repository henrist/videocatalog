import { useEffect, useMemo, useState } from "react"
import { formatDate, formatDay, formatHours, formatLength } from "../dates"
import { folderFiles, useFolders } from "../folders"
import { Icon } from "../icons"
import { best, tapeEvents, tapeNumber, tapeTitle, totalLength } from "../model"
import { editRange, play, type Range, useLibrary } from "../store"
import type { Clip, Event, Tape } from "../types"
import { Button, ClipCard, Frames, go, PlayButtons } from "../ui"
import { TapeStrip } from "./TapeStrip"

/** Only there when the server has a place for the files. */
function FilesInFolders() {
  const lib = useLibrary()
  const { progress, start, stop } = useFolders()
  const files = useMemo(() => folderFiles(lib), [lib])
  if (!progress) return null
  const { running, done, total, failed } = progress
  return (
    <section className="block">
      <h2>Files in folders</h2>
      <p>
        {running
          ? `${done} of ${total || files.length} clips are in place. You can leave this page.`
          : `Save all ${files.length} clips as files, with a folder for every year and event. Do it again after changes, and only what changed is moved or made.`}
      </p>
      {failed > 0 && <p>{failed} could not be made. Save again to retry them.</p>}
      {!running && total > 0 && !failed && <p>{`${done} of ${total} clips are in place.`}</p>}
      {running ? (
        <Button icon="close" onClick={stop}>
          Stop
        </Button>
      ) : (
        <Button icon="share" onClick={() => start(files)}>
          Save the files
        </Button>
      )}
    </section>
  )
}

function tapeDates(t: Tape) {
  const { date_from, date_to } = t.info
  if (t.edits.tape.date) return formatDate(t.edits.tape.date)
  const filmed = t.recordings
  if (filmed.length)
    return `${formatDate(filmed[0]?.filmed.slice(0, 7) ?? "")} to ${formatDate(filmed.at(-1)?.filmed.slice(0, 7) ?? "")}`
  if (!date_from) return null
  return date_to && date_to !== date_from
    ? `${formatDate(date_from)} to ${formatDate(date_to)}`
    : formatDate(date_from)
}

export function Tapes() {
  const lib = useLibrary()
  const groups = Map.groupBy(lib.tapes, (t) => t.info.format ?? "Other")
  return (
    <div className="page">
      <h1>Tapes</h1>
      {[...groups].map(([format, tapes]) => (
        <section key={format} className="block">
          <h2>{format}</h2>
          <div className="tapes">
            {tapes.map((t) => {
              const clips = lib.byTape.get(t.id) ?? []
              const shown = clips.filter((c) => !c.hidden)
              const [cover] = best(shown, 1)
              return (
                <a key={t.id} className="tape" href={`/tape/${t.id}`} onClick={go}>
                  <div className="cover">
                    {cover ? (
                      <Frames clip={cover} scrub={false} />
                    ) : (
                      <div className="frames empty">{tapeNumber(t)}</div>
                    )}
                  </div>
                  <div>
                    <b>{tapeTitle(t)}</b>
                    <span>
                      {[tapeDates(t), formatHours(t.split ? totalLength(shown) : t.duration)]
                        .filter(Boolean)
                        .join(" · ")}
                    </span>
                    {!t.split && <span className="note">Not cut into clips yet</span>}
                    {t.split && !shown.length && <span className="note">All hidden</span>}
                  </div>
                </a>
              )
            })}
          </div>
        </section>
      ))}
      <FilesInFolders />
    </div>
  )
}

export function TapePage({ id, onEdit }: { id: string; onEdit: (r: Range | Tape) => void }) {
  const lib = useLibrary()
  const [showHidden, setShowHidden] = useState(false)
  const [picking, setPicking] = useState<{ from: number; to: number } | null | false>(false)
  const tape = lib.tapes.find((t) => t.id === id)
  const all = lib.byTape.get(id) ?? []
  const clips = useMemo(() => (showHidden ? all : all.filter((c) => !c.hidden)), [all, showHidden])
  useEffect(() => {
    const esc = (e: KeyboardEvent) => e.key === "Escape" && setPicking(false)
    addEventListener("keydown", esc)
    return () => removeEventListener("keydown", esc)
  }, [])
  if (!tape) return <div className="page">There is no such tape.</div>

  const hidden = all.filter((c) => c.hidden).length
  const sections = intoSections(clips, tapeEvents(tape, all))
  const lo = picking ? Math.min(picking.from, picking.to) : -1
  const hi = picking ? Math.max(picking.from, picking.to) : -1
  const open = (c: Clip, i: number) => {
    if (picking === false) play(clips, i, tapeTitle(tape))
    else if (picking === null || picking.from !== picking.to)
      setPicking({ from: c.index, to: c.index })
    else setPicking({ ...picking, to: c.index })
  }
  const picked = all.slice(lo, hi + 1)
  const range = picked[0] && { tape, start: picked[0].start, end: picked.at(-1)?.end ?? 0 }

  return (
    <div className="page">
      <a className="crumb" href="/tapes" onClick={go}>
        <Icon name="back" /> Tapes
      </a>
      <div className="title-row">
        <div>
          <h1>{tapeTitle(tape)}</h1>
          <p>
            {[
              tape.info.format,
              `tape ${tapeNumber(tape)}`,
              tapeDates(tape),
              formatHours(tape.duration),
            ]
              .filter(Boolean)
              .join(" · ")}
          </p>
          {tape.info.label && tape.edits.tape.title && <p>Label: {tape.info.label}</p>}
          {tape.edits.tape.description && <p className="prose">{tape.edits.tape.description}</p>}
        </div>
        <div className="actions">
          <PlayButtons clips={clips} name={tapeTitle(tape)} label="Play the tape" />
          <Button icon="edit" onClick={() => onEdit(tape)}>
            Edit details
          </Button>
          {tape.split && (
            <Button
              icon="check"
              aria-pressed={picking !== false}
              onClick={() => setPicking(picking === false ? null : false)}
            >
              {picking === false ? "Select" : "Stop selecting"}
            </Button>
          )}
          {hidden > 0 && (
            <Button
              icon="hide"
              aria-pressed={showHidden}
              onClick={() => setShowHidden(!showHidden)}
            >
              {showHidden ? "Hide" : "Show"} {hidden} hidden
            </Button>
          )}
        </div>
      </div>
      <TapeStrip
        tape={tape}
        clips={all}
        onSeek={(c, at) => play(all, c.index, tapeTitle(tape), at)}
      />
      {!tape.split && (
        <p className="notice">
          This tape is not cut into clips yet, but you can watch all of it, and mark cuts yourself
          in the player.
        </p>
      )}
      {sections.map((s, n) => (
        <section key={s.key} className={s.event ? "section event-section" : "section"}>
          {s.event && s.event !== sections[n - 1]?.event && (
            <header>
              <h2>
                <a href={`/event/${s.event.key}`} onClick={go}>
                  {s.event.title}
                </a>
              </h2>
              <span>
                {formatLength(s.event.moment.start)} to {formatLength(s.event.moment.end)}
              </span>
              <Button
                icon="edit"
                aria-label="Edit event"
                onClick={() =>
                  s.event && onEdit({ tape, start: s.event.moment.start, end: s.event.moment.end })
                }
              />
            </header>
          )}
          {s.day && <h3>{formatDay(s.day)}</h3>}
          <div className="grid">
            {s.clips.map(([c, i]) => (
              <ClipCard
                key={c.key}
                clip={c}
                selected={c.index >= lo && c.index <= hi}
                onOpen={() => open(c, i)}
              />
            ))}
          </div>
        </section>
      ))}
      {picking !== false && (
        <div className="pickbar" role="status">
          <span>
            {range
              ? `${picked.length} clips, ${formatHours(range.end - range.start)}`
              : "Choose the first clip, then the last"}
          </span>
          {range && (
            <>
              <Button primary icon="tag" onClick={() => onEdit(range)}>
                Name or tag
              </Button>
              <Button
                icon="hide"
                onClick={() => {
                  editRange(range, () => ({ hidden: "other" }), "Hidden")
                  setPicking(null)
                }}
              >
                Hide
              </Button>
            </>
          )}
          <Button icon="close" aria-label="Stop selecting" onClick={() => setPicking(false)} />
        </div>
      )}
    </div>
  )
}

function intoSections(clips: Clip[], events: Event[]) {
  const sections: {
    key: string
    event: Event | null
    day: string | null
    clips: [Clip, number][]
  }[] = []
  clips.forEach((c, i) => {
    const middle = (c.start + c.end) / 2
    const event = events.find((e) => e.moment.start <= middle && middle < e.moment.end) ?? null
    const last = sections.at(-1)
    const day = c.when?.day ?? null
    if (last && last.event === event && last.day === day) last.clips.push([c, i])
    else sections.push({ key: `${event?.key}-${c.key}`, event, day, clips: [[c, i]] })
  })
  return sections
}
