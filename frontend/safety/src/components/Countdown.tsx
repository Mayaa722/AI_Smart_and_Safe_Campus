import { REVIEW_SECONDS } from '../lib/rules';
import { since, useNow } from '../lib/time';

/** Time left until an incident that nobody reviewed becomes urgent. */
export function Countdown({ detectedAt }: { detectedAt: string }) {
  const passed = Math.floor(since(detectedAt, useNow()) / 1000);
  const left = REVIEW_SECONDS - passed;
  return (
    <div className="countdown">
      <i style={{ width: `${Math.min(100, Math.max(0, (100 * left) / REVIEW_SECONDS))}%` }} />
      <span>{left > 0 ? `Becomes urgent in ${left} s` : 'Becoming urgent'}</span>
    </div>
  );
}
