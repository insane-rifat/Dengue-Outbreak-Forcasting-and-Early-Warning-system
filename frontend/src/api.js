// Small helper for calling the backend. Every page gets its data from here, never from hard-coded numbers.
export async function api(path, options = {}) {
  const res = await fetch(`/api${path}`, { credentials: 'include', ...options })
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
