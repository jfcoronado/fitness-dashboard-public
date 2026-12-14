import { CircleUser, LogOut } from "lucide-react";
import type { ReactNode } from "react";
import { useAuth, useUser } from "./auth";
import { MORE, PAGES, SETTINGS, TAB_PATHS, findPage } from "./nav";
import { Link } from "./router";

export function AppShell({ path, children }: { path: string; children: ReactNode }) {
  return (
    <div className="min-h-dvh md:flex">
      <Sidebar path={path} />
      <div className="flex-1 md:min-w-0">{children}</div>
      <TabBar path={path} />
    </div>
  );
}

/** Sticky page title bar; `actions` sit on the right (e.g. the week picker). */
export function PageHeader({ title, subtitle, actions }: { title: string; subtitle?: string; actions?: ReactNode }) {
  return (
    <header className="sticky top-0 z-20 border-b border-line/70 bg-bg/80 pt-[env(safe-area-inset-top)] backdrop-blur-xl">
      <div className="mx-auto flex max-w-6xl items-center gap-3 px-4 py-3 md:px-8 md:py-5">
        <div className="min-w-0 flex-1">
          <h1 className="truncate text-xl font-bold tracking-tight md:text-2xl">{title}</h1>
          {subtitle && <p className="truncate text-xs text-muted">{subtitle}</p>}
        </div>
        {actions}
      </div>
    </header>
  );
}

/** Page body with room for the phone tab bar at the bottom. */
export function PageBody({ children }: { children: ReactNode }) {
  return <main className="mx-auto max-w-6xl px-4 pt-4 pb-[calc(6rem+env(safe-area-inset-bottom))] md:px-8 md:pb-12">{children}</main>;
}

function Sidebar({ path }: { path: string }) {
  const user = useUser();
  const { signOut } = useAuth();
  return (
    <aside className="sticky top-0 hidden h-dvh w-60 shrink-0 flex-col border-r border-line bg-surface px-3 py-5 md:flex">
      <Link to="/" className="mb-6 flex items-center gap-2.5 px-2">
        <img src="/icon-192.png" alt="" className="size-8 rounded-lg" />
        <span className="font-semibold tracking-tight">Fitness</span>
      </Link>
      <nav className="flex flex-1 flex-col gap-0.5" aria-label="Pages">
        {[...PAGES, SETTINGS].map(({ path: to, label, icon: Icon }) => {
          const current = to === path;
          return (
            <Link
              key={to}
              to={to}
              aria-current={current ? "page" : undefined}
              className={`flex items-center gap-3 rounded-lg px-2.5 py-2 text-sm font-medium transition-colors ${to === SETTINGS.path ? "mt-auto" : ""} ${
                current ? "bg-accent-soft text-accent" : "text-muted hover:bg-bg hover:text-ink"
              }`}
            >
              <Icon className="size-[18px]" strokeWidth={2} />
              {label}
            </Link>
          );
        })}
      </nav>
      <div className="mt-1 flex items-center gap-2 rounded-lg px-2.5 py-2 text-sm text-muted">
        <CircleUser className="size-[18px] shrink-0" />
        <span className="min-w-0 flex-1 truncate">{user}</span>
        <button
          type="button"
          onClick={signOut}
          title="Sign out"
          className="rounded-md p-1.5 hover:bg-bg hover:text-ink focus-visible:ring-2 focus-visible:ring-accent focus-visible:outline-none"
        >
          <LogOut className="size-4" />
          <span className="sr-only">Sign out</span>
        </button>
      </div>
    </aside>
  );
}

function TabBar({ path }: { path: string }) {
  // Pages reached from "More" keep the More tab highlighted.
  const active = TAB_PATHS.includes(path) ? path : MORE.path;
  return (
    <nav
      aria-label="Pages"
      className="fixed inset-x-0 bottom-0 z-30 border-t border-line/70 bg-surface/85 pb-[env(safe-area-inset-bottom)] backdrop-blur-xl md:hidden"
    >
      <div className="mx-auto grid max-w-md grid-cols-5">
        {TAB_PATHS.map((to) => {
          const page = findPage(to)!;
          const current = to === active;
          const Icon = page.icon;
          return (
            <Link
              key={to}
              to={to}
              aria-current={current ? "page" : undefined}
              className={`flex flex-col items-center gap-0.5 pt-2 pb-1.5 text-[10px] font-medium ${current ? "text-accent" : "text-muted"}`}
            >
              <Icon className="size-6" strokeWidth={current ? 2.25 : 1.75} />
              {page.short}
            </Link>
          );
        })}
      </div>
    </nav>
  );
}
