const KEY = "seen"

export function loadSeen(): Set<string> {
  try {
    return new Set(JSON.parse(localStorage.getItem(KEY) ?? "[]"))
  } catch {
    return new Set()
  }
}

export function markSeen(key: string) {
  const seen = loadSeen()
  if (seen.has(key)) return
  seen.add(key)
  try {
    localStorage.setItem(KEY, JSON.stringify([...seen]))
  } catch {
    // Private windows may refuse storage. Then nothing is remembered.
  }
}
