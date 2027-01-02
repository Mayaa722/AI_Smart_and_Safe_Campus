/** Loading data for a page: the server's own data, never examples. */
import { DependencyList, useCallback, useEffect, useRef, useState } from 'react';
import { apiFetch } from '../api';

export interface Loaded<T> {
  data: T | null;
  error: string;
  loading: boolean;
  reload: () => Promise<void>;
  set: (next: T | ((old: T | null) => T)) => void;
}

/** GET a path; reloads when the path changes. A null path loads nothing. */
export function useLoad<T>(path: string | null, deps: DependencyList = []): Loaded<T> {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(Boolean(path));
  const current = useRef(path);
  current.current = path;

  const reload = useCallback(async () => {
    if (!path) return;
    setLoading(true);
    try {
      const value = await apiFetch<T>(path);
      if (current.current === path) {
        setData(value);
        setError('');
      }
    } catch (err: any) {
      if (current.current === path) setError(err.message || 'Something went wrong. Please try again.');
    } finally {
      if (current.current === path) setLoading(false);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [path, ...deps]);

  useEffect(() => {
    setData(null);
    void reload();
  }, [reload]);

  return { data, error, loading, reload, set: setData as Loaded<T>['set'] };
}

/** Runs an action with busy and error state. */
export function useAction() {
  const [busy, setBusy] = useState('');
  const [error, setError] = useState('');
  const run = useCallback(async (what: string, work: () => Promise<unknown>) => {
    setBusy(what);
    setError('');
    try {
      await work();
      return true;
    } catch (err: any) {
      setError(err.message || 'Something went wrong. Please try again.');
      return false;
    } finally {
      setBusy('');
    }
  }, []);
  return { busy, error, setError, run };
}

// ---------- shapes the server sends ----------

export interface CourseView {
  course_id: string;
  code: string;
  title: string;
  picture: string | null;
  picture_version: string | null;
}

export interface Submission {
  submission_id: string;
  submitted_at: string;
  late: boolean;
  files: { file_id: string; file_name: string; size_bytes: number; added_at: string }[];
}

export interface GradeValue {
  score: number;
  feedback: string | null;
}

export type HandIn = 'FILE' | 'QUESTIONS' | 'ELSEWHERE';
export type ReviewFrom = 'HANDED_IN' | 'GRADED' | 'GRADES_SHOWN';

export interface Item {
  item_id: string;
  course_id: string;
  kind: 'EXAM' | 'ASSIGNMENT';
  title: string;
  instructions: string;
  due_at: string | null;
  max_score: number;
  published_at: string | null;
  shown_at?: string | null;
  draft?: boolean;
  hand_in: HandIn;
  review_from: ReviewFrom;
  file: { file_name: string; size_bytes: number } | null;
}

export interface StudentItem extends Item {
  submission: Submission | null;
  grade: GradeValue | null;
  graded: boolean;
  course_code?: string;
  course_title?: string;
}

export interface Question {
  question_id: string;
  position: number;
  text: string;
  options: string[];
  points: number;
  correct?: number;
}

export interface Comment {
  comment_id: string;
  text: string;
  created_at: string;
  author: string;
  from_professor: boolean;
}

export interface Announcement {
  announcement_id: string;
  title: string;
  text: string;
  posted_at: string;
  posted_by: string;
}

export interface Lecture {
  lecture_id: string;
  title: string;
  sequence: number;
  course_id: string | null;
  hidden: boolean;
}

export interface Material {
  material_id: string;
  lecture_id: string;
  file_name: string;
  media_type: string;
  size_bytes: number;
  status: 'UPLOADED' | 'PROCESSING' | 'READY' | 'FAILED';
  failure_reason: string | null;
  uploaded_at: string;
}

export interface Content {
  content_id: string;
  lecture_id: string;
  content_type: 'SUMMARY' | 'EXPLANATION';
  version: number;
  status: 'VALIDATED' | 'APPROVED' | 'PUBLISHED' | 'REJECTED';
  title: string | null;
  text: string;
  slides: number[];
  uncertainties: string[];
  warnings: string[];
  created_at: string;
  reviewed_at: string | null;
  published_at: string | null;
  review_note: string | null;
  /** gemini or luna; empty before 2 January 2027 */
  writer?: string | null;
}

export interface Participant {
  participant_id: string;
  student_number: string;
  name: string;
  email: string;
  pending: boolean;
}

export interface Progress {
  totals: { quizzes: number; average_percent: number | null; tutor_questions: number; own_files: number };
  quizzes: { attempt_id: string; lecture: string; submitted_at: string; percent: number }[];
  lectures: { lecture_id: string; course_id?: string | null; title: string; own: boolean; quizzes: number; average_percent: number; can_open: boolean }[];
  review: { topic: string; lecture_id: string; lecture: string; answered: number; correct: number; can_open: boolean }[];
}

export const kb = (bytes: number) =>
  bytes >= 1024 * 1024 ? `${(bytes / 1024 / 1024).toFixed(1)} MB` : `${Math.max(1, Math.round(bytes / 1024))} KB`;
