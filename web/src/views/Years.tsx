import { useMemo } from "react"
import { formatDate, formatDay, formatHours, yearOf } from "../dates"
import { Icon } from "../icons"
import { shuffled, totalLength, watchable } from "../model"
import { play, useLibrary } from "../store"
import type { Clip } from "../types"
import { Button, ClipGrid, Collage, EventCard, go } from "../ui"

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
  const days = [...lib.days].filter(([day]) => day.startsWith(`${chosen}-`))
  const months = Map.groupBy(days, ([day]) => day.slice(0, 7))
  const undated = clips.filter((c) => !c.when?.day)
  return (
    <div className="page">
      <YearBars selected={chosen} />
      <div className="title-row">
        <div>
          <h1>{chosen}</h1>
          <p>
            {formatHours(totalLength(clips))} in {clips.length} clips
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
      {[...months].map(([month, inMonth]) => (
        <section key={month} className="block">
          <h2>{formatDate(month)}</h2>
          <div className="events">
            {inMonth.map(([day, ofDay]) => (
              <DayCard key={day} day={day} clips={ofDay} />
            ))}
          </div>
        </section>
      ))}
      {undated.length > 0 && (
        <section className="block">
          {days.length > 0 && <h2>Some time in {chosen}</h2>}
          <ClipGrid key={chosen} clips={undated} name={String(chosen)} />
        </section>
      )}
    </div>
  )
}

function DayCard({ day, clips }: { day: string; clips: Clip[] }) {
  const names = new Set(clips.flatMap((c) => c.title ?? []))
  return (
    <Collage
      href={`/day/${day}`}
      title={[...names].slice(0, 2).join(", ") || formatDate(day)}
      about={[names.size && formatDate(day), formatHours(totalLength(clips))]
        .filter(Boolean)
        .join(" · ")}
      clips={clips}
    />
  )
}

export function DayPage({ day }: { day: string }) {
  const { days } = useLibrary()
  const clips = days.get(day) ?? []
  const all = [...days.keys()]
  const at = all.indexOf(day)
  const title = formatDay(day)
  const step = (to: string | undefined, label: string) =>
    to && (
      <a className="crumb" href={`/day/${to}`} onClick={go}>
        {label}: {formatDate(to)}
      </a>
    )
  return (
    <div className="page">
      <a className="crumb" href={`/years/${day.slice(0, 4)}`} onClick={go}>
        <Icon name="back" /> {day.slice(0, 4)}
      </a>
      <div className="title-row">
        <div>
          <h1>{title}</h1>
          <p>
            {formatHours(totalLength(clips))} in {clips.length} clips
          </p>
        </div>
        <div className="actions">
          <Button primary icon="play" onClick={() => play(clips, 0, title)}>
            Play the day
          </Button>
        </div>
      </div>
      <ClipGrid key={day} clips={clips} name={title} />
      <div className="title-row">
        {step(all[at - 1], "Before")}
        {step(all[at + 1], "Next")}
      </div>
    </div>
  )
}
