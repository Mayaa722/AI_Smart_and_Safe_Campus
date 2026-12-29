/** Read mode (spec section 7): select any part of a summary, an explanation, a draft or a tutor answer, and
 * "Ask the tutor" appears beside it. The selection grows to whole words and can cover several paragraphs. The button
 * never covers the selected text and goes away with the selection. It works with the mouse, touch and the keyboard
 * (Shift and the arrow keys, then Tab to the button).
 *
 * The page only points at the text: the server checks the selected part against the text this person may read and
 * finds the slides itself. */
import { ReactNode, useCallback, useEffect, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { usePrefs } from './prefs';

/** What the question is about. One of content_id (a summary or explanation) or message_id (a tutor answer). */
export interface Quote {
  text: string;
  content_id?: string;
  message_id?: string;
  /** Where it came from, as shown above the question box: "Explanation: Precision and recall" */
  from: string;
}

/** The selected part as the server saved it with the question. */
export interface SavedQuote {
  kind: 'SUMMARY' | 'EXPLANATION' | 'OWN_SUMMARY' | 'ANSWER';
  content_id?: string;
  message_id?: string;
  title: string | null;
  text: string;
  slides: number[];
}

const PENDING = 'nx-quote';
const LIMIT = 3000;

/** A quote waiting for the Tutor page, which opens with the same course and lecture chosen. */
export function sendToTutor(lectureId: string, quote: Quote, tutorHref: string) {
  sessionStorage.setItem(PENDING, JSON.stringify({ lectureId, quote }));
  window.location.hash = tutorHref;
}

/** The waiting quote for this lecture, taken once. */
export function takePending(lectureId: string): Quote | null {
  try {
    const raw = sessionStorage.getItem(PENDING);
    if (!raw) return null;
    const pending = JSON.parse(raw) as { lectureId: string; quote: Quote };
    if (pending.lectureId !== lectureId) return null;
    sessionStorage.removeItem(PENDING);
    return pending.quote;
  } catch {
    return null;
  }
}

const WORD = /[\p{L}\p{N}_'’-]/u;

/** Grows the selection to whole words at both ends. */
function wholeWords(sel: Selection) {
  if (sel.rangeCount === 0) return;
  const range = sel.getRangeAt(0);
  const { startContainer: s, endContainer: e } = range;
  let { startOffset: so, endOffset: eo } = range;
  if (s.nodeType === Node.TEXT_NODE) {
    const text = (s as Text).data;
    while (so > 0 && WORD.test(text[so - 1])) so -= 1;
  }
  if (e.nodeType === Node.TEXT_NODE) {
    const text = (e as Text).data;
    while (eo < text.length && WORD.test(text[eo])) eo += 1;
  }
  if (so !== range.startOffset || eo !== range.endOffset) {
    const grown = document.createRange();
    grown.setStart(s, so);
    grown.setEnd(e, eo);
    sel.removeAllRanges();
    sel.addRange(grown);
  }
}

interface Picked {
  text: string;
  /** which part of the page: the element with data-quote-* attributes the selection is in */
  source: HTMLElement;
  top: number;
  left: number;
}

/**
 * The area where selecting works. Each selectable text inside it is an element with data-quote-from (and
 * data-content-id or data-message-id): see <Quotable>. A selection over two texts counts for the first.
 */
export function ReadMode({ onAsk, children, line = true }: { onAsk: (q: Quote) => void; children: ReactNode; line?: boolean }) {
  const { t, lang } = usePrefs();
  const box = useRef<HTMLDivElement>(null);
  const [picked, setPicked] = useState<Picked | null>(null);
  const button = useRef<HTMLButtonElement>(null);

  const look = useCallback((grow: boolean) => {
    const sel = window.getSelection();
    if (!sel || sel.isCollapsed || sel.rangeCount === 0 || !box.current) return setPicked(null);
    const range = sel.getRangeAt(0);
    const start = range.startContainer instanceof Element ? range.startContainer : range.startContainer.parentElement;
    const source = start?.closest<HTMLElement>('[data-quote-from]');
    if (!source || !box.current.contains(source)) return setPicked(null);
    if (grow) wholeWords(sel);
    const text = sel.toString().replace(/\s+/g, ' ').trim().slice(0, LIMIT);
    if (text.length < 2) return setPicked(null);
    const rects = Array.from(sel.getRangeAt(0).getClientRects());
    const last = rects[rects.length - 1] ?? sel.getRangeAt(0).getBoundingClientRect();
    // below the end of the selection, so it never covers the text; above it near the bottom of the screen
    const below = last.bottom + 10;
    const top = below + 48 > window.innerHeight ? Math.max(8, rects[0].top - 54) : below;
    const width = 170;
    const x = lang === 'ar' ? last.left - width : last.right - width / 2;
    setPicked({ text, source, top, left: Math.min(Math.max(8, x), window.innerWidth - width - 8) });
  }, [lang]);

  useEffect(() => {
    const done = () => window.setTimeout(() => look(true), 0);
    const onKey = (e: KeyboardEvent) => e.shiftKey && done();
    const onChange = () => {
      const sel = window.getSelection();
      if (!sel || sel.isCollapsed) setPicked(null);
    };
    const onScroll = () => picked && look(false);
    document.addEventListener('mouseup', done);
    document.addEventListener('touchend', done);
    document.addEventListener('keyup', onKey);
    document.addEventListener('selectionchange', onChange);
    window.addEventListener('scroll', onScroll, true);
    return () => {
      document.removeEventListener('mouseup', done);
      document.removeEventListener('touchend', done);
      document.removeEventListener('keyup', onKey);
      document.removeEventListener('selectionchange', onChange);
      window.removeEventListener('scroll', onScroll, true);
    };
  }, [look, picked]);

  const ask = () => {
    if (!picked) return;
    const d = picked.source.dataset;
    onAsk({ text: picked.text, from: d.quoteFrom ?? '', content_id: d.contentId || undefined, message_id: d.messageId || undefined });
    window.getSelection()?.removeAllRanges();
    setPicked(null);
  };

  return (
    <div ref={box} className="nx-stack" style={{ gap: 12, minWidth: 0 }}>
      {line && <p className="nx-readline">{t('Read mode.')} {t('Select any part of the text to ask the tutor about it.')}</p>}
      {children}
      {picked &&
        createPortal(
          <div className="nx" data-theme="light" style={{ minHeight: 0, display: 'contents' }}>
            <button
              ref={button}
              type="button"
              className="nx-ask"
              style={{ top: picked.top, left: picked.left }}
              onMouseDown={(e) => e.preventDefault() /* keeps the selection */}
              onTouchStart={(e) => e.preventDefault()}
              onTouchEnd={(e) => { e.preventDefault(); ask(); }}
              onClick={ask}
            >
              {t('Ask the tutor')}
            </button>
          </div>,
          document.body,
        )}
    </div>
  );
}

/** One text that can be quoted. */
export function Quotable({ from, contentId, messageId, children }: { from: string; contentId?: string; messageId?: string; children: ReactNode }) {
  return (
    <div data-quote-from={from} data-content-id={contentId} data-message-id={messageId} style={{ minWidth: 0 }}>
      {children}
    </div>
  );
}

/** The quote above the question box, with where it came from and an X that removes it. */
export function QuoteBox({ quote, onRemove }: { quote: Quote; onRemove: () => void }) {
  const { t } = usePrefs();
  return (
    <div className="nx-quote">
      <p>
        <small dir="auto">{quote.from}</small>
        <bdi>“{quote.text}”</bdi>
      </p>
      <button type="button" aria-label={t('Remove the selected part')} title={t('Remove the selected part')} onClick={onRemove}>
        <svg width="16" height="16" viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round">
          <path d="M6 6l12 12M18 6L6 18" />
        </svg>
      </button>
    </div>
  );
}

/** Marks the selected part inside an already shown text. Spaces and line breaks are ignored when matching. */
export function markQuote(root: HTMLElement | null, quote: string) {
  if (!root) return;
  root.querySelectorAll('mark.nx-cite').forEach((m) => m.replaceWith(...Array.from(m.childNodes)));
  root.normalize();
  const want = quote.replace(/\s+/g, '');
  if (!want) return;
  const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
  let flat = '';
  const at: [Text, number][] = [];
  for (let n = walker.nextNode() as Text | null; n; n = walker.nextNode() as Text | null) {
    for (let i = 0; i < n.data.length; i++) {
      if (/\s/.test(n.data[i])) continue;
      flat += n.data[i];
      at.push([n, i]);
    }
  }
  const found = flat.indexOf(want);
  if (found < 0) return;
  const [first, from] = at[found];
  const [last, to] = at[found + want.length - 1];
  const nodes: Text[] = [];
  const walk = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
  let inside = false;
  for (let n = walk.nextNode() as Text | null; n; n = walk.nextNode() as Text | null) {
    if (n === first) inside = true;
    if (inside) nodes.push(n);
    if (n === last) break;
  }
  nodes.forEach((n) => {
    const start = n === first ? from : 0;
    const end = n === last ? to + 1 : n.data.length;
    if (end <= start || !n.data.slice(start, end).trim()) return;
    const piece = n.splitText(start);
    piece.splitText(end - start);
    const mark = document.createElement('mark');
    mark.className = 'nx-cite';
    piece.replaceWith(mark);
    mark.appendChild(piece);
  });
  root.querySelector('mark.nx-cite')?.scrollIntoView({ block: 'nearest' });
}
