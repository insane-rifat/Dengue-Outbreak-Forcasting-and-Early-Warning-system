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
