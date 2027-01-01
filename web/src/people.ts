import { useEffect, useMemo } from "react"
import { type Scene, toScenes } from "./looks"
import type { Library } from "./model"
import { createStore, notify, useLibrary, useStore } from "./store"
import type { Clip } from "./types"

/** One person followed through a scene, with the time of their best picture. */
export interface Sighting {
  tape: string
  start: number
  end: number
  time: number
  face: number
}

/** Someone with a name, or faces that look like the same person and still need one. */
export interface Group {
  name: string | null
  maybe: string | null
  faces: Sighting[]
}

const people = createStore<Group[] | null>(null)
let asked = false

async function load() {
  const res = await fetch("/api/people").catch(() => null)
  if (res?.ok) people.set(await res.json())
}

export function usePeople(): Group[] | null {
  useEffect(() => {
    if (asked) return
    asked = true
    load()
  }, [])
  return useStore(people)
}

export interface Change {
  action: "name" | "reject" | "ignore"
  faces: Sighting[]
  name?: string
}

/** What the server answers, or null after telling why it did not work. */
async function post(path: string, body: unknown) {
  try {
    const res = await fetch(path, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    })
    if (res.status === 409) {
      notify((await res.json()).detail)
      people.set(await (await fetch("/api/people")).json())
      return null
    }
    if (!res.ok) throw new Error()
    return await res.json()
  } catch {
    notify("Could not save. Check the connection and try again.")
    return null
  }
}

let unsaved = 0
addEventListener("beforeunload", (e) => unsaved && e.preventDefault())
let last: Promise<unknown> = Promise.resolve()
/** One at a time, so that quick answers are saved in order. */
function inOrder(path: string, body: unknown) {
  unsaved++
  const sent = last.then(() => post(path, body)).finally(() => unsaved--)
  last = sent
  return sent
}

/** Save all that one answer says about some faces. Gives what undoPeople needs, if it was saved. */
export async function changePeople(...changes: Change[]): Promise<string | null> {
  const body = changes.map(({ faces, ...change }) => ({
    ...change,
    faces: faces.map(({ tape, time, face }) => ({ tape, time, face })),
  }))
  const answer: { groups: Group[]; id: string } | null = await inOrder("/api/people", body)
  if (answer) people.set(answer.groups)
  return answer?.id ?? null
}

/** Take back an answer, if nothing was saved after it. */
export async function undoPeople(answer: string): Promise<boolean> {
  const groups: Group[] | null = await inOrder(`/api/people/undo/${answer}`, {})
  if (groups) people.set(groups)
  return !!groups
}

export const faceUrl = (s: Sighting) => `/media/faces/${s.tape}/${s.face}.webp?t=${s.time}`

export interface Person {
  name: string
  faces: Sighting[]
  scenes: Scene[]
}

const byDate = (a: Scene, b: Scene) =>
  (a.clip.when?.value ?? 9999) - (b.clip.when?.value ?? 9999) || a.time - b.time

function toPerson(lib: Library, name: string, faces: Sighting[]): Person {
  const tagged = (lib.tags.get(name) ?? []).map((c) => ({ tape: c.tape.id, time: c.start }))
  return { name, faces, scenes: toScenes(lib, [...faces, ...tagged]).sort(byDate) }
}

export function usePerson(name: string): Person {
  const lib = useLibrary()
  const groups = usePeople()
  return useMemo(
    () => toPerson(lib, name, groups?.find((g) => g.name === name)?.faces ?? []),
    [lib, groups, name],
  )
}

const nobody: string[] = []

/** Everyone with a name, those seen most first. */
export function useNamed(): Group[] {
  const groups = usePeople()
  return useMemo(
    () =>
      (groups ?? [])
        .filter((g) => g.name && g.faces.length)
        .sort((a, b) => b.faces.length - a.faces.length),
    [groups],
  )
}

/** The names of those seen in each clip, by clip key. */
export function useNames(): Map<string, string[]> {
  const lib = useLibrary()
  const named = useNamed()
  return useMemo(() => {
    const names = new Map<string, string[]>()
    for (const { name, faces } of named)
      for (const { clip } of toScenes(lib, faces))
        names.set(clip.key, [...(names.get(clip.key) ?? nobody), name as string])
    return names
  }, [lib, named])
}

export const useWho = (clip: Clip) => useNames().get(clip.key) ?? nobody
