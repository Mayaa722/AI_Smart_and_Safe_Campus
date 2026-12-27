import { useCallback, useEffect, useState } from 'react';

/** Short messages at the bottom of the page. Returns the message area and a function that shows a text. */
export function useToast() {
  const [message, setMessage] = useState<{ text: string } | null>(null);
  useEffect(() => {
    if (!message) return;
    const id = window.setTimeout(() => setMessage(null), 5000);
    return () => window.clearTimeout(id);
  }, [message]);
  const show = useCallback((text: string) => setMessage({ text }), []);
  const area = (
    <div className="toast-area" role="status">
      {message && <p className="toast">{message.text}</p>}
    </div>
  );
  return [area, show] as const;
}
