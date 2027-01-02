export type CampusRole = 'STUDENT' | 'PROFESSOR' | 'THERAPIST';
/** Their pages are the Safety website, at /safety/ on the same address. */
export type SafetyRole = 'SECURITY' | 'CLINIC';

export interface User {
  user_id: string;
  name: string;
  email: string;
  role: CampusRole | SafetyRole;
  theme?: string;
  language?: string;
}

export interface LoginResponse {
  access_token: string;
  token_type: string;
  idle_timeout_minutes: number;
  user: User;
}

export interface CampusAlert {
  alert_id: string;
  incident_id?: string;
  event_type?: string; // FIRE, SMOKE or VIOLENCE
  action_type: string;
  instructions: string;
  location?: string;
  sent_at: string;
  acknowledged?: boolean;
  replaced?: boolean; // a newer alert exists for the same incident
}

export interface Course {
  course_id: string;
  code: string;
  title: string;
}

export interface LectureSummary {
  lecture_id: string;
  course_id?: string;
  title: string;
  sequence?: number;
  hidden?: boolean; // deleted by the professor, can be restored
  published_count?: number;
}

export interface LectureMaterial {
  material_id: string;
  file_name: string;
  media_type?: string;
  status: string;
  failure_reason?: string | null;
  uploaded_at?: string;
}

export interface GeneratedContent {
  content_id: string;
  content_type: 'SUMMARY' | 'EXPLANATION';
  title?: string | null;
  status: string;
  text?: string;
  citations?: unknown[];
  created_at?: string;
}

export interface ConsentState {
  analysis: boolean;
  trends: boolean;
  chat: boolean;
  therapist: boolean;
  academic: boolean;
  updated_at?: string | null;
}

export interface CheckIn {
  check_in_id: string;
  mood: number;
  stress: number;
  submitted_at: string;
}

export interface BloomChatSummary {
  conversation_id: string;
  started_at: string;
  ended_at: string | null;
  messages: number;
}

export interface TherapistAlert {
  alert_id: string;
  student: { name: string; student_id: string };
  alert_type: string;
  risk_level: number;
  status: 'OPEN' | 'IN_REVIEW' | 'CLOSED';
  summary?: string;
  created_at: string;
  decision?: {
    type: 'FOLLOW_UP' | 'NO_ACTION';
    note?: string | null;
    decided_at?: string;
  } | null;
}
