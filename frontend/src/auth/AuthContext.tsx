import React, { createContext, useContext, useEffect, useMemo, useState } from 'react';
import { createAuthApi } from './api.ts';
import { AuthSession } from './session.ts';
import type { AuthState } from './types.ts';

export const AuthContext = createContext<AuthSession | null>(null);

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const session = useMemo(() => new AuthSession(createAuthApi()), []);

  useEffect(() => {
    // hydrate() is internally single-flight, so StrictMode remounts are safe.
    void session.hydrate();
  }, [session]);

  return <AuthContext.Provider value={session}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthSession {
  const value = useContext(AuthContext);
  if (!value) throw new Error('useAuth must be used inside <AuthProvider>.');
  return value;
}

export function useAuthState(): AuthState {
  const session = useAuth();
  const [state, setState] = useState<AuthState>(() => session.getState());

  useEffect(() => {
    setState(session.getState());
    return session.subscribe(() => setState(session.getState()));
  }, [session]);

  return state;
}
