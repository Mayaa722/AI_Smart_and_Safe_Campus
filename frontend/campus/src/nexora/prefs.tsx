/** Light or dark, and English or Arabic: one choice for the whole of Nexora.
 *
 * - Kept in the browser (applied before the page appears, see index.html) and with the account, so it follows the
 *   person to the Safety website, which runs at another address.
 * - Other open tabs change too: the browser tells them when the saved choice changes.
 * - Light and English are the defaults.
 */
import { createContext, ReactNode, useCallback, useContext, useEffect, useMemo, useState } from 'react';
import { apiFetch, getToken } from '../api';
import ar from './ar.json';
import { AR_UPDATE } from './ar-update';
import { AR_SAFETY } from './safety/texts';
import { AR_EXTRA, TEMPLATES } from './texts';

export type Theme = 'light' | 'dark';
export type Lang = 'en' | 'ar';

const THEME_KEY = 'nx-theme';
const LANG_KEY = 'nx-lang';
/** Set when the choice was made before signing in: then it is sent to the account instead of replaced by it. */
const CHOSEN_KEY = 'nx-chosen-signed-out';

const AR: Record<string, string> = { ...(ar as Record<string, string>), ...AR_EXTRA, ...AR_UPDATE, ...AR_SAFETY };

const readTheme = (): Theme => (localStorage.getItem(THEME_KEY) === 'dark' ? 'dark' : 'light');
const readLang = (): Lang => (localStorage.getItem(LANG_KEY) === 'ar' ? 'ar' : 'en');

function apply(theme: Theme, lang: Lang) {
  const html = document.documentElement;
  html.setAttribute('data-nx-theme', theme);
  html.style.colorScheme = theme;
  html.lang = lang;
  html.dir = lang === 'ar' ? 'rtl' : 'ltr';
}

interface Prefs {
  theme: Theme;
  lang: Lang;
  dir: 'ltr' | 'rtl';
  setTheme: (theme: Theme) => void;
  setLang: (lang: Lang) => void;
  /** After signing in: the account's saved choice, unless the person chose before signing in. */
  adopt: (account: { theme?: string; language?: string }) => void;
  /** An interface text in the chosen language. What people wrote is never passed through this. */
  t: (text: string) => string;
  /** A text with values, such as "{n} students handed in {title}". */
  tf: (key: keyof typeof TEMPLATES, values: Record<string, string | number>) => string;
  /** A count with the right plural form: Arabic has one, two, few and many. */
  count: (n: number, key: keyof typeof PLURALS) => string;
  date: (iso: string | Date, options?: Intl.DateTimeFormatOptions) => string;
}

const PrefsContext = createContext<Prefs | null>(null);

/** Arabic forms: one, two, few (3 to 10), many (11 to 99), other (100 and more, and 0). */
export const PLURALS = {
  student: { en: ['student', 'students'], ar: ['طالب واحد', 'طالبان', '{n} طلاب', '{n} طالبًا', '{n} طالب'] },
  lecture: { en: ['lecture', 'lectures'], ar: ['محاضرة واحدة', 'محاضرتان', '{n} محاضرات', '{n} محاضرة', '{n} محاضرة'] },
  course: { en: ['course', 'courses'], ar: ['مقرر واحد', 'مقرران', '{n} مقررات', '{n} مقررًا', '{n} مقرر'] },
  warning: { en: ['warning to read', 'warnings to read'], ar: ['تنبيه واحد للقراءة', 'تنبيهان للقراءة', '{n} تنبيهات للقراءة', '{n} تنبيهًا للقراءة', '{n} تنبيه للقراءة'] },
  question: { en: ['question', 'questions'], ar: ['سؤال واحد', 'سؤالان', '{n} أسئلة', '{n} سؤالًا', '{n} سؤال'] },
  file: { en: ['file', 'files'], ar: ['ملف واحد', 'ملفان', '{n} ملفات', '{n} ملفًا', '{n} ملف'] },
  point: { en: ['point', 'points'], ar: ['نقطة واحدة', 'نقطتان', '{n} نقاط', '{n} نقطة', '{n} نقطة'] },
  day: { en: ['day', 'days'], ar: ['يوم واحد', 'يومان', '{n} أيام', '{n} يومًا', '{n} يوم'] },
  hour: { en: ['hour', 'hours'], ar: ['ساعة واحدة', 'ساعتان', '{n} ساعات', '{n} ساعة', '{n} ساعة'] },
  minute: { en: ['minute', 'minutes'], ar: ['دقيقة واحدة', 'دقيقتان', '{n} دقائق', '{n} دقيقة', '{n} دقيقة'] },
  explanation: { en: ['explanation', 'explanations'], ar: ['شرح واحد', 'شرحان', '{n} شروح', '{n} شرحًا', '{n} شرح'] },
  draft: { en: ['draft', 'drafts'], ar: ['مسودة واحدة', 'مسودتان', '{n} مسودات', '{n} مسودة', '{n} مسودة'] },
  assignment: { en: ['assignment', 'assignments'], ar: ['تكليف واحد', 'تكليفان', '{n} تكليفات', '{n} تكليفًا', '{n} تكليف'] },
} as const;

const arPlural = new Intl.PluralRules('ar');

export function PrefsProvider({ children }: { children: ReactNode }) {
  const [theme, setThemeState] = useState<Theme>(readTheme);
  const [lang, setLangState] = useState<Lang>(readLang);

  useEffect(() => {
    apply(theme, lang);
  }, [theme, lang]);

  // another tab changed the choice
  useEffect(() => {
    const onStorage = (e: StorageEvent) => {
      if (e.key === THEME_KEY) setThemeState(readTheme());
      if (e.key === LANG_KEY) setLangState(readLang());
    };
    window.addEventListener('storage', onStorage);
    return () => window.removeEventListener('storage', onStorage);
  }, []);

  const save = useCallback((body: { theme?: Theme; language?: Lang }) => {
    if (getToken()) {
      apiFetch('/auth/campus/preferences', { method: 'PUT', body: JSON.stringify(body) }).catch(() => {});
    } else {
      localStorage.setItem(CHOSEN_KEY, '1');
    }
  }, []);

  const setTheme = useCallback(
    (next: Theme) => {
      localStorage.setItem(THEME_KEY, next);
      setThemeState(next);
      save({ theme: next });
    },
    [save],
  );
  const setLang = useCallback(
    (next: Lang) => {
      localStorage.setItem(LANG_KEY, next);
      setLangState(next);
      save({ language: next });
    },
    [save],
  );

  const adopt = useCallback(
    (account: { theme?: string; language?: string }) => {
      if (localStorage.getItem(CHOSEN_KEY)) {
        localStorage.removeItem(CHOSEN_KEY);
        save({ theme: readTheme(), language: readLang() });
        return;
      }
      const nextTheme: Theme = account.theme === 'dark' ? 'dark' : 'light';
      const nextLang: Lang = account.language === 'ar' ? 'ar' : 'en';
      localStorage.setItem(THEME_KEY, nextTheme);
      localStorage.setItem(LANG_KEY, nextLang);
      setThemeState(nextTheme);
      setLangState(nextLang);
    },
    [save],
  );

  const value = useMemo<Prefs>(() => {
    const t = (text: string) => {
      if (lang === 'en') return text;
      const found = AR[text];
      if (found === undefined && import.meta.env.DEV) missing(text);
      return found ?? text;
    };
    const fill = (template: string, values: Record<string, string | number>) =>
      template.replace(/\{(\w+)\}/g, (_, k) => String(values[k] ?? ''));
    const count = (n: number, key: keyof typeof PLURALS) => {
      const forms = PLURALS[key];
      if (lang === 'en') return `${n} ${n === 1 ? forms.en[0] : forms.en[1]}`;
      const rule = arPlural.select(n);
      const form = { one: 0, two: 1, few: 2, many: 3, other: 4, zero: 4 }[rule] ?? 4;
      return fill(forms.ar[form], { n });
    };
    return {
      theme,
      lang,
      dir: lang === 'ar' ? 'rtl' : 'ltr',
      setTheme,
      setLang,
      adopt,
      t,
      tf: (key, values) => fill(TEMPLATES[key][lang], values),
      count,
      // numbers stay 1, 2, 3 in Arabic too
      date: (iso, options = { day: 'numeric', month: 'short' }) =>
        new Date(iso).toLocaleString(lang === 'ar' ? 'ar-EG-u-nu-latn' : 'en-GB', options),
    };
  }, [theme, lang, setTheme, setLang, adopt]);

  return <PrefsContext.Provider value={value}>{children}</PrefsContext.Provider>;
}

const reported = new Set<string>();
function missing(text: string) {
  if (reported.has(text)) return;
  reported.add(text);
  console.warn('[Nexora] No Arabic text for:', text);
}

export function usePrefs(): Prefs {
  const prefs = useContext(PrefsContext);
  if (!prefs) throw new Error('usePrefs outside PrefsProvider');
  return prefs;
}
