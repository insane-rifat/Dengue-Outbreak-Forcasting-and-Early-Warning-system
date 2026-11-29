import { Link } from 'react-router-dom'
import { useApi } from '../api.js'
import { useLang } from '../i18n/index.jsx'
import { RiskBadge, Status, fmt, regionLabel } from '../components/common.jsx'

export default function Overview() {
  const { t, lang } = useLang()
  const { data, loading, error } = useApi('/overview')
  const regions = data?.regions || []
  const hasData = regions.some((r) => r.last_week)
  const national = regions.find((r) => r.code === 'NATIONAL')
  const rest = regions.filter((r) => r.code !== 'NATIONAL')
    .sort((a, b) => (b.forecasts?.h1?.value ?? -1) - (a.forecasts?.h1?.value ?? -1))
  return (
    <section>
      <Status loading={loading} error={error} empty={!loading && !error && !hasData} />
      {hasData && (
        <>
          {national && (
            <div className="card national">
              <h2>{t('national')} <RiskBadge level={national.risk?.level} /></h2>
              <div className="kpis">
                <div><span>{t('last_week')}</span><strong>{fmt(national.last_week?.admissions)}</strong><small>{national.last_week?.week_start}</small></div>
                <div><span>{t('next_week')}</span><strong>{fmt(national.forecasts?.h1?.value)}</strong><small>{national.forecasts?.h1?.target_week}</small></div>
                <div><span>{t('in_two_weeks')}</span><strong>{fmt(national.forecasts?.h2?.value)}</strong><small>{national.forecasts?.h2?.target_week}</small></div>
              </div>
              {national.risk && <p className="advisory">{lang === 'bn' ? national.risk.advisory_bn : national.risk.advisory_en}</p>}
            </div>
          )}
          <h3>{t('active_alerts')}</h3>
          {data.active_alerts.length === 0 ? <p className="muted">{t('no_alerts')}</p> : (
            <ul className="alerts">{data.active_alerts.map((a) => <li key={a.region}><RiskBadge level={a.level} /> {a.region}: {a.reason}</li>)}</ul>
          )}
          <table>
            <thead><tr><th>{t('region')}</th><th>{t('last_week')}</th><th>{t('next_week')}</th><th>{t('in_two_weeks')}</th><th>{t('risk')}</th><th>{t('model')}</th></tr></thead>
            <tbody>
              {rest.map((r) => (
                <tr key={r.code}>
                  <td><Link to={`/regions/${r.code}`}>{regionLabel(r, lang)}</Link></td>
                  <td>{fmt(r.last_week?.admissions)}</td>
                  <td>{fmt(r.forecasts?.h1?.value)}</td>
                  <td>{fmt(r.forecasts?.h2?.value)}</td>
                  <td><RiskBadge level={r.risk?.level} /></td>
                  <td className="muted">{r.forecasts?.h1?.model}{r.forecasts?.h1?.used_fallback ? ` (${t('fallback')})` : ''}</td>
                </tr>
              ))}
            </tbody>
          </table>
          <p className="note">{t('dhaka_note')}</p>
          <p className="note">{t('cc_split_note')}</p>
          <p className="note">{t('no_risk_note')}</p>
        </>
      )}
    </section>
  )
}
