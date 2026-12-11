export type EventType = "appointment" | "medication" | "activity";
export type Recurrence = "none" | "daily" | "weekly";

export interface EventIn {
  type: EventType;
  title: string;
  message: string;
  start_date: string; // YYYY-MM-DD
  time_of_day: string; // HH:MM or HH:MM:SS
  recurrence: Recurrence;
  days_of_week: string | null; // "0,2,4" (Monday=0 .. Sunday=6)
  end_date: string | null; // YYYY-MM-DD | null
}

export interface EventOut extends EventIn {
  id: number;
  patient_id: number;
  is_active: boolean;
  created_at: string;
  updated_at: string;
}

export interface OccurrenceOut {
  event_id: number;
  type: EventType | string;
  title: string;
  message: string;
  due_at: string; // ISO datetime in Cairo time
}

export interface ActiveReminderOut {
  event_id: number;
  type: EventType | string;
  title: string;
  message: string;
  due_at: string;
  expires_at: string;
}

export interface AckIn {
  event_id: number;
  due_at: string;
}

export interface AckOut {
  event_id: number;
  due_at: string;
  done_at: string;
}

export interface ConfirmationOut {
  event_id: number;
  type: EventType | string;
  title: string;
  due_at: string;
  done_at: string | null;
}

export interface TestPushOut {
  sent: boolean;
  subscriptions: number;
  problem?: "no_subscription" | "key_file_missing" | "send_failed" | null;
}

export interface FactIn {
  text: string;
  /** Left out: a new fact stays hidden from the patient, an edited one keeps its setting. */
  show_to_patient?: boolean;
  /** The wording the patient reads. Left out: unchanged. Empty: removed. */
  patient_text?: string;
}

/** One line of the patient's "remember" card. */
export interface RememberOut {
  id: string;
  text: string;
}

export interface FactOut {
  id: number;
  patient_id: number;
  text: string;
  is_active: boolean;
  /** Missing when the backend is older than the "remember" card. */
  show_to_patient?: boolean;
  patient_text?: string | null;
  updated_at: string;
}

export interface PatientIn {
  name: string;
}

export interface PatientOut {
  id: number;
  name: string;
}

export type ChatStatus = "answered" | "no_info" | "refused" | "proposal" | "clarify";

export interface ChatTurn {
  role: "user" | "assistant";
  content: string;
  status?: ChatStatus | null;
}

export interface ChatIn {
  question: string;
  history: ChatTurn[];
  previous_question?: string | null;
}

export interface SourceOut {
  type: "event" | "fact" | "person" | "patient";
  id: number;
  label: string;
}

export interface ChatOut {
  status: ChatStatus;
  answer: string;
  source_ids: string[];
  sources: SourceOut[];
  proposed_event: EventIn | null;
}

export interface LoginIn {
  username: string;
  password: string;
}

export interface TokenOut {
  access_token: string;
  token_type: string;
  expires_at: string;
}

export interface CaregiverOut {
  id: number;
  username: string;
  patient_id: number;
}

export interface VapidKeyOut {
  public_key: string;
}

export interface SubscriptionOut {
  id: number;
  endpoint: string;
}

export interface PersonIn {
  name: string;
  relation: string;
  note?: string | null;
  /** One sentence said to the patient when this person is recognised. */
  patient_line?: string | null;
}

export interface PersonOut {
  id: number;
  name: string;
  relation: string;
  note: string | null;
  patient_line?: string | null;
  face_registered: boolean;
  face_registered_at: string | null;
  invite_pending: boolean;
}

export interface InviteOut {
  url: string;
  expires_at: string;
}

export interface DeviceLinkOut {
  url: string;
  /** False when the face models or runtime files are missing on the server. */
  face_ready?: boolean;
}
