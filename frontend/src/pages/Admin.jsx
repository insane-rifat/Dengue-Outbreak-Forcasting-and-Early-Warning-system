import { useState } from 'react'
import { api, useApi } from '../api.js'
import { useLang } from '../i18n/index.jsx'
import { Status } from '../components/common.jsx'

function Login({ onDone }) {
  const { t } = useLang()
  const [u, setU] = useState('admin')
  const [p, setP] = useState('')
  const [err, setErr] = useState(null)
  const submit = async (e) => {
    e.preventDefault()
    try {
      await api('/admin/login', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ username: u, password: p }) })
      onDone()
    } catch (x) { setErr(x.message) }
  }
  return (
    <form className="card login" onSubmit={submit}>
      <label>{t('username')}<input value={u} onChange={(e) => setU(e.target.value)} /></label>
      <label>{t('password')}<input type="password" value={p} onChange={(e) => setP(e.target.value)} /></label>
      <button type="submit">{t('login')}</button>
      {err && <p className="error">{err}</p>}
    </form>
  )
}

function Panel({ onLogout }) {
  const { t } = useLang()
  const jobs = useApi('/admin/jobs?limit=30')
  const quality = useApi('/admin/quality')
  const models = useApi('/models')
  const [msg, setMsg] = useState(null)
  const [file, setFile] = useState(null)
  const [prov, setProv] = useState('')

  const run = async (offline) => {
    const r = await api(`/admin/run?offline=${offline}`, { method: 'POST' })
    setMsg(r.started ? 'Started. Refresh the job list in a minute.' : r.message)
  }
  const upload = async (e) => {
    e.preventDefault()
    if (!file || !prov) return setMsg('Choose a file and describe where it came from.')
    const fd = new FormData()
    fd.append('file', file)
    fd.append('provenance', prov)
    try {
      const r = await api('/admin/upload-csv', { method: 'POST', body: fd })
      setMsg(`Accepted dates: ${r.accepted_dates}, sent to review: ${r.review_dates}, bad lines: ${r.errors?.length || 0}`)
      quality.reload()
    } catch (x) { setMsg(x.message) }
  }
  const approve = async (id) => {
    await api(`/admin/models/${id}/approve`, { method: 'POST' })
    models.reload()
  }
  const logout = async () => { await api('/admin/logout', { method: 'POST' }); onLogout() }
  const q = quality.data
  return (
    <section className="admin">
      <div className="row">
        <button onClick={() => run(false)}>{t('run_now')}</button>
        <button onClick={() => run(true)}>{t('run_offline')}</button>
        <button onClick={() => { jobs.reload(); quality.reload() }}>↻</button>
        <button className="secondary" onClick={logout}>{t('logout')}</button>
      </div>
      {msg && <p className="info">{msg}</p>}

      <h3>{t('upload_csv')}</h3>
      <form className="row" onSubmit={upload}>
        <input type="file" accept=".csv" onChange={(e) => setFile(e.target.files[0])} />
        <input placeholder={t('provenance')} value={prov} onChange={(e) => setProv(e.target.value)} size={40} />
        <button type="submit">Upload</button>
      </form>

      <h3>{t('quality')}</h3>
      <Status loading={quality.loading} error={quality.error} />
      {q && (
        <>
          <p>Documents: {Object.entries(q.documents_by_status).map(([k, v]) => `${k} ${v}`).join(', ') || 'none'} · missing day rows: {q.daily_missing_rows} · revised values kept: {q.revised_values_kept}</p>
          <table>
            <thead><tr><th>Region</th><th>First day</th><th>Last day</th><th>Days</th><th>Complete weeks</th><th>Incomplete weeks</th></tr></thead>
            <tbody>{q.daily_observed.map((d) => (
              <tr key={d.region}><td>{d.region}</td><td>{d.first}</td><td>{d.last}</td><td>{d.days}</td>
                <td>{q.weekly[d.region]?.complete ?? '–'}</td><td>{q.weekly[d.region]?.incomplete ?? '–'}</td></tr>
            ))}</tbody>
          </table>
          <h3>{t('review_queue')} ({q.review_queue.length})</h3>
          <table>
            <thead><tr><th>Doc</th><th>Date</th><th>Status</th><th>Reason</th></tr></thead>
            <tbody>{q.review_queue.map((r) => <tr key={r.document_id}><td>{r.document_id}</td><td>{r.report_date}</td><td>{r.status}</td><td className="small">{r.reason}</td></tr>)}</tbody>
          </table>
        </>
      )}

      <h3>{t('models')}</h3>
      <table>
        <thead><tr><th>ID</th><th>Name</th><th>Status</th><th>Backtest MAE</th><th></th></tr></thead>
        <tbody>{(models.data || []).map((m) => (
          <tr key={m.id}><td>{m.id}</td><td>{m.name}</td><td>{m.status}</td>
            <td>{m.scores?.overall?.[0]?.mae?.toFixed(1) ?? '–'} (n={m.scores?.overall?.[0]?.n ?? 0})</td>
            <td>{m.status === 'candidate' && <button onClick={() => approve(m.id)}>{t('approve')}</button>}</td></tr>
        ))}</tbody>
      </table>

      <h3>{t('jobs')}</h3>
      <table>
        <thead><tr><th>Started</th><th>Step</th><th>Status</th><th>Message</th></tr></thead>
        <tbody>{(jobs.data || []).map((j) => (
          <tr key={j.id}><td>{j.started_at?.slice(0, 19)}</td><td>{j.step || j.job}</td>
            <td className={`st-${j.status}`}>{j.status}</td><td className="small">{j.message?.slice(0, 160)}</td></tr>
        ))}</tbody>
      </table>
    </section>
  )
}

export default function Admin() {
  const me = useApi('/admin/me')
  if (me.loading) return null
  return me.data ? <Panel onLogout={me.reload} /> : <Login onDone={me.reload} />
}
