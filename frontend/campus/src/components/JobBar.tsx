/** Shows how far an AI request is. The steps and the slide count are the server's own, nothing is estimated. */
import { Check } from 'lucide-react';

export interface Job {
  job_id: string;
  kind: string;
  state: 'QUEUED' | 'RUNNING' | 'DONE' | 'FAILED';
  /** The file or the lecture it works on. */
  about: string | null;
  steps: string[];
  step: number;
  /** How much of this step is done, 0 to 1. Always 0 when it cannot be counted. */
  part: number;
  detail: string | null;
  seconds: number;
  result: any;
  error: string | null;
  /** Who writes: gemini (free) or luna (paid), fixed when the request started. */
  writer?: 'gemini' | 'luna';
}

const clock = (s: number) => `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`;

export function JobBar({ job, compact = false }: { job: Job; compact?: boolean }) {
  const queued = job.state === 'QUEUED';
  const count = job.steps.length || 1;
  const done = job.state === 'DONE' ? 1 : (job.step + job.part) / count;
  const now = queued ? 'Waiting to start' : job.steps[job.step];
  return (
    <div className="job">
      <div
        className="job-track"
        role="progressbar"
        aria-label={now}
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={Math.round(done * 100)}
        aria-valuetext={queued ? now : `Step ${job.step + 1} of ${count}: ${job.detail ?? now}`}
      >
        <div className="job-done" style={{ width: `${done * 100}%` }} />
        {/* the step that is running now: it moves, because its end is not known */}
        {!queued && <div className="job-now" style={{ width: `${((1 - job.part) / count) * 100}%` }} />}
      </div>
      {!compact && (
        <>
          {!queued && job.steps.length > 1 && (
            <ol className="job-steps">
              {job.steps.map((name, i) => (
                <li key={name} className={i < job.step ? 'past' : i === job.step ? 'active' : ''}>
                  {i < job.step && <Check size={13} aria-label="Done" />} {name}
                </li>
              ))}
            </ol>
          )}
          <div className="job-text">
            <span>{job.detail ?? (queued || count === 1 ? now : `Step ${job.step + 1} of ${count}`)}</span>
            {!queued && <span>{clock(job.seconds)}</span>}
          </div>
        </>
      )}
    </div>
  );
}
