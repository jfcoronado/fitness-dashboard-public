import { ChevronRight, CircleUser, LogOut } from "lucide-react";
import { useAuth, useUser } from "../auth";
import { PageBody, PageHeader } from "../layout";
import { PAGES, SETTINGS, TAB_PATHS } from "../nav";
import { Link } from "../router";

/** Phones only (the desktop sidebar lists everything): the pages without a tab, and the account. */
export default function More() {
  const user = useUser();
  const { signOut } = useAuth();
  const others = [...PAGES.filter((page) => !TAB_PATHS.includes(page.path)), SETTINGS];
  return (
    <>
      <PageHeader title="More" />
      <PageBody>
        <div className="space-y-6">
          <ul className="divide-y divide-line overflow-hidden rounded-2xl border border-line bg-surface shadow-sm">
            {others.map(({ path, label, description, icon: Icon }) => (
              <li key={path}>
                <Link to={path} className="flex items-center gap-3 px-4 py-3 active:bg-bg">
                  <span className="grid size-9 shrink-0 place-items-center rounded-xl bg-accent-soft text-accent">
                    <Icon className="size-5" />
                  </span>
                  <span className="min-w-0 flex-1">
                    <span className="block text-[15px] font-medium">{label}</span>
                    <span className="block truncate text-xs text-muted">{description}</span>
                  </span>
                  <ChevronRight className="size-4 text-muted" />
                </Link>
              </li>
            ))}
          </ul>
          <div className="overflow-hidden rounded-2xl border border-line bg-surface shadow-sm">
            <div className="flex items-center gap-3 px-4 py-3">
              <CircleUser className="size-5 text-muted" />
              <span className="flex-1 text-[15px]">{user}</span>
            </div>
            <button
              type="button"
              onClick={signOut}
              className="flex w-full items-center gap-3 border-t border-line px-4 py-3 text-left text-[15px] font-medium text-danger active:bg-bg"
            >
              <LogOut className="size-5" />
              Sign out
            </button>
          </div>
        </div>
      </PageBody>
    </>
  );
}
