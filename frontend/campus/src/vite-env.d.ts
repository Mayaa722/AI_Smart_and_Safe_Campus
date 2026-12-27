/// <reference types="vite/client" />

interface ImportMetaEnv {
  /** Only in a local .env.local for the "For testing only" box; never in git, never in a production build. */
  readonly VITE_TEST_STUDENT_EMAIL?: string;
  readonly VITE_TEST_STUDENT_PASSWORD?: string;
  readonly VITE_TEST_PROFESSOR_EMAIL?: string;
  readonly VITE_TEST_PROFESSOR_PASSWORD?: string;
}
