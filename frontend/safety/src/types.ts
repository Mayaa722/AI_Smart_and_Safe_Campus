export type SafetyRole = 'SECURITY' | 'CLINIC';

export interface User {
  user_id: string;
  name: string;
  email: string;
  role: SafetyRole;
}

export interface LoginResponse {
  access_token: string;
  token_type: string;
  idle_timeout_minutes: number;
  user: User;
}

export interface CameraItem {
  camera_id: string;
  location: string;
  status: string;
}

export interface VideoUploadItem {
  upload_id: string;
  file_name: string;
  location: string;
  status: 'UPLOADED' | 'PROCESSING' | 'DONE' | 'FAILED';
  progress_percent: number;
  max_people_count?: number | null;
  crowded?: boolean;
  failure_reason?: string | null;
  video_available?: boolean;
  uploaded_at: string;
}

export type EventType = 'FIRE' | 'SMOKE' | 'VIOLENCE';
export type Severity = 'LOW' | 'MEDIUM' | 'HIGH' | 'CRITICAL';
export type ActionType = 'EVACUATE' | 'AVOID_AREA' | 'SHELTER_IN_PLACE';
export type MedicalStatus = 'PENDING' | 'ACKNOWLEDGED' | 'DISPATCHED' | 'HANDLED';
export type IncidentStatus =
  | 'DETECTED'
  | 'LOGGED'
  | 'PENDING_REVIEW'
  | 'FOOTAGE_REVIEW'
  | 'DISMISSED'
  | 'CONFIRMED'
  | 'MEDICAL_RESPONSE'
  | 'RESPONDING'
  | 'CLOSED';

export interface CampusAlert {
  alert_id: string;
  action_type: ActionType;
  instructions: string;
  sent_at: string;
  replaced_by_alert_id: string | null;
}

export interface MedicalRequestItem {
  request_id: string;
  incident_id: string;
  incident_type: EventType;
  location: string;
  status: MedicalStatus;
  clinical_outcome: string | null;
  created_at: string;
}

/** The recorded moment of a live danger. Smoke that became fire has two. */
export interface ClipItem {
  clip_id: string;
  event_type: EventType;
  seconds: number;
  moment_seconds: number; // when in the recording the danger was detected
  complete: boolean; // the seconds after the danger are in it as well
}

export interface IncidentItem {
  incident_id: string;
  event_type: EventType;
  status: IncidentStatus;
  severity: Severity;
  priority: 'NORMAL' | 'URGENT';
  confidence_score: number;
  review_note: string | null;
  location: string;
  camera_id: string | null;
  upload_id: string | null;
  video_offset_seconds: number | null;
  has_evidence: boolean;
  detected_at: string;
  escalated_at: string | null;
  reviewed_at: string | null;
  closed_at: string | null;
  clips?: ClipItem[]; // oldest first
  // Only in the detail of one incident
  dismissal_reason?: string | null;
  final_outcome?: string | null;
  medical_request?: MedicalRequestItem | null;
  alerts?: CampusAlert[]; // newest first
}

export interface DeliveryCounts {
  PENDING: number;
  DELIVERED: number;
  FAILED: number;
  acknowledged: number;
  total: number;
}
