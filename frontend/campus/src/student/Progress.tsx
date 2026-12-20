/** The dashboard's analytics. Everything here is the student's own data, and only the student can ask for it. */
import { BarChart3, HeartHandshake } from 'lucide-react';
import { useEffect, useState } from 'react';
import { apiFetch } from '../api';
import type { CheckIn } from '../types';
import { LineChart } from './LineChart';
import { ErrorNote } from './parts';
import { dateTime, shortDate } from './study';

interface ProgressData {
  totals: { quizzes: number; average_percent: number | null; tutor_questions: number; own_files: number };
  quizzes: { attempt_id: string; lecture: string; submitted_at: string; percent: number }[];
  lectures: { lecture_id: string; title: string; own: boolean; quizzes: number; average_percent: number; can_open: boolean }[];
  review: { topic: string; lecture_id: string; lecture: string; answered: number; correct: number; can_open: boolean }[];
}

export function LearningProgress({ onPractise }: { onPractise: (lectureId: string, topic: string) => void }) {
  const [data, setData] = useState<ProgressData | null>(null);
  const [error, setError] = useState('');
  useEffect(() => {
    apiFetch<ProgressData>('/education/student/progress')
      .then(setData)
      .catch((err) => setError(`Your progress could not be loaded. ${err.message}`));
  }, []);

  if (!data) return error ? <ErrorNote text={error} /> : <div className="card muted">Loading your progress…</div>;
  const { totals, quizzes, lectures, review } = data;
  const tiles = [
    { label: 'Quizzes done', value: totals.quizzes },
    { label: 'Average score', value: totals.average_percent === null ? 'None yet' : `${totals.average_percent}%` },
    { label: 'Questions to the tutor', value: totals.tutor_questions },
    { label: 'My own files', value: totals.own_files },
  ];

  return (
    <section className="analytics" aria-label="My learning progress">
      <h2 className="section-title">
        <BarChart3 size={18} color="#2563eb" /> My learning progress
      </h2>
      <div className="tiles">
        {tiles.map((t) => (
          <div key={t.label} className="card tile">
            <div className="muted">{t.label}</div>
            <div className="tile-value">{t.value}</div>
          </div>
        ))}
      </div>
      {quizzes.length === 0 ? (
        <div className="card muted">
          Take a practice quiz to see your scores, your progress in each lecture, and the topics to review.
        </div>
      ) : (
        <div className="grid-2">
          <div className="card">
            <h3 className="card-title">Quiz scores over time</h3>
            <LineChart
              title="Quiz scores over time"
              series={[{ name: 'Score', color: '#2563eb', values: quizzes.map((q) => q.percent) }]}
              points={quizzes.map((q) => ({
                short: shortDate(q.submitted_at),
                long: `${q.lecture}, ${dateTime(q.submitted_at)}`,
              }))}
              ticks={[0, 25, 50, 75, 100]}
              format={(v) => `${v}%`}
              reference={quizzes.length > 1 ? { value: totals.average_percent!, label: 'your average,' } : undefined}
            />
          </div>
          <div className="card">
            <h3 className="card-title">Average score per lecture</h3>
            <ul className="bars">
              {lectures.map((l) => (
                <li key={l.lecture_id}>
                  <div className="bar-label">
                    <span>
                      {l.title}
                      {l.own && <span className="muted"> (my file)</span>}
                    </span>
                    <strong>{l.average_percent}%</strong>
                  </div>
                  <div className="bar" title={`${l.title}: ${l.average_percent}% in ${l.quizzes} ${l.quizzes === 1 ? 'quiz' : 'quizzes'}`}>
                    <div style={{ width: `${l.average_percent}%` }} />
                  </div>
                  <div className="muted">
                    {l.quizzes} {l.quizzes === 1 ? 'quiz' : 'quizzes'}
                  </div>
                </li>
              ))}
            </ul>
          </div>
          <div className="card" style={{ gridColumn: '1 / -1' }}>
            <h3 className="card-title">Topics to review</h3>
            {review.length === 0 ? (
              <p className="muted">No weak topics in your quizzes so far.</p>
            ) : (
              <ul className="plain-list">
                {review.map((r) => (
                  <li key={`${r.lecture_id} ${r.topic}`}>
                    <span>
                      <strong>{r.topic}</strong>
                      <span className="muted" style={{ display: 'block' }}>
                        {r.lecture}, {r.correct} of {r.answered} answers correct
                      </span>
                    </span>
                    {r.can_open ? (
                      <button className="btn btn-outline btn-sm" onClick={() => onPractise(r.lecture_id, r.topic)}>
                        Practise again
                      </button>
                    ) : (
                      <span className="muted">This lecture is no longer open</span>
                    )}
                  </li>
                ))}
              </ul>
            )}
          </div>
        </div>
      )}
    </section>
  );
}

interface WellbeingProps {
  checkIns: CheckIn[];
  allowed: boolean;
  onAllow: () => void;
  onCheckIn: () => void;
}

export function WellbeingProgress({ checkIns, allowed, onAllow, onCheckIn }: WellbeingProps) {
  const shown = checkIns.slice(0, 30).reverse(); // the server sends the newest first
  return (
    <section className="analytics" aria-label="My well-being">
      <h2 className="section-title">
        <HeartHandshake size={18} color="#0f766e" /> My well-being
      </h2>
      <div className="card">
        {!allowed ? (
          <>
            <p className="muted">
              Your mood and stress chart is off. Turn it on to see your check-ins over time. Only you can see it, and you
              can turn it off again in Privacy &amp; Consent.
            </p>
            <button className="btn btn-teal btn-sm" style={{ marginTop: 12 }} onClick={onAllow}>
              Show my mood and stress chart
            </button>
          </>
        ) : shown.length === 0 ? (
          <>
            <p className="muted">Save a check-in to start your mood and stress chart.</p>
            <button className="btn btn-teal btn-sm" style={{ marginTop: 12 }} onClick={onCheckIn}>
              Check in now
            </button>
          </>
        ) : (
          <>
            <h3 className="card-title">Mood and stress, from your check-ins</h3>
            <p className="muted">1 is very low. 5 is very good for mood, and very high for stress.</p>
            <LineChart
              title="Mood and stress from your check-ins"
              series={[
                { name: 'Mood', color: '#0d9488', values: shown.map((c) => c.mood) },
                { name: 'Stress', color: '#c2410c', values: shown.map((c) => c.stress) },
              ]}
              points={shown.map((c) => ({ short: shortDate(c.submitted_at), long: dateTime(c.submitted_at) }))}
              ticks={[1, 2, 3, 4, 5]}
              format={String}
            />
          </>
        )}
      </div>
    </section>
  );
}
