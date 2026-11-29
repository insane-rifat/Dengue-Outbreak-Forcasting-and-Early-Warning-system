import { useState } from 'react'
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { useApi } from '../api.js'
import { useLang } from '../i18n/index.jsx'
import { ConditionBadge, Status, regionLabel } from '../components/common.jsx'

// Weather-based mosquito breeding conditions per division. Weather only: not cases, not a forecast.
export default function Conditions() {
  const { t, lang } = useLang()
  const { data, loading, error } = useApi('/conditions')
  const regions = useApi('/regions')
  const [code, setCode] = useState('NATIONAL')
  const hist = useApi(`/conditions/${code}`, [code])
  const names = Object.fromEntries((regions.data || []).map((r) => [r.code, r]))
  const rows = data?.regions || []
  const series = (hist.data?.weeks || []).slice(-52).map((w) => ({ week: w.week_start, score: w.score, level: w.level }))
  return (
    <section>
      <h2>{t('cond_title')}</h2>
      <p className="warning-soft">{t('cond_label')}</p>
      <p className="note">{t('cond_explain')}</p>
      <Status loading={loading} error={error} empty={!loading && !error && rows.length === 0} />
      {rows.length > 0 && (
        <table>
          <thead><tr><th>{t('region')}</th><th>{t('cond_week')}</th><th>{t('conditions')}</th><th>{t('temp')}</th><th>{t('humidity')}</th><th>{t('rain2')}</th><th>{t('score')}</th></tr></thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.region} className={r.region === code ? 'selected-row' : ''} onClick={() => setCode(r.region)} style={{ cursor: 'pointer' }}>
                <td>{names[r.region] ? regionLabel(names[r.region], lang) : r.region}</td>
                <td>{r.week_start}</td>
                <td><ConditionBadge level={r.level} /></td>
                <td>{r.temp_mean ?? '–'}</td>
                <td>{r.humidity_mean ?? '–'}</td>
                <td>{r.rain_last_2_weeks_mm ?? '–'}</td>
                <td>{r.score}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {series.length > 0 && (
        <div className="chart">
          <h3>{names[code] ? regionLabel(names[code], lang) : code}: {t('score')}, 52 weeks</h3>
          <ResponsiveContainer width="100%" height={260}>
            <BarChart data={series} margin={{ top: 10, right: 20, bottom: 10, left: 0 }}>
              <CartesianGrid strokeDasharray="3 3" stroke="#e5e7eb" />
              <XAxis dataKey="week" minTickGap={40} />
              <YAxis domain={[0, 3]} ticks={[0, 1, 1.5, 2, 2.5, 3]} />
              <Tooltip />
              <Bar dataKey="score" name={t("score")} fill="#0f766e" isAnimationActive={false} />
            </BarChart>
          </ResponsiveContainer>
        </div>
      )}
    </section>
  )
}
