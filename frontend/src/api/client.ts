import {
  type AckIn,
  type AckOut,
  type ActiveReminderOut,
  type CaregiverOut,
  type ChatIn,
  type ChatOut,
  type ConfirmationOut,
  type DeviceLinkOut,
  type EventIn,
  type EventOut,
  type FactIn,
  type FactOut,
  type RememberOut,
  type InviteOut,
  type LoginIn,
  type OccurrenceOut,
  type PatientIn,
  type PatientOut,
  type PersonIn,
  type PersonOut,
  type SubscriptionOut,
  type TestPushOut,
  type TokenOut,
  type VapidKeyOut,
} from "../types/api";

const API_BASE = (import.meta.env.VITE_API_BASE_URL || "").replace(/\/+$/, "");
const TOKEN_STORAGE_KEY = "rekindle_caregiver_token";
export const UNAUTHORIZED_EVENT = "rekindle:unauthorized";

export class ApiError extends Error {
  status: number;
  detail: unknown;

  constructor(status: number, message: string, detail?: unknown) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.detail = detail;
  }
}

export function getStoredToken(): string | null {
  try {
    return localStorage.getItem(TOKEN_STORAGE_KEY);
  } catch {
    return null;
  }
}

export function setStoredToken(token: string): void {
  try {
    localStorage.setItem(TOKEN_STORAGE_KEY, token);
  } catch {
    // ignore storage errors
  }
}

export function clearStoredToken(): void {
  try {
    localStorage.removeItem(TOKEN_STORAGE_KEY);
  } catch {
    // ignore storage errors
  }
}

function extractErrorMessage(status: number, data: unknown): string {
  if (data && typeof data === "object" && "detail" in data) {
    const detail = (data as { detail: unknown }).detail;
    if (typeof detail === "string") {
      return detail;
    }
    if (Array.isArray(detail)) {
      return detail
        .map((item) => {
          if (item && typeof item === "object" && "msg" in item) {
            return String((item as { msg: unknown }).msg);
          }
          return JSON.stringify(item);
        })
        .join(" | ");
    }
  }
  return `خطأ من الخادم (${status})`;
}

interface RequestOptions extends RequestInit {
  auth?: boolean;
  emitUnauthorized?: boolean;
}

async function request<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const { auth = false, emitUnauthorized = true, headers, ...rest } = options;
  const finalHeaders = new Headers(headers);

  if (rest.body && !finalHeaders.has("Content-Type")) {
    finalHeaders.set("Content-Type", "application/json");
  }

  if (auth) {
    const token = getStoredToken();
    if (token) {
      finalHeaders.set("Authorization", `Bearer ${token}`);
    }
  }

  const response = await fetch(`${API_BASE}${path}`, {
    ...rest,
    headers: finalHeaders,
  });

  if (response.status === 204) {
    return undefined as T;
  }

  const data = await response.json().catch(() => null);

  if (!response.ok) {
    if (response.status === 401 && emitUnauthorized) {
      clearStoredToken();
      window.dispatchEvent(new CustomEvent(UNAUTHORIZED_EVENT));
    }
    throw new ApiError(response.status, extractErrorMessage(response.status, data), data);
  }

  return data as T;
}

export const authApi = {
  login: (body: LoginIn) =>
    request<TokenOut>("/auth/login", {
      method: "POST",
      body: JSON.stringify(body),
      emitUnauthorized: false,
    }),
  me: () =>
    request<CaregiverOut>("/auth/me", {
      auth: true,
      emitUnauthorized: false,
    }),
};

export const patientApi = {
  get: () => request<PatientOut>("/patient", { auth: true }),
  set: (body: PatientIn) =>
    request<PatientOut>("/patient", {
      method: "PUT",
      body: JSON.stringify(body),
      auth: true,
    }),
};

export const scheduleApi = {
  today: () => request<OccurrenceOut[]>("/schedule/today"),
  forDay: (dateIso: string) =>
    request<OccurrenceOut[]>(`/schedule?date=${encodeURIComponent(dateIso)}`, {
      auth: true,
    }),
};

export const eventsApi = {
  list: () => request<EventOut[]>("/events", { auth: true }),
  create: (body: EventIn) =>
    request<EventOut>("/events", {
      method: "POST",
      body: JSON.stringify(body),
      auth: true,
    }),
  update: (id: number, body: EventIn) =>
    request<EventOut>(`/events/${id}`, {
      method: "PUT",
      body: JSON.stringify(body),
      auth: true,
    }),
  remove: (id: number) =>
    request<void>(`/events/${id}`, {
      method: "DELETE",
      auth: true,
    }),
};

export const remindersApi = {
  active: () => request<ActiveReminderOut[]>("/reminders/active"),
  ack: (body: AckIn) =>
    request<AckOut>("/reminders/ack", {
      method: "POST",
      body: JSON.stringify(body),
    }),
  confirmations: (dayIso?: string) => {
    const query = dayIso ? `?day=${encodeURIComponent(dayIso)}` : "";
    return request<ConfirmationOut[]>(`/reminders/confirmations${query}`, {
      auth: true,
    });
  },
  sendTest: () =>
    request<TestPushOut>("/reminders/test", {
      method: "POST",
      auth: true,
    }),
};

export const pushApi = {
  vapidPublicKey: () => request<VapidKeyOut>("/push/vapid-public-key"),
  subscribe: (body: PushSubscriptionJSON) =>
    request<SubscriptionOut>("/push/subscribe", {
      method: "POST",
      body: JSON.stringify(body),
      auth: true,
    }),
  unsubscribe: (endpoint: string) =>
    request<void>("/push/subscribe", {
      method: "DELETE",
      body: JSON.stringify({ endpoint }),
    }),
};

export const factsApi = {
  list: () => request<FactOut[]>("/facts", { auth: true }),
  create: (body: FactIn) =>
    request<FactOut>("/facts", {
      method: "POST",
      body: JSON.stringify(body),
      auth: true,
    }),
  update: (id: number, body: FactIn) =>
    request<FactOut>(`/facts/${id}`, {
      method: "PUT",
      body: JSON.stringify(body),
      auth: true,
    }),
  /** Asks the assistant how to say a fact to the patient. Saves nothing. */
  rephrase: (text: string) =>
    request<{ patient_text: string }>("/facts/rephrase", {
      method: "POST",
      body: JSON.stringify({ text }),
      auth: true,
    }),
  deactivate: (id: number) =>
    request<FactOut>(`/facts/${id}/deactivate`, {
      method: "PATCH",
      auth: true,
    }),
};

/** Facts the caregiver chose to show on the patient's screen. Open, like the patient view. */
export const rememberApi = {
  list: () => request<RememberOut[]>("/remember"),
};

export const chatApi = {
  ask: (body: ChatIn) =>
    request<ChatOut>("/chat", {
      method: "POST",
      body: JSON.stringify(body),
      auth: true,
    }),
};

export const peopleApi = {
  list: () => request<PersonOut[]>("/people", { auth: true }),
  create: (body: PersonIn) =>
    request<PersonOut>("/people", {
      method: "POST",
      body: JSON.stringify(body),
      auth: true,
    }),
  remove: (id: number) =>
    request<void>(`/people/${id}`, {
      method: "DELETE",
      auth: true,
    }),
  setLine: (id: number, patient_line: string) =>
    request<PersonOut>(`/people/${id}/line`, {
      method: "PUT",
      body: JSON.stringify({ patient_line }),
      auth: true,
    }),
  removeFace: (id: number) =>
    request<void>(`/people/${id}/face`, {
      method: "DELETE",
      auth: true,
    }),
  createInvite: (id: number) =>
    request<InviteOut>(`/people/${id}/invite`, {
      method: "POST",
      auth: true,
    }),
  deviceLink: () =>
    request<DeviceLinkOut>("/people/device-link", { auth: true }),
};
