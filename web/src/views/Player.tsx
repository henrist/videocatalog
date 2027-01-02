import { useEffect, useRef, useState } from "react"
import { formatLength } from "../dates"
import { Icon, type IconName } from "../icons"
import { highlight, tapeTitle } from "../model"
import { useWho } from "../people"
import { correct, useTranscript } from "../said"
import { share } from "../share"
import {
  clipRange,
  editRange,
  goTo,
  joinWithPrevious,
  navigate,
  notify,
  type Playing,
  play as playFrom,
  playhead,
  type Range,
  splitAt,
  stop,
  useLibrary,
} from "../store"
import type { Clip, HiddenReason } from "../types"
import { Frames } from "../ui"
import { markSeen } from "../watched"
import { caption } from "./Home"
import { TapeStrip } from "./TapeStrip"
import { Transcript } from "./Transcript"

const READING = "reading"

/** Clip files are small and start at once. The whole tape covers what has no file of its own. */
function source(clip: Clip) {
  if (clip.file) return { src: `/media/clips/${clip.tape.id}/${clip.file}`, offset: clip.start }
  if (clip.tape.video) return { src: `/media/tapes/${clip.tape.id}.mp4`, offset: 0 }
  return null
}

/** Point a video at a place in a clip, loading only if it is not there already. */
function cue(el: HTMLVideoElement, clip: Clip, time: number) {
  const media = source(clip)
  if (!media) return
  if (el.getAttribute("src") !== media.src) {
    el.src = media.src
    el.currentTime = time - media.offset
  } else if (Math.abs(el.currentTime + media.offset - time) > 0.4)
    el.currentTime = time - media.offset
}

export function Player({
  playing,
  onEdit,
  paused: covered,
}: {
  playing: Playing
  onEdit: (r: Range) => void
  paused: boolean
}) {
  const lib = useLibrary()
  const videos = useRef<(HTMLVideoElement | null)[]>([null, null])
  const front = useRef(0)
  const [, swapped] = useState(0)
  const [ready, setReady] = useState(false)
  const video = { current: videos.current[front.current] ?? null }
  const [time, setTime] = useState(0)
  const [isPaused, setPaused] = useState(false)
  const [idle, setIdle] = useState(false)
  const [captions, setCaptions] = useState(true)
  const [reading, setReading] = useState(localStorage.getItem(READING) === "yes")
  const [help, setHelp] = useState(false)

  const queued = playing.clips[playing.index] as Clip
  const own = lib.byTape.get(queued.tape.id) ?? []
  const begin = (c: Clip) => (playing.short ? highlight(c).start : c.start)
  const target = playing.at ?? begin(queued)
  // Edits replace clips while they play, so look up the clip that is there now.
  const clip = own.find((c) => c.key === queued.key) ?? own.find((c) => target < c.end) ?? queued
  const media = source(clip)
  // Whoever moves around in a highlight wants to see the rest of the clip.
  const [whole, setWhole] = useState(-1)
  const until = playing.short && whole !== playing.index ? highlight(clip).end : clip.end
  const next = playing.clips[playing.index + 1]
  const who = useWho(clip)
  const [lines, putLines] = useTranscript(clip.tape)
  const textBeside = reading && lines.length > 0
  const line =
    captions && !textBeside ? lines.find((l) => l.start <= time && time < l.end + 0.4) : undefined

  const seek = (t: number) => {
    const el = videos.current[front.current]
    if (el && media) el.currentTime = Math.max(0, t - media.offset)
    setTime(t)
    playhead.time = t
    setWhole(playing.index)
  }

  // Show the queued clip. The other video may already have it loaded.
  useEffect(() => {
    const here = videos.current[front.current]
    const there = videos.current[1 - front.current]
    if (!media || !here || !there) return
    const loaded = here.getAttribute("src") !== media.src && there.getAttribute("src") === media.src
    const el = loaded ? there : here
    if (loaded) {
      here.pause()
      front.current = 1 - front.current
      swapped((n) => n + 1)
    }
    cue(el, clip, target)
    setReady(el.readyState >= 2)
    setTime(target)
    playhead.time = target
    // After a cut or join the list changes, but a paused player stays paused.
    if (!isPaused || playing.at === undefined) el.play().catch(() => setPaused(true))
  }, [media?.src, target, playing.index, playing.at])

  // Get the next clip ready behind the current one.
  useEffect(() => {
    const el = videos.current[1 - front.current]
    const from = next && source(next)
    if (ready && el && next && from && from.src !== media?.src) cue(el, next, begin(next))
  }, [ready, next, media?.src])

  useEffect(() => {
    let frame = 0
    const tick = () => {
      const el = videos.current[front.current]
      if (el && media && !el.paused && !el.seeking && el.getAttribute("src") === media.src) {
        const now = el.currentTime + media.offset
        setTime(now)
        playhead.time = now
        if (now >= until - 0.03) {
          markSeen(clip.key)
          if (next) goTo(playing.index + 1)
          else el.pause()
        }
      }
      frame = requestAnimationFrame(tick)
    }
    frame = requestAnimationFrame(tick)
    return () => cancelAnimationFrame(frame)
  }, [clip, until, media?.src, next, playing.index])

  useEffect(() => () => void (document.fullscreenElement && document.exitFullscreen()), [])

  /** Go to any place on the tape, also outside what is playing. */
  const jump = (c: Clip, at: number) => {
    const index = playing.clips.findIndex((p) => p.key === c.key)
    setWhole(index)
    if (index >= 0) goTo(index, at)
    else playFrom(own, c.index, tapeTitle(clip.tape), at)
  }
  const jumpToWord = (word: number) => {
    const there = own.find((c) => word < c.end)
    const at = Math.max(there?.start ?? 0, word - 0.15)
    if (there?.key === clip.key) seek(at)
    else if (there) jump(there, at)
    video.current?.play()
  }
  const read = (on: boolean) => {
    localStorage.setItem(READING, on ? "yes" : "no")
    setReading(on)
  }
  const toggle = () => {
    const el = video.current
    if (el) el.paused ? el.play() : el.pause()
  }
  const favorite = () => editRange(clipRange(clip), (d) => ({ favorite: !d.favorite }))
  const hide = (hidden: HiddenReason) => {
    editRange(clipRange(clip), () => ({ hidden }), "Hidden")
    if (next) goTo(playing.index + 1)
  }
  const alike = () => navigate(`/similar/${clip.tape.id}/${time.toFixed(1)}`)
  const send = () => share([clip], caption(clip))
  const join = () => {
    const previous = own[clip.index - 1]
    if (!previous) return
    if (!previous.hidden !== !clip.hidden)
      return notify("Only one of these is hidden. Show or hide both first.")
    joinWithPrevious(clip)
  }
  const split = () => time > clip.start + 0.3 && time < clip.end - 0.3 && splitAt(clip.tape, time)
  const fullscreen = () =>
    document.fullscreenElement
      ? document.exitFullscreen()
      : document.documentElement.requestFullscreen?.()

  const keys: Record<string, () => void> = {
    " ": toggle,
    ArrowLeft: () => seek(time - 5),
    ArrowRight: () => seek(time + 5),
    ArrowUp: () => goTo(playing.index - 1),
    ArrowDown: () => goTo(playing.index + 1),
    l: favorite,
    t: () => onEdit(clipRange(clip)),
    h: () => hide("other"),
    n: () => hide("noise"),
    j: join,
    x: split,
    d: send,
    r: alike,
    c: () => setCaptions(!captions),
    w: () => read(!reading),
    m: () => {
      if (video.current) video.current.muted = !video.current.muted
    },
    f: fullscreen,
    "?": () => setHelp(!help),
    Escape: () => (help ? setHelp(false) : stop()),
  }
  const latest = useRef(keys)
  latest.current = keys
  useEffect(() => {
    const down = (e: KeyboardEvent) => {
      if (covered || e.metaKey || e.ctrlKey || e.altKey) return
      if ((e.target as HTMLElement).closest("textarea")) return
      const action = latest.current[e.key]
      if (!action) return
      e.preventDefault()
      e.stopImmediatePropagation()
      action()
    }
    addEventListener("keydown", down, true)
    return () => removeEventListener("keydown", down, true)
  }, [covered])

  useEffect(() => {
    if (covered) video.current?.pause()
  }, [covered])

  // Controls fade when nothing moves.
  useEffect(() => {
    let timer = 0
    const wake = () => {
      setIdle(false)
      clearTimeout(timer)
      timer = window.setTimeout(() => setIdle(true), 3000)
    }
    wake()
    const events = ["pointermove", "pointerdown", "keydown"] as const
    for (const e of events) addEventListener(e, wake)
    document.body.classList.add("playing")
    return () => {
      clearTimeout(timer)
      for (const e of events) removeEventListener(e, wake)
      document.body.classList.remove("playing")
    }
  }, [])

  useEffect(() => {
    const session = navigator.mediaSession
    if (!session) return
    session.metadata = new MediaMetadata({
      title: caption(clip),
      artist: clip.when?.text ?? "",
      album: tapeTitle(clip.tape),
    })
    session.setActionHandler("nexttrack", next ? () => goTo(playing.index + 1) : null)
    session.setActionHandler("previoustrack", playing.index ? () => goTo(playing.index - 1) : null)
  }, [clip, next, playing.index])

  const touch = useRef<{ x: number; y: number } | null>(null)
  const faded = idle && ready && !isPaused
  // The first tap on a phone only brings back the controls.
  const waking = useRef(false)
  const upcoming = playing.clips.slice(Math.max(0, playing.index - 1), playing.index + 14)
  const base = Math.max(0, playing.index - 1)
  const tool = (icon: IconName, label: string, key: string, action: () => void, filled = false) => (
    <button type="button" onClick={action} title={`${label} (${key.toUpperCase()})`}>
      <Icon name={icon} filled={filled} />
      <span>{label}</span>
    </button>
  )

  const player = (
    <div
      className={`player${faded ? " idle" : ""}${textBeside ? " beside" : ""}`}
      role="dialog"
      aria-label="Player"
    >
      {!ready && (
        <div className="poster">
          <Frames clip={clip} at={target} scrub={false} />
        </div>
      )}
      {!media && <p className="notice">This part of the tape has no video file yet.</p>}
      {[0, 1].map((slot) => (
        <video
          key={slot}
          ref={(el) => {
            videos.current[slot] = el
          }}
          className={slot === front.current ? (ready ? "" : "loading") : "behind"}
          playsInline
          preload="auto"
          onPointerDown={(e) => {
            waking.current = faded && e.pointerType === "touch"
          }}
          onClick={() => waking.current || toggle()}
          onCanPlay={() => slot === front.current && setReady(true)}
          onPlay={() => slot === front.current && setPaused(false)}
          onPause={() => slot === front.current && setPaused(true)}
          onEnded={() =>
            slot === front.current && (next ? goTo(playing.index + 1) : setPaused(true))
          }
          onTouchStart={(e) => {
            const t = e.touches[0]
            touch.current = t ? { x: t.clientX, y: t.clientY } : null
          }}
          onTouchEnd={(e) => {
            const t = e.changedTouches[0]
            if (!t || !touch.current) return
            const dx = t.clientX - touch.current.x
            const dy = t.clientY - touch.current.y
            if (Math.abs(dx) > 70 && Math.abs(dx) > Math.abs(dy) * 2)
              goTo(playing.index + (dx < 0 ? 1 : -1))
            else if (dy > 110 && dy > Math.abs(dx) * 2) stop()
          }}
        />
      ))}
      {line && <p className="captions">{line.text}</p>}

      <div className="p-top">
        <button type="button" className="round" onClick={stop} aria-label="Close the player">
          <Icon name="close" />
        </button>
        <div>
          <b>{caption(clip)}</b>
          <span>
            {[clip.when?.text, playing.name !== caption(clip) && playing.name]
              .filter(Boolean)
              .join(" · ")}
          </span>
        </div>
        {who.map((name) => (
          <button
            key={name}
            type="button"
            className="ontape"
            onClick={() => navigate(`/person/${encodeURIComponent(name)}`)}
          >
            <Icon name="people" /> <span>{name}</span>
          </button>
        ))}
        <button type="button" className="ontape" onClick={() => navigate(`/tape/${clip.tape.id}`)}>
          <Icon name="tapes" />
          <span>
            {caption(clip) === tapeTitle(clip.tape) ? "The whole tape" : tapeTitle(clip.tape)}
          </span>
        </button>
      </div>

      <div className="p-bottom">
        <div className="tools">
          <button
            type="button"
            className="round big"
            onClick={toggle}
            aria-label={isPaused ? "Play" : "Pause"}
          >
            <Icon name={isPaused ? "play" : "pause"} />
          </button>
          <button
            type="button"
            className="round"
            onClick={() => goTo(playing.index + 1)}
            disabled={!next}
            aria-label="Next clip"
          >
            <Icon name="next" />
          </button>
          <span className="clock">
            {formatLength(Math.max(0, time - clip.start))} / {formatLength(clip.end - clip.start)}
          </span>
          <span className="gap" />
          {tool("heart", "Like", "l", favorite, clip.favorite)}
          {tool("tag", "Name or tag", "t", () => onEdit(clipRange(clip)))}
          {tool("hide", "Hide", "h", () => hide("other"))}
          {clip.index > 0 && tool("join", "Join with previous", "j", join)}
          {tool("cut", "Cut here", "x", split)}
          {tool("alike", "More like this", "r", alike)}
          {tool("share", "Send", "d", send)}
          {clip.tape.transcript &&
            !textBeside &&
            tool("captions", "Captions", "c", () => setCaptions(!captions), captions)}
          {lines.length > 0 && tool("words", "Text", "w", () => read(!reading), textBeside)}
          {tool("full", "Full screen", "f", fullscreen)}
        </div>
        <input
          className="seek"
          type="range"
          aria-label="Place in the clip"
          min={clip.start}
          max={clip.end}
          step="0.1"
          value={Math.min(clip.end, Math.max(clip.start, time))}
          style={
            {
              "--done": `${((time - clip.start) / (clip.end - clip.start)) * 100}%`,
            } as React.CSSProperties
          }
          onChange={(e) => seek(Number(e.target.value))}
        />
        <div className="queue">
          {upcoming.map((c, i) => (
            <button
              type="button"
              key={c.key}
              className={base + i === playing.index ? "on" : ""}
              onClick={() => goTo(base + i)}
              aria-label={`${caption(c)}, ${formatLength(c.end - c.start)}`}
            >
              <Frames clip={c} scrub={false} />
            </button>
          ))}
        </div>
        <TapeStrip tape={clip.tape} clips={own} time={time} onSeek={jump} />
      </div>

      {help && (
        <div className="help">
          <h2>Keys</h2>
          <dl>
            {[
              ["Space", "Play or pause"],
              ["← →", "Back or forward 5 seconds"],
              ["↑ ↓", "Previous or next clip"],
              ["L", "Like"],
              ["T", "Name or tag"],
              ["H / N", "Hide / hide as noise"],
              ["J", "Join with the clip before"],
              ["X", "Cut here"],
              ["D", "Send or download"],
              ["R", "More like this"],
              ["W", "All that is said, as text"],
              ["C / M / F", "Captions / mute / full screen"],
              ["Esc", "Close"],
            ].map(([k, v]) => (
              <div key={k}>
                <dt>{k}</dt>
                <dd>{v}</dd>
              </div>
            ))}
          </dl>
        </div>
      )}
    </div>
  )
  return (
    <>
      {player}
      {textBeside && (
        <Transcript
          tape={clip.tape.id}
          lines={lines}
          time={time}
          onSeek={jumpToWord}
          onCorrect={async (said) => {
            const { id } = clip.tape
            const fixed = await correct(id, said, "Corrected", (before) => putLines(id, before))
            putLines(id, fixed)
            return fixed !== null
          }}
          onClose={() => read(false)}
        />
      )}
    </>
  )
}
