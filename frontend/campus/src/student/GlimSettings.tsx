import { useEffect, useRef } from 'react';
import { COLOURS, setColour, setPeriod, useColour, usePeriod } from './colour';

export function GlimSettings({ onClose }: { onClose: () => void }) {
  const dialog = useRef<HTMLDialogElement>(null);
  const colour = useColour();
  const period = usePeriod();
  useEffect(() => {
    const box = dialog.current;
    box?.showModal();
    return () => box?.close();
  }, []);

  return (
    <dialog
      ref={dialog}
      className="glim-dialog"
      aria-labelledby="glim-settings-title"
      onCancel={(e) => {
        e.preventDefault();
        onClose();
      }}
    >
      <h2 id="glim-settings-title">Settings</h2>
      <p>My colour. The page and Dafi&apos;s scarf change together.</p>
      <div className="glim-swatches">
        {COLOURS.map((c) => (
          <button type="button" key={c.id} className="glim-button" aria-pressed={c.id === colour.id} onClick={() => setColour(c.id)}>
            <i data-colour={c.id} />
            {c.name}
          </button>
        ))}
      </div>
      <p>My mood over time shows</p>
      <div className="glim-swatches">
        {(['week', 'month'] as const).map((p) => (
          <button type="button" key={p} className="glim-button" aria-pressed={p === period} onClick={() => setPeriod(p)}>
            {p === 'week' ? 'One week' : 'One month'}
          </button>
        ))}
      </div>
      <div className="glim-dialog-actions">
        <button type="button" className="glim-button primary" onClick={onClose}>
          Done
        </button>
      </div>
    </dialog>
  );
}
