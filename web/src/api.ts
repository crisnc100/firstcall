// The one way the pages talk to the server: same-origin JSON under /api, the CSRF token on
// every write, and the server's clock read from each answer's Date header.

export interface Team {
  id: string;
  slug: string;
  name: string;
  my_role?: string | null;
}

export interface Lead {
  id: string;
  state: string;
  team: Team | null;
  owner: { id: string; name: string } | null;
  name: string | null;
  phone: string | null;
  email: string | null;
  item: string | null;
  arrival_at: string;
  pool_since: string | null;
  owned_since: string | null;
  claimed_at: string | null;
  claim_minutes: number | null;
  claim_business_minutes: number | null;
  possible_duplicates: string[];
  flags: unknown[];
  actions: string[];
  /** Notes, contacts, outcomes, reopen and delete this viewer may use on the lead. */
  work: string[];
  first_contact_at: string | null;
  first_contact_minutes: number | null;
  first_contact_business_minutes: number | null;
  /** Absent for a viewer who may not read the lead's notes; null when none is open. */
  followup?: Followup | null;
  wait_business_minutes: number | null;
  thresholds: { late: number; very_late: number } | null;
}

export interface MessageRow {
  id: string;
  received_at: string;
  source_time: string | null;
  source: string;
  status: string;
  reason: string | null;
  category: string | null;
  name: string | null;
  phone: string | null;
  email: string | null;
  item: string | null;
  text?: string;
  model_unavailable?: string | null;
}

export interface Followup {
  id: string;
  due_on: string;
  step: string;
  next_step: string;
  overdue: boolean;
}

export interface Suggestion {
  id: string;
  kind: string;
  quote: string;
  state: "open" | "confirmed" | "dismissed" | "already_logged";
}

export interface Note {
  id: string;
  text: string;
  author: string | null;
  created_at: string;
  source: "typed" | "voice";
  read_state: "transcribing" | "pending" | "read" | "needs_model" | "failed";
  read_reason: string | null;
  clean_note: string | null;
  suggestions: Suggestion[];
}

export interface ContactRow {
  id: string;
  note_id: string;
  kind: string;
  made_by: string | null;
  source: string;
  at: string;
}

export interface Profile {
  budget_text: string | null;
  budget_min: number | null;
  budget_max: number | null;
  authority: string;
  authority_others: string | null;
  need: string | null;
  timeline_text: string | null;
  timeline_month: string | null;
  notes: string | null;
  person_fields: string[];
}

export interface OutcomeRow {
  outcome: string;
  reason: string | null;
  reason_text: string | null;
  competitor: string | null;
  by: string | null;
  at: string;
}

export interface LeadDetail extends Lead {
  /** These four are absent for a viewer who may not read the lead's notes (a monitor). */
  notes?: Note[];
  contacts?: ContactRow[];
  profile?: Profile | null;
  outcomes?: OutcomeRow[];
  messages: MessageRow[];
  events: { seq: number; type: string; at: string; payload: Record<string, unknown> }[];
  people: Record<string, string>;
}

export interface User {
  id: string;
  email: string;
  name: string;
  roles: string[];
  active: boolean;
  teams: Record<string, string>;
}

export interface Session {
  user: User;
  csrf: string;
  demo_timing: boolean;
}

/** The words a demo uses for what is sold, several of them, and the person writing in. */
export interface Vocabulary {
  item: string;
  items: string;
  person: string;
}

export interface Sandbox {
  /** The industry pack the demo was seeded from, and its company and words. */
  industry: string;
  company: string;
  vocabulary: Vocabulary;
  /** The team whose salesperson the demo starts as. */
  first_team: { slug: string; name: string };
  cast: User[];
  viewer: User;
  expires_at: string;
  listings: { name: string; team: string }[];
}

/** A message the demo's visitor sent, with what the pipeline did with it. */
export interface TrailRow {
  id: string;
  received_at: string;
  status: string;
  reason: string | null;
  category: string | null;
  /** null while the message waits to be read. */
  read_by: "model" | "recording" | "rules" | null;
  model_unavailable: string | null;
  /** True when the selected person may not see the lead or tray it went to; the fields are then empty. */
  hidden: boolean;
  fields: { name: string | null; phone: string | null; email: string | null; item: string | null };
  team: { id: string; name: string } | null;
  lead_id: string | null;
}

export interface CrmRecord {
  lead_id: string;
  contact: { name: string | null; email: string | null; phone: string | null };
  deal: { stage: string; listing: string | null; team: string | null; owner: string | null; created_at: string };
  activities: { type: string; at: string; by?: string; [detail: string]: unknown }[];
}

/** The visitor's own demo in numbers, counted across the whole demo whoever is selected. */
export interface Scorecard {
  leads: number;
  claim_median_minutes: number | null;
  /** Leads that reached a team, and how many of those still wait in a pool. */
  in_team: number;
  without_owner: number;
  unassigned_waiting: number;
  escalations: number;
  /** First claims only. On time means before the lead's team would show it as Late. */
  claims: {
    count: number;
    fastest_minutes: number | null;
    on_time: number;
    late: number;
    very_late: number;
  };
}

export const beta = document.documentElement.hasAttribute("data-beta");
export const MODEL_LIMIT = "Model limit reached. Try again tomorrow.";
let demo: Sandbox | null = null;

export function sandbox(): Sandbox | null {
  return demo;
}

export class ApiError extends Error {
  constructor(
    readonly status: number,
    readonly detail: string,
  ) {
    super(detail);
  }
}

let csrf = "";
let skewMs = 0;
let current: Session | null = null;
let onSessionChanged: ((fresh: Session | null) => void) | null = null;

export function serverNow(): number {
  return Date.now() + skewMs;
}

export function whenSessionChanged(handler: (fresh: Session | null) => void): void {
  onSessionChanged = handler;
}

export function session(): Session | null {
  return current;
}

function readClock(response: Response): void {
  const header = response.headers.get("Date");
  const at = header ? Date.parse(header) : Number.NaN;
  if (!Number.isNaN(at)) skewMs = at - Date.now();
}

/** A Blob (a voice memo) goes as the raw body, and fetch sends its own type as the
 * Content-Type; anything else goes as JSON. */
async function send(method: string, path: string, body?: unknown, demoId?: string): Promise<Response> {
  const headers: Record<string, string> = {};
  const raw = body instanceof Blob;
  if (body !== undefined && !raw) headers["Content-Type"] = "application/json";
  if (method !== "GET") headers["X-CSRF-Token"] = csrf;
  // The two writes that act on the cookie's whole demo name the demo they were made for, so a
  // tab left open on a replaced demo is refused instead of deleting or filling the new one.
  // A caller that picked its body earlier passes that demo, since the current one may have
  // been replaced since. The expiry goes as the status gave it: a Date would drop its
  // microseconds.
  const loaded = demoId ?? demo?.expires_at;
  if (loaded && ((method === "DELETE" && path === "/sandbox") || (method === "POST" && path === "/sandbox/intake"))) {
    headers["X-Firstcall-Demo"] = loaded;
  }
  const response = await fetch(`/api${path}`, {
    method,
    headers,
    credentials: "same-origin",
    body: body === undefined ? undefined : raw ? body : JSON.stringify(body),
  });
  readClock(response);
  return response;
}

async function detail(response: Response): Promise<string> {
  try {
    const data = (await response.json()) as { detail?: unknown };
    return typeof data.detail === "string" ? data.detail : response.statusText;
  } catch {
    return response.statusText;
  }
}

/** `demoId` names the demo a sandbox write was made for (its expires_at, as given); without
 * it the demo loaded now is used. */
export async function api<T>(method: string, path: string, body?: unknown, demoId?: string): Promise<T> {
  let response = await send(method, path, body, demoId);
  if (!beta && response.status === 403 && method !== "GET") {
    // The token may have rotated (a new sign-in in another tab); fetch it and try once more.
    if (await loadSession()) response = await send(method, path, body, demoId);
  }
  if (beta && response.status === 404 && current && !path.startsWith("/sandbox")) {
    const previous = current.user.id;
    const fresh = await loadSession().catch(() => undefined);
    if (fresh !== undefined && fresh?.user.id !== previous) onSessionChanged?.(fresh);
  }
  // 412 only ever means the demo this page loaded was replaced; 409 stays a lost claim race.
  if (beta && response.status === 412 && path.startsWith("/sandbox")) {
    const fresh = await loadSession().catch(() => undefined);
    if (fresh !== undefined) onSessionChanged?.(fresh);
  }
  if (response.status === 401 && path !== "/session") {
    current = null;
    onSessionChanged?.(null);
  }
  if (!response.ok) throw new ApiError(response.status, await detail(response));
  if (response.status === 204) return undefined as T;
  return (await response.json()) as T;
}

export async function loadSession(): Promise<Session | null> {
  if (beta) {
    const response = await send("GET", "/sandbox");
    if (!response.ok && response.status !== 404) throw new ApiError(response.status, await detail(response));
    demo = response.ok ? (await response.json()) as Sandbox : null;
    current = demo ? { user: demo.viewer, csrf: "", demo_timing: true } : null;
    return current;
  }
  const response = await send("GET", "/session");
  if (!response.ok) {
    current = null;
    return null;
  }
  current = (await response.json()) as Session;
  csrf = current.csrf;
  return current;
}

export async function signIn(email: string, password: string): Promise<Session> {
  const fresh = await send("GET", "/csrf");
  csrf = ((await fresh.json()) as { csrf: string }).csrf;
  const response = await send("POST", "/session", { email, password });
  if (!response.ok) throw new ApiError(response.status, await detail(response));
  current = (await response.json()) as Session;
  csrf = current.csrf;
  return current;
}

/** Ends the session on the server. Throws when the server did not confirm, and then the
 * session stays: the cookie may still work, so the page must not act signed out. */
export async function signOut(): Promise<void> {
  try {
    await api("DELETE", "/session");
  } catch (error) {
    // 401: the server already has no session for this cookie, which is the goal.
    if (!(error instanceof ApiError && error.status === 401)) throw error;
  }
  current = null;
}
