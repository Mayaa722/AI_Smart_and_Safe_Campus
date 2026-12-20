/** Everything a student can study: published course lectures and their own private files. */
import { useCallback, useEffect, useState } from 'react';
import { apiFetch, getToken } from '../api';
import type { Job } from '../components/JobBar';
import type { Course, LectureSummary } from '../types';

export interface OwnFile {
  lecture_id: string;
  title: string;
  file: {
    material_id: string;
    file_name: string;
    size_bytes: number;
    status: 'UPLOADED' | 'PROCESSING' | 'READY' | 'FAILED';
    failure_reason: string | null;
    uploaded_at: string;
  };
}

export interface CourseLectures {
  course: Course;
  lectures: LectureSummary[];
}

export interface Study {
  loading: boolean;
  error: string;
  courses: CourseLectures[];
  ownFiles: OwnFile[];
  /** Own files that are being read right now. */
  reading: (file: OwnFile) => boolean;
  /** The request that reads an own file now. */
  job: Job | null;
  addFile: (file: File, title: string) => Promise<OwnFile>;
  readAgain: (lectureId: string) => Promise<void>;
  removeFile: (lectureId: string) => Promise<void>;
  reload: () => Promise<void>;
}

const OWN = '/education/student/own-files';

export function useStudy(): Study {
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [courses, setCourses] = useState<CourseLectures[]>([]);
  const [ownFiles, setOwnFiles] = useState<OwnFile[]>([]);
  const [started, setStarted] = useState<string[]>([]); // reading was asked for, the server may not have begun

  const [job, setJob] = useState<Job | null>(null);

  const loadOwn = useCallback(async () => setOwnFiles(await apiFetch<OwnFile[]>(OWN)), []);

  const reload = useCallback(async () => {
    try {
      const list = await apiFetch<Course[]>('/education/student/courses');
      const [withLectures] = await Promise.all([
        Promise.all(
          list.map(async (course) => ({
            course,
            lectures: await apiFetch<LectureSummary[]>(`/education/student/courses/${course.course_id}/lectures`),
          })),
        ),
        loadOwn(),
      ]);
      setCourses(withLectures);
      setError('');
    } catch (err: any) {
      setError(`Your lectures could not be loaded. ${err.message}`);
    } finally {
      setLoading(false);
    }
  }, [loadOwn]);

  useEffect(() => {
    void reload();
  }, [reload]);

  /** Follows the reading of a file. The list of files says how it ended. */
  const follow = useCallback(
    (started: Job) => {
      setJob(started);
      waitForJob(started.job_id, setJob)
        .catch(() => {})
        .then(loadOwn)
        .catch(() => {})
        .finally(() => setJob(null));
    },
    [loadOwn],
  );
  useEffect(() => {
    currentJob('PROCESS_MATERIAL').then((open) => open && follow(open), () => {});
  }, [follow]);

  const reading = (f: OwnFile) =>
    f.file.status === 'PROCESSING' || (f.file.status === 'UPLOADED' && started.includes(f.lecture_id));
  const waiting = ownFiles.some(reading);

  // Ask again only while a file is being read.
  useEffect(() => {
    if (!waiting) return;
    const timer = setInterval(() => void loadOwn().catch(() => {}), 2500);
    return () => clearInterval(timer);
  }, [waiting, loadOwn]);

  return {
    loading,
    error,
    courses,
    ownFiles,
    reading,
    job,
    reload,
    addFile: async (file, title) => {
      const body = new FormData();
      body.append('file', file);
      if (title.trim()) body.append('title', title.trim());
      const { lecture, job } = await apiFetch<{ lecture: OwnFile; job: Job | null }>(OWN, { method: 'POST', body });
      if (job) setStarted((s) => [...s, lecture.lecture_id]);
      setOwnFiles((files) => [lecture, ...files]);
      if (job) follow(job);
      return lecture;
    },
    readAgain: async (id) => {
      const job = await apiFetch<Job>(`${OWN}/${id}/process`, { method: 'POST' });
      setStarted((s) => [...s, id]);
      setOwnFiles((files) =>
        files.map((f) => (f.lecture_id === id ? { ...f, file: { ...f.file, status: 'PROCESSING' } } : f)),
      );
      follow(job);
    },
    removeFile: async (id) => {
      await apiFetch(`${OWN}/${id}`, { method: 'DELETE' });
      setOwnFiles((files) => files.filter((f) => f.lecture_id !== id));
    },
  };
}

/** What the tutor and the quizzes can use: own files only once they are read. */
export function canStudy(study: Study, lectureId: string): boolean {
  return (
    study.courses.some((c) => c.lectures.some((l) => l.lecture_id === lectureId)) ||
    study.ownFiles.some((f) => f.lecture_id === lectureId && f.file.status === 'READY')
  );
}

/** Waits for an AI request. Throws the server's own message when it fails. */
export async function waitForJob(jobId: string, onChange?: (job: Job) => void): Promise<any> {
  for (let i = 0; i < 3600; i++) {
    await new Promise((r) => setTimeout(r, 1000));
    const job = await apiFetch<Job>(`/education/jobs/${jobId}`);
    onChange?.(job);
    if (job.state === 'DONE') return job.result;
    if (job.state === 'FAILED') throw new Error(job.error || 'The AI request failed. Please try again.');
  }
  throw new Error('This is taking too long. Look again in a few minutes.');
}

/** A request of this kind that is still running, for example after the page was loaded again. */
export async function currentJob(...kinds: string[]): Promise<Job | null> {
  const { job } = await apiFetch<{ job: Job | null }>('/education/jobs/current');
  return job && kinds.includes(job.kind) ? job : null;
}

export const openLectureFile = (fileId: string, fileName: string) => openFile(`/education/student/files/${fileId}`, fileName);

/** PDF opens in a new tab, PowerPoint and Word are downloaded. */
export async function openFile(path: string, fileName: string) {
  const res = await fetch(`/api${path}`, {
    headers: { Authorization: `Bearer ${getToken()}` },
  });
  if (!res.ok) {
    const detail = await res.json().then((d) => d.detail, () => null);
    throw new Error(typeof detail === 'string' ? detail : 'This file could not be opened.');
  }
  const url = URL.createObjectURL(await res.blob());
  const link = document.createElement('a');
  link.href = url;
  if (res.headers.get('content-type')?.includes('pdf')) link.target = '_blank';
  else link.download = fileName;
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 60_000);
}

export const shortDate = (iso: string) =>
  new Date(iso).toLocaleDateString(undefined, { day: 'numeric', month: 'short' });
export const dateTime = (iso: string) =>
  new Date(iso).toLocaleString(undefined, { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' });
export const slideList = (slides: number[]) =>
  slides.length ? `${slides.length > 1 ? 'Slides' : 'Slide'} ${slides.join(', ')}` : '';
