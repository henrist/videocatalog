import { useMemo } from "react"
import { formatHours, yearOf } from "../dates"
import { shuffled, totalLength, watchable } from "../model"
import { play, useLibrary } from "../store"
import { Button, ClipGrid, EventCard, go } from "../ui"

/** Hours filmed per year. Every bar opens its year. */
export function YearBars({ selected }: { selected?: number }) {
  const { years } = useLibrary()
  const all = [...years.keys()]
  const first = all[0]
  const last = all.at(-1)
  if (first === undefined || last === undefined) return null
  const span = Array.from({ length: last - first + 1 }, (_, i) => first + i)
  const length = new Map(span.map((y) => [y, totalLength(years.get(y) ?? [])]))
  const most = Math.max(...length.values())
  return (
    <nav className="years" aria-label="Years">
      {span.map((y) => {
        const seconds = length.get(y) ?? 0
        return (
          <a
            key={y}
            href={`/years/${y}`}
            onClick={go}
            className={y === selected ? "on" : seconds ? "" : "none"}
            aria-label={`${y}, ${formatHours(seconds)}`}
            title={`${y}: ${formatHours(seconds)}`}
          >
            <i style={{ height: `${(seconds / most) * 100}%` }} />
            <span>{`'${String(y).slice(2)}`}</span>
          </a>
        )
      })}
    </nav>
  )
}

export function Years({ year }: { year?: number }) {
  const lib = useLibrary()
  const chosen = year ?? [...lib.years.keys()][0]
  const clips = useMemo(
    () =>
      [...(lib.years.get(chosen ?? 0) ?? [])].sort(
        (a, b) =>
          (a.when?.value ?? 0) - (b.when?.value ?? 0) ||
          a.tape.id.localeCompare(b.tape.id) ||
          a.start - b.start,
      ),
    [lib, chosen],
  )
  const events = lib.events.filter((e) => e.when && yearOf(e.when) === chosen)
  const known = clips.filter((c) => c.when && !c.when.approx).length
  return (
    <div className="page">
      <YearBars selected={chosen} />
      <div className="title-row">
        <div>
          <h1>{chosen}</h1>
          <p>
            {formatHours(totalLength(clips))} in {clips.length} clips.{" "}
            {known < clips.length && "Some dates are guesses from the tape labels."}
          </p>
        </div>
        <div className="actions">
          <Button primary icon="play" onClick={() => play(clips, 0, String(chosen))}>
            Play the year
          </Button>
          <Button
            icon="shuffle"
            onClick={() => play(shuffled(watchable(clips)), 0, String(chosen))}
          >
            Shuffle
          </Button>
        </div>
      </div>
      {events.length > 0 && (
        <div className="events">
          {events.map((e) => (
            <EventCard key={e.key} event={e} />
          ))}
        </div>
      )}
      <ClipGrid key={chosen} clips={clips} name={String(chosen)} />
    </div>
  )
}
