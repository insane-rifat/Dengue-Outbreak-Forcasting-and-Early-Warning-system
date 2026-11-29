// Small helper for calling the backend. Every page gets its data from here, never from hard-coded numbers.
//
// Two modes:
// - normal (laptop): calls the FastAPI server at /api/...
// - static (GitHub Pages, built with VITE_STATIC=1): reads JSON files exported by
//   `python -m denguewatch export-static`, e.g. /api/overview -> data/overview.json.
//   The daily GitHub job re-exports them, so the numbers still come from the database.
export const STATIC = import.meta.env.VITE_STATIC === '1'
const BASE = import.meta.env.BASE_URL || '/'

export function dataUrl(path) {
  const clean = path.split('?')[0].replace(/^\//, '')
  return `${BASE}data/${clean}.json`
}

export function exportUrl(name) {
  return STATIC ? `${BASE}data/export/${name}` : `/api/export/${name}`
}

export async function api(path, options = {}) {
  const url = STATIC ? dataUrl(path) : `/api${path}`
  if (STATIC && options.method && options.method !== 'GET') {
    throw new Error('This public demo is read-only. Admin actions work on the laptop version.')
  }
  const res = await fetch(url, STATIC ? {} : { credentials: 'include', ...options })
  if (!res.ok) {
    let detail = res.statusText
    try { detail = (await res.json()).detail || detail } catch { /* not JSON */ }
    const err = new Error(detail)
    err.status = res.status
    throw err
  }
  const type = res.headers.get('content-type') || ''
  return type.includes('application/json') ? res.json() : res.text()
}

import { useEffect, useState } from 'react'

// Loads data and tracks loading / error state, so every page can show those states.
export function useApi(path, deps = []) {
  const [state, setState] = useState({ data: null, error: null, loading: true })
  const [tick, setTick] = useState(0)
  useEffect(() => {
    let alive = true
    setState((s) => ({ ...s, loading: true }))
    api(path)
      .then((data) => alive && setState({ data, error: null, loading: false }))
      .catch((error) => alive && setState({ data: null, error, loading: false }))
    return () => { alive = false }
  }, [path, tick, ...deps])
  return { ...state, reload: () => setTick((t) => t + 1) }
}
