import { createContext, useContext, useState } from 'react'
import en from './en.json'
import bn from './bn.json'

const dictionaries = { en, bn }
const LangContext = createContext({ lang: 'en', t: (k) => k, setLang: () => {} })

export function LangProvider({ children }) {
  const [lang, setLang] = useState(() => {
    try { return localStorage.getItem('dw_lang') || 'en' } catch { return 'en' }
  })
  const change = (l) => { setLang(l); try { localStorage.setItem('dw_lang', l) } catch { /* private mode */ } }
  const t = (key) => dictionaries[lang][key] ?? dictionaries.en[key] ?? key
  return <LangContext.Provider value={{ lang, t, setLang: change }}>{children}</LangContext.Provider>
}

export const useLang = () => useContext(LangContext)
