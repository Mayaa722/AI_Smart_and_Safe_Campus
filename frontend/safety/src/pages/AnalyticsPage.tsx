import { useEffect, useState } from 'react';
import { apiFetch } from '../api';
import { share, Statistics, type Item } from '../components/Statistics';
import { isAlerted, isFinished, REVIEW_SECONDS } from '../lib/rules';
import { duration } from '../lib/time';
import type { IncidentItem, MedicalRequestItem } from '../types';

const ENDS = [
  { key: 'CLOSED', name: 'Closed', color: 'done' as const },
  { key: 'DISMISSED', name: 'False alarm', color: 'middle' as const },
  { key: 'LOGGED', name: 'Logged only', color: 'light' as const },
  { key: 'OPEN', name: 'Still open', color: 'open' as const },
];

interface Props {
  incidents: IncidentItem[];
  ready: boolean;
  /** Grows with every load of the incidents */
  version: number;
}

/** Counted from the same incidents as the alerts page and the incident log. */
export function AnalyticsPage({ incidents, ready, version }: Props) {
  const [requests, setRequests] = useState<MedicalRequestItem[] | null>(null);
  const [error, setError] = useState('');

  useEffect(() => {
    let cancelled = false;
    apiFetch<MedicalRequestItem[]>('/safety/medical-requests')
      .then((next) => {
        if (cancelled) return;
        setRequests(next);
        setError('');
      })
      .catch((err) => !cancelled && setError(`The requests to the Clinic could not be loaded. ${(err as Error).message}`));
    return () => {
      cancelled = true;
    };
  }, [version]);

  const items: (Item & { incident: IncidentItem })[] = incidents.map((i) => ({
    type: i.event_type,
    place: i.location,
    at: i.detected_at,
    end: isFinished(i) ? i.status : 'OPEN',
    incident: i,
  }));

  return (
    <Statistics
      about="How many incidents there were and how they ended."
      items={items}
      ready={ready}
      error={error}
      ends={ENDS}
      placesTitle="Where it happened most"
      empty="No incidents in this period"
      tiles={(all) => {
        const count = (end: string) => all.filter((i) => i.end === end).length;
        const alerted = all.filter((i) => i.end === 'CLOSED' || isAlerted(i.incident)).length;
        const ids = new Set(all.map((i) => i.incident.incident_id));
        const medical = requests?.filter((r) => ids.has(r.incident_id));
        const helped = medical?.filter((r) => r.status === 'HANDLED').length ?? 0;
        const reviews = all
          .filter((i) => i.incident.reviewed_at)
          .map((i) => Date.parse(i.incident.reviewed_at!) - Date.parse(i.incident.detected_at));
        return [
          { value: all.length, name: 'Incidents detected', note: `${alerted} alerted the campus, ${count('OPEN')} still open` },
          { value: count('CLOSED'), name: 'Handled and closed', note: `${share(count('CLOSED'), all.length)} of all incidents` },
          { value: count('DISMISSED'), name: 'False alarms', note: `${share(count('DISMISSED'), all.length)}, dismissed after review` },
          {
            value: medical?.length ?? '–',
            name: 'Needed the Clinic',
            note: medical ? `${helped} handled, ${medical.length - helped} under way` : 'Not loaded',
          },
          { value: count('LOGGED'), name: 'Logged only', note: 'Too weak to need a review' },
          {
            value: reviews.length ? duration(reviews.reduce((sum, ms) => sum + ms, 0) / reviews.length) : '–',
            name: 'Average time to review',
            note: `From detection to your decision. The limit is ${REVIEW_SECONDS} seconds`,
          },
        ];
      }}
    />
  );
}
