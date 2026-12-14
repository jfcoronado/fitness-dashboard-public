import { LoaderCircle } from "lucide-react";
import { useEffect } from "react";
import { AuthProvider, useAuth } from "./auth";
import { AppShell, PageBody, PageHeader } from "./layout";
import { MORE, findPage } from "./nav";
import Body from "./pages/Body";
import Cardio from "./pages/Cardio";
import Dashboard from "./pages/Dashboard";
import Gym from "./pages/Gym";
import Login from "./pages/Login";
import More from "./pages/More";
import Nutrition from "./pages/Nutrition";
import Overview from "./pages/Overview";
import Recovery from "./pages/Recovery";
import Settings from "./pages/Settings";
import { Link, usePath } from "./router";

export default function App() {
  return (
    <AuthProvider>
      <Gate />
    </AuthProvider>
  );
}

/** Sign-in screen until there is a session; then the app. */
function Gate() {
  const { state } = useAuth();
  if (state.status === "loading") {
    return (
      <div className="grid min-h-dvh place-items-center text-muted">
        <LoaderCircle className="size-6 animate-spin" aria-label="Loading" />
      </div>
    );
  }
  if (state.status === "error") {
    return (
      <div className="grid min-h-dvh place-items-center px-4 text-center">
        <div>
          <p className="font-semibold">{state.message}</p>
          <button type="button" onClick={() => window.location.reload()} className="mt-3 text-sm font-medium text-accent">
            Try again
          </button>
        </div>
      </div>
    );
  }
  if (state.status === "signedOut") return <Login expired={state.expired} />;
  return <Routes />;
}

function Routes() {
  const path = usePath();
  const page = findPage(path);

  useEffect(() => {
    document.title = page && page.path !== "/" ? `${page.label} · Fitness` : "Fitness";
  }, [page]);

  let content;
  if (!page) content = <NotFound />;
  else if (page.path === "/") content = <Dashboard />;
  else if (page.path === "/body") content = <Body />;
  else if (page.path === "/recovery") content = <Recovery />;
  else if (page.path === "/cardio") content = <Cardio />;
  else if (page.path === "/nutrition") content = <Nutrition />;
  else if (page.path === "/gym") content = <Gym />;
  else if (page.path === MORE.path) content = <More />;
  else if (page.path === "/overview") content = <Overview />;
  else if (page.path === "/settings") content = <Settings />;
  else content = <NotFound />;

  return <AppShell path={path}>{content}</AppShell>;
}

function NotFound() {
  return (
    <>
      <PageHeader title="Not found" />
      <PageBody>
        <p className="text-sm text-muted">
          This page does not exist.{" "}
          <Link to="/" className="font-medium text-accent">
            Go to the dashboard
          </Link>
        </p>
      </PageBody>
    </>
  );
}
