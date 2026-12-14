import { Check, CircleAlert, Copy, FileUp, KeyRound, Link2, LoaderCircle, RefreshCw, Smartphone, X } from "lucide-react";
import { type FormEvent, useCallback, useEffect, useState } from "react";
import {
  ApiError,
  type ServiceSettings,
  type Settings as SettingsData,
  SignInRequired,
  createShortcutToken,
  disconnectService,
  type ImportKind,
  fetchSettings,
  finishStravaPaste,
  importFile,
  revokeShortcutToken,
  saveServiceKey,
  syncService,
} from "../api";
import { CardsSkeleton, Notice } from "../components";
import { PageBody, PageHeader } from "../layout";

const sectionTitle = "mb-2.5 text-xs font-semibold tracking-wider text-muted uppercase";
const card = "rounded-2xl border border-line bg-surface p-4 shadow-sm";
const button =
  "inline-flex items-center justify-center gap-1.5 rounded-xl px-3.5 py-2 text-sm font-semibold disabled:opacity-50 focus-visible:ring-2 focus-visible:ring-accent focus-visible:outline-none";
const primary = `${button} bg-accent text-on-accent hover:opacity-90`;
const secondary = `${button} border border-line bg-surface text-ink hover:bg-bg`;
const quiet = `${button} text-muted hover:text-danger`;

const NAMES: Record<string, string> = { strava: "Strava", fatsecret: "FatSecret" };

/** The result of signing in with a service, which comes back as ?connected= or ?error=. */
function takeReturnMessage(): { ok: boolean; text: string } | null {
  const params = new URLSearchParams(window.location.search);
  const connected = params.get("connected");
  const error = params.get("error");
  if (!connected && !error) return null;
  // Drop it from the address so a reload does not show it again.
  window.history.replaceState(window.history.state, "", window.location.pathname);
  return connected ? { ok: true, text: `${NAMES[connected] ?? connected} is connected. Tap Sync now to bring in your data.` } : { ok: false, text: error! };
}

function message(e: unknown, fallback: string): string | null {
  if (e instanceof SignInRequired) return null;
  return e instanceof ApiError ? e.message : fallback;
}

export default function Settings() {
  const [data, setData] = useState<SettingsData | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [returned, setReturned] = useState(takeReturnMessage);

  const load = useCallback(
    () =>
      fetchSettings()
        .then((d) => {
          setData(d);
          setError(null);
        })
        .catch((e) => setError(message(e, "Could not load settings."))),
    [],
  );

  useEffect(() => {
    load();
  }, [load]);

  // While a sync runs in the background, check on it every few seconds.
  const running = data?.services.some((s) => s.lastRun?.status === "running");
  useEffect(() => {
    if (!running) return;
    const timer = setInterval(load, 2500);
    return () => clearInterval(timer);
  }, [running, load]);

  return (
    <>
      <PageHeader title="Settings" subtitle="Connections, syncing and Apple Health" />
      <PageBody>
        {error && !data ? (
          <Notice title="Could not load settings">{error}</Notice>
        ) : !data ? (
          <CardsSkeleton count={4} />
        ) : (
          <div className="mx-auto max-w-3xl space-y-6">
            {returned && (
              <div
                role="status"
                className={`flex items-start gap-2 rounded-2xl border p-3 text-sm ${returned.ok ? "border-accent/30 bg-accent-soft" : "border-danger/30 bg-danger-soft text-danger"}`}
              >
                {returned.ok ? <Check className="mt-0.5 size-4 shrink-0 text-good" /> : <CircleAlert className="mt-0.5 size-4 shrink-0" />}
                <span className="flex-1">{returned.text}</span>
                <button type="button" onClick={() => setReturned(null)} className="text-muted hover:text-ink" title="Dismiss">
                  <X className="size-4" />
                  <span className="sr-only">Dismiss</span>
                </button>
              </div>
            )}
            <section>
              <h2 className={sectionTitle}>Connections</h2>
              <div className="space-y-3">
                {data.services.map((s) => (
                  <ServiceCard key={s.id} service={s} onChange={setData} />
                ))}
              </div>
            </section>
            <ShortcutCard settings={data} onChange={load} />
            <ImportCard onImported={load} />
          </div>
        )}
      </PageBody>
    </>
  );
}

/** "Sep 6" for a day, or "5 min ago" / "Nov 25, 9:41 AM" for a UTC timestamp. */
function when(iso: string): string {
  if (/^\d{4}-\d{2}-\d{2}$/.test(iso)) return new Date(`${iso}T12:00:00`).toLocaleDateString("en-US", { month: "short", day: "numeric", year: "numeric" });
  const date = new Date(iso);
  const minutes = Math.round((Date.now() - date.getTime()) / 60_000);
  if (minutes < 1) return "just now";
  if (minutes < 60) return `${minutes} min ago`;
  if (minutes < 24 * 60) return `${Math.round(minutes / 60)} h ago`;
  return date.toLocaleString("en-US", { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" });
}

function ServiceCard({ service: s, onChange }: { service: ServiceSettings; onChange: (d: SettingsData) => void }) {
  const [key, setKey] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  // Paste mode: Strava was opened in another tab and its localhost address is pasted here.
  const [pasting, setPasting] = useState(false);
  const [address, setAddress] = useState("");
  const pasteMode = s.connectMode === "paste";
  const run = s.lastRun;
  const syncing = run?.status === "running";

  const act = async (action: () => Promise<SettingsData>, fallback: string) => {
    setBusy(true);
    setError(null);
    try {
      onChange(await action());
      return true;
    } catch (e) {
      setError(message(e, fallback));
      return false;
    } finally {
      setBusy(false);
    }
  };

  const save = async (event: FormEvent) => {
    event.preventDefault();
    if (await act(() => saveServiceKey(s.id, key), "Could not save the key.")) setKey("");
  };

  const finishPaste = async (event: FormEvent) => {
    event.preventDefault();
    const done = await act(async () => {
      await finishStravaPaste(address);
      return fetchSettings();
    }, "Could not finish connecting.");
    if (done) {
      setPasting(false);
      setAddress("");
    }
  };

  // In paste mode the sign-in opens in a new tab, since it ends on a page that does not load.
  const connectLink = (label: React.ReactNode, className: string) => (
    <a
      href={`/api/integrations/${s.id}/connect`}
      className={className}
      {...(pasteMode ? { target: "_blank", rel: "noopener", onClick: () => setPasting(true) } : {})}
    >
      {label}
    </a>
  );

  const disconnect = () => {
    if (window.confirm(`Disconnect ${s.name}? Data already synced stays.`)) act(() => disconnectService(s.id), "Could not disconnect.");
  };

  return (
    <article className={card}>
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
        <h3 className="font-semibold">{s.name}</h3>
        <span
          className={`rounded-full px-2 py-0.5 text-[11px] font-semibold ${s.connected ? "bg-accent-soft text-accent" : "bg-line/60 text-muted"}`}
        >
          {s.connected ? "Connected" : "Not connected"}
        </span>
        <span className="ml-auto text-xs text-muted">{s.latestData ? `Data through ${when(s.latestData)}` : "No data yet"}</span>
      </div>

      {run && (
        <p className={`mt-2 flex items-start gap-1.5 text-sm ${run.status === "error" ? "text-danger" : "text-muted"}`}>
          {syncing ? (
            <>
              <LoaderCircle className="mt-0.5 size-4 shrink-0 animate-spin" /> Syncing…
            </>
          ) : run.status === "ok" ? (
            <>
              <Check className="mt-0.5 size-4 shrink-0 text-good" />
              {run.trigger === "scheduled" ? "Synced automatically" : "Synced"} {when(run.finishedAt ?? run.startedAt)} · {run.rows ?? 0}{" "}
              {run.rows === 1 ? "row" : "rows"} updated
            </>
          ) : (
            <>
              <CircleAlert className="mt-0.5 size-4 shrink-0" />
              <span>
                Last {run.trigger === "scheduled" ? "automatic " : ""}sync failed {when(run.finishedAt ?? run.startedAt)}: {run.error}
                {run.lastSuccessAt && <span className="text-muted"> Last good sync {when(run.lastSuccessAt)}.</span>}
              </span>
            </>
          )}
        </p>
      )}

      {s.connect === "key" && !s.connected && (
        <form onSubmit={save} className="mt-3">
          <label className="text-xs font-medium text-muted">
            {s.keyLabel}
            <div className="mt-1 flex gap-2">
              <input
                type="password"
                autoComplete="off"
                required
                maxLength={500}
                value={key}
                onChange={(e) => setKey(e.target.value)}
                className="min-w-0 flex-1 rounded-xl border border-line bg-bg px-3 py-2 text-sm text-ink outline-none focus-visible:ring-2 focus-visible:ring-accent"
              />
              <button type="submit" disabled={busy} className={primary}>
                <KeyRound className="size-4" /> Save
              </button>
            </div>
          </label>
          {s.keyHelp && <p className="mt-1 text-xs text-muted">{s.keyHelp}</p>}
        </form>
      )}

      {s.connect === "oauth" && !s.connected && (
        <div className="mt-3">
          {s.available ? (
            // A plain link: the browser leaves for the service's sign-in page and comes back here.
            connectLink(
              <>
                <Link2 className="size-4" /> Connect {s.name}
              </>,
              primary,
            )
          ) : (
            <p className="text-xs text-muted">Not set up on the server: its app keys are missing from .env.</p>
          )}
        </div>
      )}

      {pasting && (
        <form onSubmit={finishPaste} className="mt-3 rounded-xl border border-accent/30 bg-accent-soft p-3">
          <p className="text-sm">
            Authorize in the tab that opened. It then shows a page that does not load: copy its whole address (it starts with
            http://localhost) and paste it here.
          </p>
          <div className="mt-2 flex gap-2">
            <input
              type="url"
              required
              autoComplete="off"
              placeholder="http://localhost/strava-connected?state=…"
              value={address}
              onChange={(e) => setAddress(e.target.value)}
              className="min-w-0 flex-1 rounded-xl border border-line bg-bg px-3 py-2 text-sm text-ink outline-none focus-visible:ring-2 focus-visible:ring-accent"
            />
            <button type="submit" disabled={busy} className={primary}>
              {busy ? <LoaderCircle className="size-4 animate-spin" /> : <Check className="size-4" />} Finish
            </button>
          </div>
          <button type="button" onClick={() => setPasting(false)} className="mt-2 text-xs text-muted hover:text-ink">
            Cancel
          </button>
        </form>
      )}

      {error && <p className="mt-2 text-sm text-danger">{error}</p>}

      {s.connected && (
        <div className="mt-3 flex flex-wrap items-center gap-2">
          <button type="button" disabled={busy || syncing} onClick={() => act(() => syncService(s.id), "Could not start the sync.")} className={primary}>
            <RefreshCw className={`size-4 ${syncing ? "animate-spin" : ""}`} /> {syncing ? "Syncing" : "Sync now"}
          </button>
          {s.connect === "oauth" && s.available && connectLink("Reconnect", secondary) /* replaces the stored access */}
          {s.removable ? (
            <button type="button" disabled={busy || syncing} onClick={disconnect} className={quiet}>
              {s.connect === "key" ? "Remove key" : "Disconnect"}
            </button>
          ) : (
            <span className="text-xs text-muted">Set on the server</span>
          )}
        </div>
      )}
    </article>
  );
}

function ShortcutCard({ settings, onChange }: { settings: SettingsData; onChange: () => void }) {
  const [token, setToken] = useState<string | null>(null);
  const [copied, setCopied] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const active = settings.appleHealth.tokens[0];

  const create = async () => {
    if (active && !window.confirm("Create a new token? Health Auto Export stops sending until you paste the new one into its automation.")) return;
    setBusy(true);
    setError(null);
    try {
      setToken((await createShortcutToken()).token);
      setCopied(false);
      onChange();
    } catch (e) {
      setError(message(e, "Could not create the token."));
    } finally {
      setBusy(false);
    }
  };

  const revoke = async () => {
    if (!window.confirm("Revoke the token? Health Auto Export stops sending data until you create a new one.")) return;
    setBusy(true);
    setError(null);
    try {
      await revokeShortcutToken();
      setToken(null);
      onChange();
    } catch (e) {
      setError(message(e, "Could not revoke the token."));
    } finally {
      setBusy(false);
    }
  };

  const copy = async () => {
    if (!token) return;
    try {
      await navigator.clipboard.writeText(token);
      setCopied(true);
    } catch {
      setError("Copy failed: select the token and copy it by hand.");
    }
  };

  return (
    <section>
      <h2 className={sectionTitle}>Apple Health</h2>
      <article className={card}>
        <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
          <Smartphone className="size-4 text-accent" />
          <h3 className="font-semibold">Health Auto Export</h3>
          <span className="ml-auto text-xs text-muted">
            {settings.appleHealth.latestData ? `Data through ${when(settings.appleHealth.latestData)}` : "No data yet"}
          </span>
        </div>
        <p className="mt-2 text-sm text-muted">
          The Health Auto Export app sends weight and body composition with a personal token.{" "}
          {active
            ? `Token created ${when(active.createdAt)}${active.lastUsedAt ? `, last used ${when(active.lastUsedAt)}` : ", not used yet"}.`
            : "No token yet."}
        </p>
        <p className="mt-2 text-xs text-muted">
          URL: <code className="font-mono break-all select-all">{`${window.location.origin}/api/ingest/health-auto-export`}</code>
        </p>

        {token && (
          <div className="mt-3 rounded-xl border border-accent/30 bg-accent-soft p-3">
            <p className="text-xs font-semibold text-accent">Copy it now: it is shown only once.</p>
            <div className="mt-2 flex gap-2">
              <code className="min-w-0 flex-1 truncate rounded-lg bg-bg px-2.5 py-2 font-mono text-xs select-all">{token}</code>
              <button type="button" onClick={copy} className={secondary}>
                {copied ? <Check className="size-4 text-good" /> : <Copy className="size-4" />} {copied ? "Copied" : "Copy"}
              </button>
            </div>
            <p className="mt-2 text-xs text-muted">
              In the app's REST API automation, add the header Authorization with the value "Bearer " followed by this token.
            </p>
          </div>
        )}

        {error && <p className="mt-2 text-sm text-danger">{error}</p>}

        <div className="mt-3 flex flex-wrap gap-2">
          <button type="button" disabled={busy} onClick={create} className={primary}>
            <KeyRound className="size-4" /> {active ? "Create new token" : "Create token"}
          </button>
          {active && (
            <button type="button" disabled={busy} onClick={revoke} className={quiet}>
              Revoke
            </button>
          )}
        </div>
      </article>
    </section>
  );
}

const IMPORTS: { kind: ImportKind; label: string; help: string }[] = [
  { kind: "apple_health", label: "Apple Health", help: "Weight and body composition (e.g. a Health Auto Export CSV or JSON)." },
  { kind: "garmin", label: "Garmin recovery", help: "Sleep, HRV, resting heart rate, Body Battery, steps." },
  { kind: "ultrahuman", label: "Ultrahuman", help: "An Ultrahuman CSV or JSON export." },
  { kind: "gym", label: "Gym log", help: "Exercises with date, sets, reps and weight. Importing the same days again replaces them." },
];

function ImportCard({ onImported }: { onImported: () => void }) {
  const [kind, setKind] = useState<ImportKind>("apple_health");
  const [file, setFile] = useState<File | null>(null);
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<{ ok: boolean; text: string } | null>(null);
  const [inputKey, setInputKey] = useState(0);
  const chosen = IMPORTS.find((i) => i.kind === kind)!;

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (!file) return;
    setBusy(true);
    setResult(null);
    try {
      const { rows } = await importFile(kind, file);
      setResult(
        rows
          ? { ok: true, text: `Imported ${rows.toLocaleString("en-US")} ${rows === 1 ? "row" : "rows"} from ${file.name}.` }
          : { ok: false, text: `Nothing recognized in ${file.name}. Check that it has a date column and the values for ${chosen.label}.` },
      );
      setFile(null);
      setInputKey((k) => k + 1); // clears the file input
      onImported();
    } catch (e) {
      const text = message(e, "Could not import the file.");
      if (text) setResult({ ok: false, text });
    } finally {
      setBusy(false);
    }
  };

  const field = "mt-1 w-full rounded-xl border border-line bg-bg px-3 py-2 text-sm text-ink outline-none focus-visible:ring-2 focus-visible:ring-accent";
  return (
    <section>
      <h2 className={sectionTitle}>Import a file</h2>
      <form onSubmit={submit} className={`${card} space-y-3`}>
        <label className="block text-xs font-medium text-muted">
          What it contains
          <select value={kind} onChange={(e) => setKind(e.target.value as ImportKind)} className={field}>
            {IMPORTS.map((i) => (
              <option key={i.kind} value={i.kind}>
                {i.label}
              </option>
            ))}
          </select>
          <span className="mt-1 block font-normal">{chosen.help}</span>
        </label>
        <label className="block text-xs font-medium text-muted">
          File (.csv or .json, up to 20 MB)
          <input
            key={inputKey}
            type="file"
            required
            accept=".csv,.json,text/csv,application/json"
            onChange={(e) => setFile(e.target.files?.[0] ?? null)}
            className={`${field} file:mr-3 file:rounded-lg file:border-0 file:bg-accent-soft file:px-2.5 file:py-1 file:text-sm file:font-semibold file:text-accent`}
          />
        </label>
        {result && (
          <p className={`flex items-start gap-1.5 text-sm ${result.ok ? "text-ink" : "text-danger"}`}>
            {result.ok ? <Check className="mt-0.5 size-4 shrink-0 text-good" /> : <CircleAlert className="mt-0.5 size-4 shrink-0" />}
            {result.text}
          </p>
        )}
        <button type="submit" disabled={busy || !file} className={primary}>
          {busy ? <LoaderCircle className="size-4 animate-spin" /> : <FileUp className="size-4" />} Import
        </button>
      </form>
    </section>
  );
}
