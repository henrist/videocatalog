import { useEffect, useState } from "react"
import { Icon, type IconName } from "./icons"
import { shuffled, watchable } from "./model"
import {
  loadLibrary,
  play,
  type Range,
  useMaybeLibrary,
  usePath,
  usePlaying,
  useToast,
} from "./store"
import type { Tape } from "./types"
import { Button, go } from "./ui"
import { Ask } from "./views/Ask"
import { DetailsSheet } from "./views/DetailsSheet"
import { Events, Home } from "./views/Home"
import { Listen } from "./views/Listen"
import { People, PersonPage } from "./views/People"
import { Player } from "./views/Player"
import { EventPage, Search, Similar, ThemePage } from "./views/Search"
import { TapePage, Tapes } from "./views/Tapes"
import { DayPage, Years } from "./views/Years"

const NAV: [string, IconName, string][] = [
  ["/", "home", "Home"],
  ["/years", "years", "Years"],
  ["/people", "people", "People"],
  ["/tapes", "tapes", "Tapes"],
  ["/search", "search", "Search"],
]

export function App() {
  const lib = useMaybeLibrary()
  const path = usePath()
  const playing = usePlaying()
  const toast = useToast()
  const [error, setError] = useState("")
  const [editing, setEditing] = useState<Range | Tape | null>(null)

  const load = () => {
    setError("")
    loadLibrary().catch((e) => setError(e.message))
  }
  useEffect(load, [])

  const surprise = () => lib && play(shuffled(watchable(lib.visible)), 0, "Surprise me")
  useEffect(() => {
    const down = (e: KeyboardEvent) => {
      if (
        (e.target as HTMLElement).closest("input, textarea, select, dialog") ||
        e.metaKey ||
        e.ctrlKey
      )
        return
      if (e.key === "s") surprise()
      if (e.key === "/") {
        e.preventDefault()
        document.querySelector<HTMLAnchorElement>('nav.main a[href="/search"]')?.click()
      }
    }
    addEventListener("keydown", down)
    return () => removeEventListener("keydown", down)
  })

  if (error)
    return (
      <div className="page start">
        <h1>Cannot reach the catalog</h1>
        <p>{error}</p>
        <Button primary onClick={load}>
          Try again
        </Button>
      </div>
    )
  if (!lib) return <div className="start" aria-busy="true" />

  const [route = "", query] = path.split("?")
  const [, page, ...rest] = route.split("/").map(decodeURIComponent)
  const view = () => {
    if (page === "years") return <Years year={rest[0] ? Number(rest[0]) : undefined} />
    if (page === "tapes") return <Tapes />
    if (page === "tape") return <TapePage key={rest[0]} id={rest[0] ?? ""} onEdit={setEditing} />
    if (page === "day") return <DayPage day={rest[0] ?? ""} />
    if (page === "people") return <People />
    if (page === "listen") return <Listen />
    if (page === "ask") return <Ask start={new URLSearchParams(query).get("first")} />
    if (page === "person") return <PersonPage key={rest[0]} name={rest[0] ?? ""} />
    if (page === "events") return <Events />
    if (page === "event") return <EventPage id={rest.join("/")} onEdit={setEditing} />
    if (page === "similar")
      return <Similar key={route} tape={rest[0] ?? ""} time={Number(rest[1])} />
    if (page === "theme") return <ThemePage name={rest[0] ?? ""} />
    if (page === "search")
      return <Search key={query?.replace(/&?q=[^&]*/, "")} params={new URLSearchParams(query)} />
    return <Home />
  }
  const active = `/${page === "tape" ? "tapes" : page === "day" ? "years" : page === "person" || page === "ask" ? "people" : page === "events" || page === "event" ? "" : page}`

  return (
    <>
      <nav className="main">
        {NAV.map(([href, icon, label]) => (
          <a
            key={href}
            href={href}
            onClick={go}
            aria-current={href === active ? "page" : undefined}
          >
            <Icon name={icon} />
            <span>{label}</span>
          </a>
        ))}
        <button type="button" onClick={surprise}>
          <Icon name="shuffle" />
          <span>Surprise me</span>
        </button>
      </nav>
      <main>{view()}</main>
      {playing && <Player playing={playing} onEdit={setEditing} paused={editing !== null} />}
      {editing && <DetailsSheet target={editing} onClose={() => setEditing(null)} />}
      {toast && (
        <div className="toast" role="status">
          {toast.text}
          {toast.undo && (
            <button type="button" onClick={toast.undo}>
              Undo
            </button>
          )}
        </div>
      )}
    </>
  )
}
