import { useState } from 'react';

export type Theme = 'light' | 'dark';
const KEY = 'nx-theme'; // the same choice as on the sign-in page and the campus website

const saved = (): Theme => (localStorage.getItem(KEY) === 'dark' ? 'dark' : 'light');
const apply = (theme: Theme) => {
  document.documentElement.dataset.theme = theme;
};
apply(saved());

export function useTheme(): [Theme, () => void] {
  const [theme, setTheme] = useState<Theme>(saved);
  const toggle = () => {
    const next = theme === 'dark' ? 'light' : 'dark';
    localStorage.setItem(KEY, next);
    apply(next);
    setTheme(next);
  };
  return [theme, toggle];
}
