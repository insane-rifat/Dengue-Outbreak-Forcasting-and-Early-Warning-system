import { NavLink, Route, Routes } from 'react-router-dom'
import { LangProvider, useLang } from './i18n/index.jsx'
import { STATIC, useApi } from './api.js'
import { FreshnessBadge, dataFreshness } from './components/common.jsx'
import Overview from './pages/Overview.jsx'
import RegionalExplorer from './pages/RegionalExplorer.jsx'
import ForecastCenter from './pages/ForecastCenter.jsx'
import Admin from './pages/Admin.jsx'
import Conditions from './pages/Conditions.jsx'
import Study from './pages/Study.jsx'

function Shell() {
  const { t, lang, setLang } = useLang()
  const status = useApi('/status')
  const st = status.data
  const fr = st ? dataFreshness(st) : null
  return (
    <div className="app">
      <header>
        <div>
          <h1>{t('app_name')}</h1>
          <p className="tagline">{t('tagline')}</p>
        </div>
        <nav>
          <NavLink to="/" end>{t('nav_overview')}</NavLink>
          <NavLink to="/regions">{t('nav_regions')}</NavLink>
          <NavLink to="/forecasts">{t('nav_forecasts')}</NavLink>
          <NavLink to="/conditions">{t('nav_conditions')}</NavLink>
          <NavLink to="/study">{t('nav_study')}</NavLink>
          {!STATIC && <NavLink to="/admin">{t('nav_admin')}</NavLink>}
          <button className="lang" onClick={() => setLang(lang === 'en' ? 'bn' : 'en')}>
            {lang === 'en' ? 'বাংলা' : 'English'}
          </button>
        </nav>
      </header>
      {st && (
        <div className="statusbar">
          <span>{t('last_update')}: {st.last_successful_run ? new Date(st.last_successful_run + 'Z').toLocaleString() : '–'}</span>
          <span>{t('latest_week')}: {st.latest_complete_week || '–'}</span>
          <span>{t('newest_report')}: {st.latest_report_date || '–'} · {t('data_age')}: {fr?.age_days ?? '–'} {t('days')} <FreshnessBadge fr={fr} /></span>
        </div>
      )}
      {fr && !fr.reliable && <div className="warning">{t('not_reliable_note')}</div>}
      {st?.stale && !STATIC && <div className="warning">{t('stale')}</div>}
      {st && <div className="disclaimer">{lang === 'bn' ? st.disclaimer_bn : st.disclaimer_en}</div>}
      <main>
        <Routes>
          <Route path="/" element={<Overview />} />
          <Route path="/regions" element={<RegionalExplorer />} />
          <Route path="/regions/:code" element={<RegionalExplorer />} />
          <Route path="/forecasts" element={<ForecastCenter />} />
          <Route path="/conditions" element={<Conditions />} />
          <Route path="/study" element={<Study />} />
          <Route path="/admin" element={STATIC ? <p className="muted">{t('readonly_demo')}</p> : <Admin />} />
        </Routes>
      </main>
      <footer>{t('footer')}</footer>
    </div>
  )
}

export default function App() {
  return (
    <LangProvider>
      <Shell />
    </LangProvider>
  )
}
