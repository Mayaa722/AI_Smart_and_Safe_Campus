import { useEffect, useState } from 'react';
import { apiFetch } from '../api';
import { ACTION } from '../lib/rules';
import { clock } from '../lib/time';
import type { CampusAlert, DeliveryCounts } from '../types';

/** How many people the active alert reached. Asked again every few seconds. */
export function Deliveries({ alert }: { alert: CampusAlert }) {
  const [counts, setCounts] = useState<DeliveryCounts | null>(null);
  useEffect(() => {
    let cancelled = false;
    const load = () =>
      apiFetch<DeliveryCounts>(`/safety/alerts/${alert.alert_id}/deliveries`)
        .then((next) => !cancelled && setCounts(next))
        .catch(() => {});
    setCounts(null);
    load();
    const id = window.setInterval(load, 3000);
    return () => {
      cancelled = true;
      window.clearInterval(id);
    };
  }, [alert.alert_id]);

  const part = (n: number, of: number) => `${of ? (100 * n) / of : 0}%`;
  return (
    <div className="deliveries">
      <h4>
        Alert sent {clock(alert.sent_at)}: {ACTION[alert.action_type].toLowerCase()}
      </h4>
      {counts && (
        <>
          <div className="delivery-bar" role="img" aria-label={`${counts.DELIVERED} of ${counts.total} received`}>
            <i style={{ width: part(counts.DELIVERED, counts.total) }}>
              <u style={{ width: part(counts.acknowledged, counts.DELIVERED) }} />
            </i>
          </div>
          <dl>
            <div>
              <dt>Received</dt>
              <dd>
                {counts.DELIVERED} of {counts.total}
              </dd>
            </div>
            <div>
              <dt>Acknowledged</dt>
              <dd>{counts.acknowledged}</dd>
            </div>
            <div>
              <dt>Not online yet</dt>
              <dd>{counts.PENDING}</dd>
            </div>
            <div>
              <dt>Failed</dt>
              <dd>{counts.FAILED}</dd>
            </div>
          </dl>
        </>
      )}
    </div>
  );
}
