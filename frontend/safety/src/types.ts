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
  status: string;
  progress_percent: number;
  max_people_count?: number | null;
  crowded?: boolean;
  failure_reason?: string | null;
  video_available?: boolean;
  uploaded_at: string;
}

export interface IncidentItem {
  incident_id: string;
  event_type: string;
  status: string;
  severity: 'LOW' | 'MEDIUM' | 'HIGH';
  priority?: string;
  confidence_score?: number;
  review_note?: string | null;
  location?: string;
  detected_at: string;
  detection_count?: number;
  upload_id?: string | null;
  video_offset_seconds?: number | null;
  has_evidence?: boolean;
  dismissal_reason?: string | null;
  final_outcome?: string | null;
  medical_request?: MedicalRequestItem | null;
  alerts?: {
    alert_id: string;
    action_type: string;
    instructions: string;
    sent_at: string;
  }[];
}

export interface MedicalRequestItem {
  request_id: string;
  incident_id: string;
  incident_type?: string;
  severity?: string;
  location: string;
  status: 'PENDING' | 'ACKNOWLEDGED' | 'DISPATCHED' | 'HANDLED';
  clinical_outcome?: string | null;
  created_at: string;
  updated_at?: string;
}
