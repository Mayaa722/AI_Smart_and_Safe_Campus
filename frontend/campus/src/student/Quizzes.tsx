import { Sparkles } from 'lucide-react';
import { useCallback, useEffect, useState } from 'react';
import { apiFetch } from '../api';
import { type Job, JobBar } from '../components/JobBar';
import { ErrorNote, Line, Notes, SourcePicker } from './parts';
import { canStudy, dateTime, slideList, type Study, waitForJob } from './study';

interface QuizEntry {
  quiz_id: string;
  created_at: string;
  attempts: { attempt_id: string; status: string; score: number | null; max_score: number | null }[];
}

interface Question {
  question_id: string;
  position: number;
  prompt: string;
  options: { option_id: string; text: string }[];
}

interface Result {
  attempt_id: string;
  quiz_id: string;
  score: number;
  max_score: number;
  items: (Question & { selected_option_id: string; correct_option_id: string; correct: boolean; explanation: string; slides: number[] })[];
}

interface Props {
  study: Study;
  lectureId: string;
  /** A topic to practise, chosen on the dashboard. */
  topic: string;
  onSelect: (id: string) => void;
}

export function Quizzes({ study, lectureId, topic, onSelect }: Props) {
  return (
    <>
      <SourcePicker study={study} value={lectureId} onSelect={onSelect} />
      {canStudy(study, lectureId) ? (
        <LectureQuizzes key={`${lectureId} ${topic}`} lectureId={lectureId} startTopic={topic} />
      ) : (
        <div className="card">
          <h3 className="card-title">Practice Quizzes</h3>
          <p className="muted">Choose a lecture or one of your uploads above to make a quiz from it.</p>
        </div>
      )}
    </>
  );
}

function LectureQuizzes({ lectureId, startTopic }: { lectureId: string; startTopic: string }) {
  const [quizzes, setQuizzes] = useState<QuizEntry[]>([]);
  const [count, setCount] = useState(5);
  const [topic, setTopic] = useState(startTopic);
  const [quiz, setQuiz] = useState<{ quiz_id: string; questions: Question[] } | null>(null);
  const [attemptId, setAttemptId] = useState('');
  const [answers, setAnswers] = useState<Record<string, string>>({});
  const [result, setResult] = useState<Result | null>(null);
  const [busy, setBusy] = useState<'' | 'make' | 'open' | 'submit'>('');
  const [job, setJob] = useState<Job | null>(null);
  const [error, setError] = useState('');

  const path = `/education/student/lectures/${lectureId}/quizzes`;
  const load = useCallback(() => apiFetch<QuizEntry[]>(path).then(setQuizzes), [path]);
  useEffect(() => {
    load().catch((err) => setError(err.message));
  }, [load]);

  const run = async (what: typeof busy, work: () => Promise<unknown>) => {
    setBusy(what);
    setError('');
    try {
      await work();
    } catch (err: any) {
      setError(err.message);
    } finally {
      setBusy('');
    }
  };

  const take = async (quizId: string) => {
    const [next, attempt] = await Promise.all([
      apiFetch<{ quiz_id: string; questions: Question[] }>(`/education/student/quizzes/${quizId}`),
      apiFetch<{ attempt_id: string }>(`/education/student/quizzes/${quizId}/attempts`, { method: 'POST' }),
    ]);
    setResult(null);
    setAnswers({});
    setQuiz(next);
    setAttemptId(attempt.attempt_id);
  };

  const make = () =>
    run('make', async () => {
      const started = await apiFetch<Job>(path, {
        method: 'POST',
        body: JSON.stringify({ questions: count, topic: topic.trim() || null }),
      });
      setJob(started);
      const made = await waitForJob(started.job_id, setJob).finally(() => setJob(null));
      await load();
      await take(made.quiz_id);
    });

  const submit = () =>
    run('submit', async () => {
      const res = await apiFetch<Result>(`/education/student/attempts/${attemptId}/submit`, {
        method: 'POST',
        body: JSON.stringify({
          answers: Object.entries(answers).map(([question_id, option_id]) => ({ question_id, option_id })),
        }),
      });
      setQuiz(null);
      setResult(res);
      await load();
    });

  const review = (id: string) =>
    run('open', async () => {
      setResult(await apiFetch<Result>(`/education/student/attempts/${id}`));
      setQuiz(null);
    });

  const left = quiz ? quiz.questions.length - Object.keys(answers).length : 0;

  return (
    <>
      <div className="card">
        <h3 className="card-title">Make a practice quiz</h3>
        <div className="quiz-form">
          <div className="field">
            <label htmlFor="quiz-count">Questions</label>
            <select id="quiz-count" className="select" value={count} onChange={(e) => setCount(Number(e.target.value))}>
              {[3, 5, 8, 12, 15].map((n) => (
                <option key={n}>{n}</option>
              ))}
            </select>
          </div>
          <div className="field">
            <label htmlFor="quiz-topic">Topic (optional)</label>
            <input
              id="quiz-topic"
              className="input"
              maxLength={200}
              placeholder="Empty = the whole lecture or file"
              value={topic}
              onChange={(e) => setTopic(e.target.value)}
            />
          </div>
          <button className="btn btn-primary" onClick={make} disabled={busy !== ''}>
            <Sparkles size={15} /> {busy === 'make' ? 'Writing your quiz…' : 'Make the quiz'}
          </button>
        </div>
        {job && <JobBar job={job} />}
        <ErrorNote text={error} />
      </div>

      {quiz && (
        <div className="card">
          <h3 className="card-title">Your quiz</h3>
          <div className="questions">
            {quiz.questions.map((q) => (
              <fieldset key={q.question_id}>
                <legend>
                  {q.position}. <Line text={q.prompt} />
                </legend>
                {q.options.map((o) => (
                  <label key={o.option_id} className="option">
                    <input
                      type="radio"
                      name={q.question_id}
                      checked={answers[q.question_id] === o.option_id}
                      onChange={() => setAnswers((a) => ({ ...a, [q.question_id]: o.option_id }))}
                    />
                    <Line text={o.text} />
                  </label>
                ))}
              </fieldset>
            ))}
          </div>
          <div className="row">
            <button className="btn btn-teal" onClick={submit} disabled={left > 0 || busy !== ''}>
              Submit quiz
            </button>
            {left > 0 && <span className="muted">{left} left to answer</span>}
          </div>
        </div>
      )}

      {result && (
        <div className="card">
          <div className="card-head">
            <h3 className="card-title">
              Your score: {result.score} of {result.max_score}
            </h3>
            <button className="btn btn-outline btn-sm" onClick={() => run('open', () => take(result.quiz_id))} disabled={busy !== ''}>
              Try again
            </button>
          </div>
          <div className="questions">
            {result.items.map((q) => (
              <div key={q.question_id}>
                <h4>
                  {q.position}. <Line text={q.prompt} />
                </h4>
                {q.options.map((o) => {
                  const right = o.option_id === q.correct_option_id;
                  const mine = o.option_id === q.selected_option_id;
                  return (
                    <div key={o.option_id} className={`option ${right ? 'right' : mine ? 'wrong' : ''}`}>
                      <Line text={o.text} />
                      {(right || mine) && (
                        <span className={`pill ${right ? 'pill-success' : 'pill-danger'}`}>
                          {right ? (mine ? 'Your answer, correct' : 'Correct answer') : 'Your answer'}
                        </span>
                      )}
                    </div>
                  );
                })}
                <Notes text={q.explanation} />
                {!q.explanation.includes('[slide') && <span className="muted">{slideList(q.slides)}</span>}
              </div>
            ))}
          </div>
        </div>
      )}

      {quizzes.length > 0 && (
        <div className="card">
          <h3 className="card-title">My quizzes for this material</h3>
          <ul className="plain-list">
            {quizzes.map((q) => {
              const done = q.attempts.filter((a) => a.status === 'SUBMITTED');
              return (
                <li key={q.quiz_id}>
                  <span>{dateTime(q.created_at)}</span>
                  <span className="row">
                    {done.map((a) => (
                      <button key={a.attempt_id} className="btn btn-outline btn-sm" onClick={() => review(a.attempt_id)} disabled={busy !== ''}>
                        See result: {a.score} of {a.max_score}
                      </button>
                    ))}
                    <button className="btn btn-primary btn-sm" onClick={() => run('open', () => take(q.quiz_id))} disabled={busy !== ''}>
                      {done.length > 0 ? 'Try again' : 'Start'}
                    </button>
                  </span>
                </li>
              );
            })}
          </ul>
        </div>
      )}
    </>
  );
}
