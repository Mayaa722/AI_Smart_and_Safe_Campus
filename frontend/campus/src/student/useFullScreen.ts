import { useCallback, useEffect, useState } from 'react';

const leave = () => {
  if (document.fullscreenElement) document.exitFullscreen().catch(() => {});
};

/** Full screen on or off. If the browser refuses its own full screen, the page still fills the window. */
export function useFullScreen(): [boolean, (on: boolean) => void] {
  const [full, setFull] = useState(false);

  useEffect(() => {
    // The Esc key leaves the browser's full screen without telling the page
    const changed = () => {
      if (!document.fullscreenElement) setFull(false);
    };
    document.addEventListener('fullscreenchange', changed);
    return () => {
      document.removeEventListener('fullscreenchange', changed);
      leave(); // signed out while it was on
    };
  }, []);

  const change = useCallback((on: boolean) => {
    setFull(on);
    if (on) document.documentElement.requestFullscreen?.().catch(() => {});
    else leave();
  }, []);

  return [full, change];
}
