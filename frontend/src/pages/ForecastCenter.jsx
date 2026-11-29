import { exportUrl, useApi } from '../api.js'
import { useLang } from '../i18n/index.jsx'
import { MethodSummary, Status, fmt, modelLabel, regionLabel } from '../components/common.jsx'

export default function ForecastCenter() {
  const { t, lang } = useLang()
  const { data, loading, error } = useApi('/forecasts/latest')
  const fcs = data?.forecasts || []
  return (
    <section>
      <MethodSummary />
      <Status loading={loading} error={error} empty={!loading && !error && fcs.length === 0} />
      {fcs.length > 0 && (
        <>
          <p>{t('issued_for')}: <strong>{data.issued_for_week}</strong> · <a href={exportUrl('forecasts.csv')}>{t('download_csv')}</a></p>
          <table>
            <thead><tr><th>{t('region')}</th><th>h</th><th>{t('target_week')}</th><th>{t('value')}</th><th>{t('interval')}</th><th>{t('model')}</th><th>{t('why')}</th></tr></thead>
            <tbody>
              {fcs.map((f) => (
                <tr key={`${f.code}-${f.horizon}`}>
                  <td>{regionLabel(f, lang)}</td>
                  <td>{f.horizon}</td>
                  <td>{f.target_week}</td>
                  <td><strong>{fmt(f.value)}</strong></td>
                  <td>{f.lower_80 != null ? `${fmt(f.lower_80)} – ${fmt(f.upper_80)}` : '–'}</td>
                  <td>{modelLabel(t, f.model)}{f.used_fallback ? ` (${t('fallback')})` : ''}</td>
                  <td className="small">
                    {f.explanation?.top_factors?.length
                      ? f.explanation.top_factors.slice(0, 3).map((x) => `${x.feature} (${x.contribution > 0 ? '+' : ''}${x.contribution.toFixed(2)})`).join(', ')
                      : f.explanation?.note || `last week: ${fmt(f.explanation?.last_week_admissions)}`}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </>
      )}
    </section>
  )
}
