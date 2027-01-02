import { useCallback, useState } from 'react';

// Only in memory: a new danger can open its page while a text is being written, and the text must not be lost.
const drafts = new Map<string, string>();

export const forgetDrafts = () => drafts.clear();

/** Like useState for a text, but the text is still there when its page is opened again. */
export function useDraft(key: string) {
  const [text, setText] = useState(() => drafts.get(key) ?? '');
  const change = useCallback(
    (next: string) => {
      if (next) drafts.set(key, next);
      else drafts.delete(key);
      setText(next);
    },
    [key],
  );
  return [text, change] as const;
}
