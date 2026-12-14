export type Metric = {
  id: string;
  label: string;
  value: number | null;
  /** Same metric the week before, for the change shown under the value. */
  previous: number | null;
  unit: string;
  decimals: number;
  /** Which direction counts as progress; null when neither does. */
  goodWhen: "up" | "down" | null;
};
export type Section = { title: string; metrics: Metric[] };
export type Point = { label: string; value: number | null };

export type Goal = {
  start: number;
  target: number;
  weight: number | null;
  /** Date of that weigh-in, YYYY-MM-DD. */
  date: string | null;
  progress: number | null;
  toGo: number | null;
};

export type Coach = { label: string; facts: string[]; recommendations: string[] };

/** Fields every page response carries about weeks (see api/weeks.py). */
export type WeekFields = {
  weeks: { value: string; label: string }[];
  week: string;
  currentWeek: string;
  hasData: boolean;
  latestWeekWithData: string | null;
};

export type Dashboard = WeekFields & {
  user: string;
  goal: Goal;
  coach: Coach | null;
  sections: Section[];
  charts: { weight: Point[]; rideKm: Point[]; calories: Point[]; calorieTarget: [number, number] };
};

export type DatedPoint = { date: string; value: number | null };

export type Series = { id: string; title: string; unit: string; decimals: number; points: DatedPoint[] };

/** A page with week cards and daily trend charts (see api/history.py). */
export type TrendPage = WeekFields & {
  metrics: Metric[];
  series: Series[];
  /** Optional measurements no source has recorded yet. */
  missing: string[];
};

export type Body = TrendPage & { target: number; weeklyWeight: DatedPoint[] };

export type Recovery = TrendPage & {
  sources: { name: string; days: number }[];
  /** The week's warmest night when its skin temperature ran 0.5 °C or more above the usual. */
  temperatureWarning: { date: string; value: number } | null;
};

export type Activity = {
  id: string;
  /** Local time, YYYY-MM-DDTHH:MM. */
  start: string;
  type: string;
  name: string | null;
  distanceKm: number | null;
  movingMin: number | null;
  elevationM: number | null;
  calories: number | null;
  heartrate: number | null;
  speedKmh: number | null;
  watts: number | null;
  sufferScore: number | null;
};

export type Cardio = WeekFields & {
  metrics: Metric[];
  /** hideWhenEmpty: a running chart, left out when the chosen range has no runs. */
  weekly: { id: string; title: string; unit: string; hideWhenEmpty: boolean; points: DatedPoint[] }[];
  activities: Activity[];
  weightVsRides: { date: string; weight: number; speed: number | null; watts: number | null }[];
};

export type PlannedRide = { date: string; durationMin: number; notes: string | null };
export type PlannedRides = { longRideMinutes: number; rides: PlannedRide[] };

export type NutritionDay = {
  date: string;
  longRide: boolean;
  /** Calorie band for that day: higher on long-ride days. */
  target: [number, number];
  calories: number | null;
  protein: number | null;
  carbs: number | null;
  fat: number | null;
  fiber: number | null;
};

export type Nutrition = TrendPage & {
  targets: { calories: [number, number]; longRideCalories: [number, number]; protein: number; longRideMinutes: number };
  days: NutritionDay[];
};

export type GymSession = {
  key: string;
  date: string;
  title: string;
  source: string;
  volume: number | null;
  workingSets: number | null;
  calories: number | null;
  exercises: {
    name: string;
    muscleGroup: string | null;
    /** One label per set ("8 × 135 lb"), in order. */
    sets: string[];
    workingSets: number | null;
    topWeight: number | null;
    volume: number | null;
    /** Rows that can be deleted: manual entries only. */
    ids: number[];
  }[];
};

export type Gym = WeekFields & {
  metrics: Metric[];
  sessions: GymSession[];
  muscleGroups: { name: string; volume: number }[];
  weekly: { id: string; title: string; unit: string; points: DatedPoint[] }[];
  progress: { exercise: string; points: DatedPoint[] }[];
  options: { muscleGroups: string[]; workoutTypes: string[] };
};

export type GymEntry = {
  date: string;
  workoutType: string;
  muscleGroup: string;
  exercise: string;
  sets: number;
  reps: number;
  weightLb: number;
  calories: number | null;
  notes: string;
};

export type OverviewChart = {
  section: string;
  id: string;
  title: string;
  unit: string;
  decimals: number;
  /** "line" for weekly averages, "bars" for weekly totals. */
  kind: "line" | "bars";
  goodWhen: "up" | "down" | null;
  points: DatedPoint[];
  goal?: number;
  band?: [number, number];
};

export type Overview = { currentWeek: string; firstWeek: string | null; charts: OverviewChart[] };

export type SyncRun = {
  status: "running" | "ok" | "error";
  trigger: string;
  rows: number | null;
  error: string | null;
  /** ISO times in UTC. */
  startedAt: string;
  finishedAt: string | null;
  lastSuccessAt: string | null;
};

export type ServiceSettings = {
  id: string;
  name: string;
  connect: "key" | "oauth";
  keyLabel: string | null;
  keyHelp: string | null;
  connected: boolean;
  /** False when the server lacks the app credentials to sign in with this service. */
  available: boolean;
  /** "paste": signing in ends on a localhost address to paste back (see STRAVA_CONNECT). */
  connectMode: "redirect" | "paste";
  /** False when the credentials come from the server's .env rather than the app. */
  removable: boolean;
  latestData: string | null;
  lastRun: SyncRun | null;
};

export type Settings = {
  services: ServiceSettings[];
  appleHealth: { latestData: string | null; tokens: { label: string | null; createdAt: string; lastUsedAt: string | null }[] };
};

/** The session is missing or expired: the app shows the sign-in screen. */
export class SignInRequired extends Error {}

/** A request the server rejected, with its message ("detail") when it sent one. */
export class ApiError extends Error {
  constructor(
    readonly status: number,
    message: string,
  ) {
    super(message);
  }
}

// Listeners told when any request comes back 401, so an expired session signs the app out.
const signedOutListeners = new Set<() => void>();
export function onSignedOut(listener: () => void): () => void {
  signedOutListeners.add(listener);
  return () => signedOutListeners.delete(listener);
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  // The session lives in an HttpOnly cookie on this origin; the browser sends it by itself.
  const response = await fetch(path, { credentials: "same-origin", ...init });
  if (response.status === 401) {
    signedOutListeners.forEach((listener) => listener());
    throw new SignInRequired();
  }
  if (!response.ok) {
    const body = await response.json().catch(() => null);
    const detail = typeof body?.detail === "string" ? body.detail : `Request failed (${response.status})`;
    throw new ApiError(response.status, detail);
  }
  return (response.status === 204 ? undefined : await response.json()) as T;
}

export type Me = { username: string };

/** The signed-in user, or null when there is no valid session. */
export async function fetchMe(): Promise<Me | null> {
  const response = await fetch("/api/me", { credentials: "same-origin" });
  if (response.status === 401) return null;
  if (!response.ok) throw new ApiError(response.status, `Request failed (${response.status})`);
  return response.json();
}

export async function signIn(username: string, password: string): Promise<Me> {
  const response = await fetch("/api/auth/login", {
    method: "POST",
    credentials: "same-origin",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ username, password }),
  });
  const body = await response.json().catch(() => null);
  if (!response.ok) {
    const detail = typeof body?.detail === "string" ? body.detail : "Could not sign in. Try again.";
    throw new ApiError(response.status, detail);
  }
  return body as Me;
}

export function signOut(): Promise<void> {
  return request<void>("/api/auth/logout", { method: "POST" });
}

export function fetchDashboard(week?: string): Promise<Dashboard> {
  const query = week ? `?week=${encodeURIComponent(week)}` : "";
  return request<Dashboard>(`/api/dashboard${query}`);
}

export function fetchBody(week?: string): Promise<Body> {
  const query = week ? `?week=${encodeURIComponent(week)}` : "";
  return request<Body>(`/api/body${query}`);
}

export function fetchRecovery(week?: string): Promise<Recovery> {
  const query = week ? `?week=${encodeURIComponent(week)}` : "";
  return request<Recovery>(`/api/recovery${query}`);
}

export function fetchCardio(week?: string): Promise<Cardio> {
  const query = week ? `?week=${encodeURIComponent(week)}` : "";
  return request<Cardio>(`/api/cardio${query}`);
}

export function fetchPlannedRides(): Promise<PlannedRides> {
  return request<PlannedRides>("/api/planned-rides");
}

/** Saves the ride planned for a day (replacing any other that day); returns the upcoming rides. */
export function savePlannedRide(date: string, durationMin: number, notes: string): Promise<PlannedRides> {
  return request<PlannedRides>(`/api/planned-rides/${date}`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ durationMin, notes }),
  });
}

export function deletePlannedRide(date: string): Promise<PlannedRides> {
  return request<PlannedRides>(`/api/planned-rides/${date}`, { method: "DELETE" });
}

export function fetchNutrition(week?: string): Promise<Nutrition> {
  const query = week ? `?week=${encodeURIComponent(week)}` : "";
  return request<Nutrition>(`/api/nutrition${query}`);
}

export function fetchGym(week?: string): Promise<Gym> {
  const query = week ? `?week=${encodeURIComponent(week)}` : "";
  return request<Gym>(`/api/gym${query}`);
}

/** Adds an exercise entered by hand; returns its id and the week (a Monday) it falls in. */
export function addGymEntry(entry: GymEntry): Promise<{ id: number; week: string }> {
  return request(`/api/gym/entries`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(entry) });
}

export function deleteGymEntry(id: number): Promise<void> {
  return request<void>(`/api/gym/entries/${id}`, { method: "DELETE" });
}

export function fetchOverview(): Promise<Overview> {
  return request<Overview>("/api/overview");
}

export function fetchSettings(): Promise<Settings> {
  return request<Settings>("/api/settings");
}

export function saveServiceKey(service: string, value: string): Promise<Settings> {
  return request<Settings>(`/api/settings/${service}/key`, { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ value }) });
}

export function disconnectService(service: string): Promise<Settings> {
  return request<Settings>(`/api/settings/${service}/key`, { method: "DELETE" });
}

/** Starts a sync in the background; poll fetchSettings() to see how it ends. */
export function syncService(service: string): Promise<Settings> {
  return request<Settings>(`/api/settings/${service}/sync`, { method: "POST" });
}

/** Finishes a Strava sign-in in paste mode with the localhost address the browser ended on. */
export function finishStravaPaste(url: string): Promise<{ connected: string }> {
  return request(`/api/integrations/strava/paste`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ url }) });
}

export type ImportKind = "apple_health" | "garmin" | "ultrahuman" | "gym";

/** Imports an export file (CSV or JSON) for the signed-in user; returns the rows saved. */
export function importFile(kind: ImportKind, file: File): Promise<{ rows: number }> {
  return request(`/api/settings/import/${kind}?filename=${encodeURIComponent(file.name)}`, {
    method: "POST",
    headers: { "Content-Type": "application/octet-stream" },
    body: file,
  });
}

/** A new Apple Health token for Health Auto Export (the old one stops working); the only time it is shown. */
export function createShortcutToken(): Promise<{ token: string }> {
  return request<{ token: string }>("/api/settings/apple-health/token", { method: "POST" });
}

export function revokeShortcutToken(): Promise<void> {
  return request<void>("/api/settings/apple-health/token", { method: "DELETE" });
}

export function formatNumber(value: number, decimals: number): string {
  // A value that rounds to zero prints "0.0", not "-0.0".
  if (Math.abs(value) < 0.5 * 10 ** -decimals) value = 0;
  return value.toLocaleString("en-US", { minimumFractionDigits: decimals, maximumFractionDigits: decimals });
}
