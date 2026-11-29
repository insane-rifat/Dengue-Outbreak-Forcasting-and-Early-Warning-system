import { useApi } from '../api.js'
import { useLang } from '../i18n/index.jsx'

export function RiskBadge({ level }) {
  const { t } = useLang()
  if (!level) return <span className="badge badge-none">–</span>
  return <span className={`badge badge-${level.toLowerCase()}`}>{t(level)}</span>
}

export function Status({ loading, error, empty }) {
  const { t } = useLang()
  if (loading) return <p className="muted">{t('loading')}</p>
  if (error) return <p className="error">{t('error')}: {error.message}</p>
  if (empty) return <p className="muted">{t('empty')}</p>
  return null
}

export function regionLabel(r, lang) {
  if (!r) return ''
  return lang === 'bn' ? r.name_bn : r.name_en
}

export const fmt = (v) => (v === null || v === undefined || Number.isNaN(v) ? '–' : Math.round(v).toLocaleString())

// Data age, worked out in the browser from the newest DGHS report date, so a page that has not
// been refreshed for days still shows the right warning. The rules (days) come from
// config/settings.toml through /api/status, and match backend/denguewatch/risk/freshness.py.
export function dataFreshness(status, today = new Date()) {
  const cfg = status?.freshness?.config || {}
  const latest = status?.latest_report_date
  if (!latest) return { age_days: null, label: 'no data', reliable: false, widen_factor: null }
  const age = Math.floor((today - new Date(latest + 'T00:00:00')) / 86400000)
  const fresh = cfg.fresh_days ?? 3, ageing = cfg.ageing_days ?? 7, limit = cfg.not_reliable_after_days ?? 14
  const label = age <= fresh ? 'fresh' : age <= ageing ? 'ageing' : age <= limit ? 'stale' : 'not reliable'
  const widen = 1 + (cfg.widen_per_week ?? 0.5) * Math.max(0, (age - fresh) / 7)
  return { age_days: age, label, reliable: age <= limit, widen_factor: widen }
}

// Widen an 80% range on the log scale for display. The stored forecast never changes.
export function widenRange(value, lo, hi, factor) {
  if (value == null || lo == null || hi == null || !factor) return [lo, hi]
  const c = Math.log1p(value)
  return [Math.max(0, Math.expm1(c - (c - Math.log1p(lo)) * factor)), Math.expm1(c + (Math.log1p(hi) - c) * factor)]
}

export function FreshnessBadge({ fr }) {
  const { t } = useLang()
  if (!fr) return null
  const cls = { fresh: 'low', ageing: 'moderate', stale: 'high', 'not reliable': 'high' }[fr.label] || 'none'
  return <span className={`badge badge-${cls}`}>{t(`fresh_${fr.label.replace(' ', '_')}`)}</span>
}

export function ConditionBadge({ level }) {
  const { t } = useLang()
  if (!level) return <span className="badge badge-none">–</span>
  return <span className={`badge cond-${level.toLowerCase()}`}>{t(`cond_${level}`)}</span>
}

export const fill = (s, vars) => s.replace(/\{(\w+)\}/g, (_, k) => (vars[k] ?? ''))

export function modelLabel(t, name) {
  if (!name) return '–'
  const k = `m_${name}`
  const v = t(k)
  return v === k ? name : v
}

// "How these forecasts are made": the live method per level and horizon and its test error vs persistence.
export function MethodSummary() {
  const { t } = useLang()
  const { data } = useApi('/study')
  if (!data) return null
  const lines = []
  for (const [level, lvl] of Object.entries(data.levels || {})) {
    for (const [h, r] of Object.entries(lvl.horizons || {})) {
      const lv = r.live
      if (!lv) continue
      const pct = Math.round(Math.abs(lv.change_vs_persistence_pct))
      lines.push(fill(t('method_line'), {
        level: t(`level_${level}`), h, model: modelLabel(t, lv.model), mae: fmt(lv.mae), pmae: fmt(lv.persistence_mae),
        pct: fill(t(lv.change_vs_persistence_pct < 0 ? 'better_by' : 'worse_by'), { n: pct }),
      }))
    }
  }
  if (!lines.length) return null
  return (
    <div className="card">
      <h3>{t('method_title')}</h3>
      <ul>{lines.map((l) => <li key={l}>{l}</li>)}</ul>
      <p className="note">{t('dt_explain')} {t('method_note')}</p>
    </div>
  )
}
