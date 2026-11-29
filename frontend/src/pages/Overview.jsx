import { Link } from 'react-router-dom'
import { useApi } from '../api.js'
import { useLang } from '../i18n/index.jsx'
import { ConditionBadge, FreshnessBadge, RiskBadge, Status, dataFreshness, fmt, modelLabel, regionLabel, widenRange } from '../components/common.jsx'

export default function Overview() {
  const { t, lang } = useLang()
  const { data, loading, error } = useApi('/overview')
  const status = useApi('/status')
  const cond = useApi('/conditions')
  const condBy = Object.fromEntries((cond.data?.regions || []).map((c) => [c.region, c]))
  const fr = status.data ? dataFreshness(status.data) : null
  const widened = fr && fr.widen_factor > 1
  const range = (f) => {
    if (!f || f.lower_80 == null) return null
    const [lo, hi] = widenRange(f.value, f.lower_80, f.upper_80, fr?.widen_factor)
    return `${fmt(lo)} – ${fmt(hi)}`
  }
  const val = (f) => (f ? <>{fmt(f.value)}{fr && !fr.reliable ? <sup title={t('fresh_not_reliable')}> *</sup> : null}</> : '–')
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
              <h2>{t('national')} <RiskBadge level={national.risk?.level} /> <FreshnessBadge fr={fr} /></h2>
              <div className="kpis">
                <div><span>{t('last_week')}</span><strong>{fmt(national.last_week?.admissions)}</strong><small>{national.last_week?.week_start}</small></div>
                <div><span>{t('next_week')}</span><strong>{val(national.forecasts?.h1)}</strong><small>{national.forecasts?.h1?.target_week} {range(national.forecasts?.h1) && `(${t('interval')} ${range(national.forecasts?.h1)})`}</small></div>
                <div><span>{t('in_two_weeks')}</span><strong>{val(national.forecasts?.h2)}</strong><small>{national.forecasts?.h2?.target_week} {range(national.forecasts?.h2) && `(${t('interval')} ${range(national.forecasts?.h2)})`}</small></div>
              </div>
              {condBy.NATIONAL && <p>{t('cond_title')}: <ConditionBadge level={condBy.NATIONAL.level} /> <small className="muted">({t('cond_week')} {condBy.NATIONAL.week_start}; {t('cond_label')})</small></p>}
              {national.risk && <p className="advisory">{lang === 'bn' ? national.risk.advisory_bn : national.risk.advisory_en}</p>}
            </div>
          )}
          <h3>{t('active_alerts')}</h3>
          {data.active_alerts.length === 0 ? <p className="muted">{t('no_alerts')}</p> : (
            <ul className="alerts">{data.active_alerts.map((a) => <li key={a.region}><RiskBadge level={a.level} /> {a.region}: {a.reason}</li>)}</ul>
          )}
          <table>
            <thead><tr><th>{t('region')}</th><th>{t('last_week')}</th><th>{t('next_week')}</th><th>{t('in_two_weeks')}</th><th>{t('interval')}</th><th>{t('risk')}</th><th>{t('conditions')}</th><th>{t('model')}</th></tr></thead>
            <tbody>
              {rest.map((r) => (
                <tr key={r.code}>
                  <td><Link to={`/regions/${r.code}`}>{regionLabel(r, lang)}</Link></td>
                  <td>{fmt(r.last_week?.admissions)}</td>
                  <td>{val(r.forecasts?.h1)}</td>
                  <td>{val(r.forecasts?.h2)}</td>
                  <td className="small">{range(r.forecasts?.h1) || '–'}</td>
                  <td><RiskBadge level={r.risk?.level} />{r.risk?.threshold_source?.startsWith('community') ? <sup title={r.risk.threshold_source}> c</sup> : null}</td>
                  <td><ConditionBadge level={condBy[r.code]?.level} /></td>
                  <td className="muted">{modelLabel(t, r.forecasts?.h1?.model)}{r.forecasts?.h1?.used_fallback ? ` (${t('fallback')})` : ''}</td>
                </tr>
              ))}
            </tbody>
          </table>
          <p className="note"><strong>{t('risk_own_history')}</strong></p>
          {widened && <p className="note">{t('widened_note')}</p>}
          {fr && !fr.reliable && <p className="note">* {t('fresh_not_reliable')}</p>}
          <p className="note">c = {t('threshold_source')}: community data 2019–2024 (unverified secondary)</p>
          <p className="note">{t('cond_title')}: {t('cond_label')}</p>
          <p className="note">{t('dhaka_note')}</p>
          <p className="note">{t('cc_split_note')}</p>
          <p className="note">{t('no_risk_note')}</p>
        </>
      )}
    </section>
  )
}
