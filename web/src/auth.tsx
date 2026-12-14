import { createContext, type ReactNode, useCallback, useContext, useEffect, useMemo, useState } from "react";
import { type Me, fetchMe, onSignedOut, signIn, signOut } from "./api";

type AuthState =
  | { status: "loading" }
  | { status: "signedOut"; expired?: boolean }
  | { status: "signedIn"; user: Me }
  | { status: "error"; message: string };

type Auth = {
  state: AuthState;
  signIn: (username: string, password: string) => Promise<void>;
  signOut: () => Promise<void>;
};

const AuthContext = createContext<Auth | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [state, setState] = useState<AuthState>({ status: "loading" });

  const check = useCallback(() => {
    fetchMe()
      .then((user) => setState(user ? { status: "signedIn", user } : { status: "signedOut" }))
      .catch(() => setState({ status: "error", message: "Could not reach the server." }));
  }, []);

  useEffect(check, [check]);

  // Any API call answered 401 means the session ended (expired or revoked elsewhere).
  useEffect(() => onSignedOut(() => setState({ status: "signedOut", expired: true })), []);

  const auth = useMemo<Auth>(
    () => ({
      state,
      signIn: async (username, password) => {
        const user = await signIn(username, password);
        setState({ status: "signedIn", user });
      },
      signOut: async () => {
        await signOut().catch(() => undefined); // signed out locally even if the server is unreachable
        setState({ status: "signedOut" });
      },
    }),
    [state],
  );

  return <AuthContext.Provider value={auth}>{children}</AuthContext.Provider>;
}

export function useAuth(): Auth {
  const auth = useContext(AuthContext);
  if (!auth) throw new Error("useAuth must be used inside AuthProvider");
  return auth;
}

/** The signed-in username; only call inside the signed-in part of the app. */
export function useUser(): string {
  const { state } = useAuth();
  return state.status === "signedIn" ? state.user.username : "";
}
