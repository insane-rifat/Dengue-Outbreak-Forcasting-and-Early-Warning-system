import { useApi } from '../api.js'
import { useLang } from '../i18n/index.jsx'
import { Status, fmt } from '../components/common.jsx'

// Results of: train on community data (2019-2024), choose on 2024, test once on official 2026 weeks.
export default function Study() {
  const { t } = useLang()
  const { data, loading, error } = useApi('/study')
  return (
    <section>
      <h2>{t('study_title')}</h2>
      <p>{t('study_intro')}</p>
      <p className="note">{t('data_sources_note')}</p>
      <Status loading={loading} error={error} empty={!loading && !error && !data} />
      {data && Object.entries(data.levels).map(([level, lvl]) => (
        <div className="card" key={level}>
          <h3>{t(`level_${level}`)}</h3>
          {lvl.error ? <p className="muted">{lvl.error}</p> : Object.entries(lvl.horizons).map(([h, r]) => {
            const v = Object.fromEntries(r.validation.map((x) => [x.model, x.mae]))
            const te = Object.fromEntries(r.test.map((x) => [x.model, x.mae]))
            const models = [...new Set([...Object.keys(v), ...Object.keys(te)])].sort((a, b) => (v[a] ?? 1e18) - (v[b] ?? 1e18))
            const best = Math.min(...Object.values(te))
            return (
              <div key={h}>
                <h4>{t('horizon')}: {h} {t('weeks_ahead')}</h4>
                <table>
                  <thead><tr><th>{t('model')}</th><th>{t('study_val')}</th><th>{t('study_test')}</th></tr></thead>
                  <tbody>
                    {models.map((m) => (
                      <tr key={m}>
                        <td>{m}{m === r.chosen_on_validation ? <strong> ({t('chosen')})</strong> : ''}{r.live?.model === m ? <strong className="live-tag"> ({t('shown_live')})</strong> : ''}</td>
                        <td>{fmt(v[m])}</td>
                        <td>{te[m] === best ? <strong>{fmt(te[m])}</strong> : fmt(te[m])}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
                <p className="muted">{t('test_rows')}: {r.test_rows}. {r.live ? `${r.live.model}: ${t('approved_live')} (${r.live.change_vs_persistence_pct < 0 ? '' : '+'}${Math.round(r.live.change_vs_persistence_pct)}% vs persistence).` : `${t('kept_persistence')}.`}</p>
              </div>
            )
          })}
        </div>
      ))}
      {data && <ul className="note">{data.notes.map((n) => <li key={n}>{n}</li>)}</ul>}
    </section>
  )
}
