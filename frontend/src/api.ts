import { initData } from "./tg";

export type Connection = {
  base_url: string; demo: boolean; site_name: string;
  fullname: string; username: string; status: string; timezone: string;
  notify_new: boolean; notify_failures: boolean; notify_moodle: boolean;
};
export type Conversation = {
  id: number; name: string; last_message: string; last_time: number;
  unread: number; member_ids: number[]; is_group: boolean; has_scheduled: boolean;
};
export type Message = {
  id: number; conversation_id: number; sender_id: number;
  sender_name: string; text: string; time: number; mine: boolean;
};
export type Scheduled = {
  id: number; conversation_id: number; text: string; send_at: number;
  status: "pending" | "sending" | "sent" | "failed_auth" | "failed" | "unknown_result" | "cancelled";
  error_code: string | null; error_message: string | null;
};
export type MemberInfo = {
  id: number; fullname: string; is_online: boolean;
  show_online_status: boolean; last_access: number;
};
export type Notification = {
  id: number; subject: string; message: string;
  time_created: number; read: boolean;
  context_url: string; context_name: string; component: string;
};
export type Course = {
  id: number; fullname: string; shortname: string; category: string;
  summary: string; progress: number | null; enrolled: boolean; url: string;
  pinned?: boolean; hidden?: boolean;
};
export type CourseGrade = {
  course_id: number; course_name: string; grade: string; raw_grade: string;
  rank: number | null; course_url: string; grade_url: string;
};
export type GradeItem = {
  id: number; name: string; item_type: string; module: string;
  grade: string; grade_max: string; percentage: string; feedback: string; url: string;
};
export type CourseModule = {
  id: number; name: string; modname: string; section: string; url: string;
};
export type ModuleId = "courses" | "grades" | "notifications";

export class ApiError extends Error {
  code: string;
  status: number;
  constructor(code: string, message: string, status: number) {
    super(message);
    this.code = code;
    this.status = status;
  }
}

async function call<T>(path: string, init?: RequestInit): Promise<T> {
  const headers: Record<string, string> = { "Content-Type": "application/json" };
  const token = initData();
  if (token) headers["X-Telegram-Init-Data"] = token;
  let res: Response;
  try {
    res = await fetch(`/api${path}`, { ...init, headers: { ...headers, ...(init?.headers as object) } });
  } catch {
    throw new ApiError("offline", "Нет связи с сервером. Проверьте интернет.", 0);
  }
  const text = await res.text();
  let data: unknown = null;
  try { data = text ? JSON.parse(text) : null; } catch { data = null; }
  if (!res.ok) {
    const detail = (data as { detail?: unknown } | null)?.detail;
    if (detail && typeof detail === "object") {
      const d = detail as { code?: string; message?: string };
      throw new ApiError(d.code ?? "error", d.message ?? "Ошибка", res.status);
    }
    throw new ApiError("error", typeof detail === "string" ? detail : `Ошибка ${res.status}`, res.status);
  }
  return data as T;
}

export const api = {
  config: () => call<{ dev_mode: boolean; demo_available: boolean; allowed_hosts: string[]; disabled_modules?: ModuleId[]; user: { id: number; name: string; dev: boolean } }>("/config"),
  session: () => call<{ connected: boolean; connection: Connection | null }>("/session"),
  check: (base_url: string) => call<{ base_url: string; site_name: string; logo_url: string; login_type: number; maintenance: boolean }>("/moodle/check", { method: "POST", body: JSON.stringify({ base_url }) }),
  connect: (body: { base_url?: string; username?: string; password?: string; timezone?: string; demo?: boolean }) =>
    call<{ connection: Connection; warning?: string }>("/moodle/connect", { method: "POST", body: JSON.stringify(body) }),
  disconnect: () => call<{ ok: boolean }>("/moodle/disconnect", { method: "POST" }),
  setSettings: (body: { notify_new?: boolean; notify_failures?: boolean; notify_moodle?: boolean }) =>
    call<{ connection: Connection }>("/profile/settings", { method: "POST", body: JSON.stringify(body) }),
  setTimezone: (timezone: string) => call<{ timezone: string }>("/profile/timezone", { method: "POST", body: JSON.stringify({ timezone }) }),
  conversations: (offset = 0, limit = 30) =>
    call<{ items: Conversation[]; has_more: boolean; unread_total: number }>(`/conversations?offset=${offset}&limit=${limit}`),
  messages: (id: number, offset = 0, limit = 30) =>
    call<{ items: Message[]; has_more: boolean; scheduled: Scheduled[] }>(`/conversations/${id}/messages?offset=${offset}&limit=${limit}`),
  member: (id: number) => call<{ member: MemberInfo | null }>(`/conversations/${id}/member`),
  searchContacts: (q: string, limit = 20) =>
    call<{ items: MemberInfo[]; trace?: string[] }>(`/contacts/search?q=${encodeURIComponent(q)}&limit=${limit}`),
  sendToUser: (id: number, text: string) =>
    call<{ ok: boolean; message_id: number }>(`/contacts/${id}/send`, { method: "POST", body: JSON.stringify({ text }) }),
  send: (id: number, text: string) =>
    call<{ ok: boolean; message_id: number }>(`/conversations/${id}/send`, { method: "POST", body: JSON.stringify({ text }) }),
  scheduled: () => call<{ items: Scheduled[] }>("/scheduled"),
  schedule: (body: { conversation_id: number; text: string; send_at: number }) =>
    call<{ item: Scheduled }>("/scheduled", { method: "POST", body: JSON.stringify(body) }),
  editScheduled: (id: number, body: { text?: string; send_at?: number }) =>
    call<{ item: Scheduled }>(`/scheduled/${id}`, { method: "PATCH", body: JSON.stringify(body) }),
  cancelScheduled: (id: number) => call<{ ok: boolean }>(`/scheduled/${id}`, { method: "DELETE" }),
  retryScheduled: (id: number) => call<{ item: Scheduled }>(`/scheduled/${id}/retry`, { method: "POST", body: "{}" }),
  resolveScheduled: (id: number) => call<{ ok: boolean }>(`/scheduled/${id}/resolve`, { method: "POST" }),
  notifications: (limit = 30, offset = 0) =>
    call<{ items: Notification[]; unread: number }>(`/notifications?limit=${limit}&offset=${offset}`),
  readNotification: (id: number) => call<{ ok: boolean }>(`/notifications/${id}/read`, { method: "POST" }),
  readAllNotifications: () => call<{ ok: boolean }>("/notifications/read-all", { method: "POST" }),
  hideNotification: (id: number) => call<{ ok: boolean }>(`/notifications/${id}`, { method: "DELETE" }),
  courses: () => call<{ items: Course[] }>("/courses"),
  searchCourses: (q: string, limit = 20) =>
    call<{ items: Course[] }>(`/courses/search?q=${encodeURIComponent(q)}&limit=${limit}`),
  enrolCourse: (id: number, password = "") =>
    call<{ ok: boolean }>(`/courses/${id}/enrol`, { method: "POST", body: JSON.stringify({ password }) }),
  unenrolCourse: (id: number) => call<{ ok: boolean }>(`/courses/${id}/unenrol`, { method: "POST" }),
  pinCourse: (id: number) => call<{ ok: boolean }>(`/courses/${id}/pin`, { method: "POST" }),
  unpinCourse: (id: number) => call<{ ok: boolean }>(`/courses/${id}/pin`, { method: "DELETE" }),
  hideCourse: (id: number) => call<{ ok: boolean }>(`/courses/${id}/hide`, { method: "POST" }),
  unhideCourse: (id: number) => call<{ ok: boolean }>(`/courses/${id}/hide`, { method: "DELETE" }),
  grades: () => call<{ items: CourseGrade[] }>("/grades"),
  courseGrades: (id: number) => call<{ items: GradeItem[] }>(`/courses/${id}/grades`),
  courseContents: (id: number, refresh = false) =>
    call<{ items: CourseModule[]; cached: boolean }>(`/courses/${id}/contents${refresh ? "?refresh=true" : ""}`),
};

export function fmtTime(epoch: number, tz: string, withDate = false): string {
  if (!epoch) return "";
  const d = new Date(epoch * 1000);
  const now = new Date();
  const yearFmt = new Intl.DateTimeFormat("ru-RU", { year: "numeric", timeZone: tz });
  const sameYear = yearFmt.format(d) === yearFmt.format(now);
  const time = new Intl.DateTimeFormat("ru-RU", { hour: "2-digit", minute: "2-digit", timeZone: tz }).format(d);
  if (!withDate) {
    const sameDay = new Intl.DateTimeFormat("ru-RU", { dateStyle: "short", timeZone: tz }).format(d) ===
      new Intl.DateTimeFormat("ru-RU", { dateStyle: "short", timeZone: tz }).format(now);
    if (sameDay) return time;
    const opts: Intl.DateTimeFormatOptions = { day: "numeric", month: "short", timeZone: tz };
    if (!sameYear) opts.year = "numeric";
    return new Intl.DateTimeFormat("ru-RU", opts).format(d);
  }
  const opts: Intl.DateTimeFormatOptions = { day: "numeric", month: "long", hour: "2-digit", minute: "2-digit", timeZone: tz };
  if (!sameYear) opts.year = "numeric";
  return new Intl.DateTimeFormat("ru-RU", opts).format(d);
}

const DRAFT_PREFIX = "cp_draft_";

export function loadDraft(convId: number): string {
  try { return localStorage.getItem(`${DRAFT_PREFIX}${convId}`) ?? ""; } catch { return ""; }
}

export function saveDraft(convId: number, text: string): void {
  try {
    const key = `${DRAFT_PREFIX}${convId}`;
    if (text.trim()) localStorage.setItem(key, text);
    else localStorage.removeItem(key);
  } catch { /* private mode */ }
}

/**
 * «Последний вход: 27 ноября, 12:08» в часовом поясе пользователя.
 * Год добавляется, только если вход был не в текущем году: иначе строка
 * «27 ноября» для старого визита читается как «в этом году».
 */
export function fmtLastAccess(epoch: number, tz: string): string {
  if (!epoch) return "";
  const d = new Date(epoch * 1000);
  const yearFmt = new Intl.DateTimeFormat("ru-RU", { year: "numeric", timeZone: tz });
  const sameYear = yearFmt.format(d) === yearFmt.format(new Date());
  const opts: Intl.DateTimeFormatOptions = {
    day: "numeric", month: "long", hour: "2-digit", minute: "2-digit", timeZone: tz,
  };
  if (!sameYear) opts.year = "numeric";
  return `Последний вход: ${new Intl.DateTimeFormat("ru-RU", opts).format(d)}`;
}

export function localTimezone(): string {
  try { return Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC"; } catch { return "UTC"; }
}

export function tzLabel(tz: string): string {
  try {
    const now = new Date();
    const parts = new Intl.DateTimeFormat("ru-RU", { timeZone: tz, timeZoneName: "shortOffset" }).formatToParts(now);
    const off = parts.find((p) => p.type === "timeZoneName")?.value ?? "";
    return `${tz.replace(/_/g, " ")} · ${off}`;
  } catch { return tz; }
}

/** datetime-local value → UTC epoch seconds, учитывая часовой пояс пользователя. */
export function localInputToUtc(value: string, _tz: string): number | null {
  const m = /^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2})/.exec(value);
  if (!m) return null;
  const [, y, mo, d, h, mi] = m.map(Number);
  return Math.floor(new Date(y, mo - 1, d, h, mi).getTime() / 1000);
}

export function utcToLocalInput(epoch: number): string {
  const d = new Date(epoch * 1000);
  const p = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}T${p(d.getHours())}:${p(d.getMinutes())}`;
}
