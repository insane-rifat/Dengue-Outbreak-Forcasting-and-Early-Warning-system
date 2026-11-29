import { useNavigate, useParams } from 'react-router-dom'
import { CartesianGrid, Legend, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { useApi } from '../api.js'
import { useLang } from '../i18n/index.jsx'
import { RiskBadge, Status, fmt, regionLabel } from '../components/common.jsx'

// Approximate grid positions of the ten regions (north at top) for a simple schematic map.
// A district-level Leaflet map is planned once a public boundary file is added.
const GRID = {
  RANGPUR: [0, 1], RAJSHAHI: [1, 0], MYMENSINGH: [1, 2], SYLHET: [1, 3],
  DHAKA_DIV: [2, 1], DNCC: [2, 2], DSCC: [3, 2], DHAKA_DIV_TOTAL: [3, 1], KHULNA: [3, 0], BARISHAL: [4, 1], CHATTOGRAM: [4, 3],
}

const SHORT = { DHAKA_DIV: 'DHAKA (out of CC)', DHAKA_DIV_TOTAL: 'DHAKA DIV (all)' }

export default function RegionalExplorer() {
  const { code = 'NATIONAL' } = useParams()
  const nav = useNavigate()
  const { t, lang } = useLang()
  const overview = useApi('/overview')
  const hist = useApi(`/regions/${code}/history?weeks=156`, [code])
  const regions = overview.data?.regions || []
  const current = regions.find((r) => r.code === code)

  const byWeek = {}
  for (const w of hist.data?.weekly || []) {
    byWeek[w.week_start] = { week: w.week_start, actual: w.complete ? w.admissions : null }
  }
  for (const f of hist.data?.forecasts || []) {
    const row = (byWeek[f.target_week] ||= { week: f.target_week, actual: null })
    row[`h${f.horizon}`] = f.value
  }
  const series = Object.values(byWeek).sort((a, b) => a.week.localeCompare(b.week))

  return (
    <section className="explorer">
      <div className="gridmap">
        {regions.filter((r) => GRID[r.code]).map((r) => (
          <button key={r.code}
            className={`cell level-${(r.risk?.level || 'none').toLowerCase()} ${r.code === code ? 'selected' : ''}`}
            style={{ gridRow: GRID[r.code][0] + 1, gridColumn: GRID[r.code][1] + 1 }}
            onClick={() => nav(`/regions/${r.code}`)} title={regionLabel(r, lang)}>
            <span>{SHORT[r.code] || r.code}</span>
            <small>{fmt(r.forecasts?.h1?.value)}</small>
          </button>
        ))}
        <button className={`cell national-cell ${code === 'NATIONAL' ? 'selected' : ''}`} style={{ gridRow: 1, gridColumn: 4 }}
          onClick={() => nav('/regions/NATIONAL')}><span>{t('national')}</span></button>
      </div>
      <div className="detail">
        <Status loading={hist.loading} error={hist.error} empty={!hist.loading && !hist.error && series.length === 0} />
        {current && (
          <div className="card">
            <h2>{regionLabel(current, lang)} <RiskBadge level={current.risk?.level} /></h2>
            {current.risk && (
              <>
                <p className="advisory">{lang === 'bn' ? current.risk.advisory_bn : current.risk.advisory_en}</p>
                <p className="muted">{t('thresholds')}: {fmt(current.risk.moderate_threshold)} / {fmt(current.risk.high_threshold)} {t('admissions')}</p>
              </>
            )}
          </div>
        )}
        {series.length > 0 && (
          <div className="chart">
            <ResponsiveContainer width="100%" height={340}>
              <LineChart data={series} margin={{ top: 10, right: 20, bottom: 10, left: 0 }}>
                <CartesianGrid strokeDasharray="3 3" stroke="#e5e7eb" />
                <XAxis dataKey="week" minTickGap={40} />
                <YAxis />
                <Tooltip />
                <Legend />
                <Line type="monotone" dataKey="actual" name={t('actual')} stroke="#1f2937" dot={false} connectNulls={false} strokeWidth={2} />
                <Line type="monotone" dataKey="h1" name={t('forecast_1')} stroke="#2563eb" strokeDasharray="5 3" dot={{ r: 4 }} />
                <Line type="monotone" dataKey="h2" name={t('forecast_2')} stroke="#d97706" strokeDasharray="2 3" dot={{ r: 4 }} />
              </LineChart>
            </ResponsiveContainer>
            <p className="note">{t('incomplete_week')}</p>
            {['DNCC', 'DSCC', 'DHAKA_DIV', 'DHAKA_DIV_TOTAL'].includes(code) && <p className="note">{t('dhaka_note')}</p>}
            {['DNCC', 'DSCC', 'DHAKA_DIV'].includes(code) && <p className="note">{t('cc_split_note')}</p>}
          </div>
        )}
      </div>
    </section>
  )
}
