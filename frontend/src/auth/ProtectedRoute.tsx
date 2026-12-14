import React from 'react';
import { Loader2 } from 'lucide-react';
import { useAuthState } from './AuthContext.tsx';
import { guardView } from './guards.ts';
import { LoginPage } from '../pages/LoginPage.tsx';

interface ProtectedRouteProps {
  children: React.ReactNode;
  onSuccess: () => void;
}

/** Renders the workspace only after the backend session has been validated. */
export function ProtectedRoute({ children, onSuccess }: ProtectedRouteProps) {
  const state = useAuthState();
  const view = guardView(state);

  if (view === 'loading') {
    return (
      <div className="flex min-h-screen w-full items-center justify-center bg-slate-950 text-slate-100">
        <div className="flex flex-col items-center gap-3 text-sm text-slate-400">
          <Loader2 className="h-6 w-6 animate-spin text-indigo-400" />
          <span>Preparing your secure workspace…</span>
        </div>
      </div>
    );
  }

  if (view === 'login') return <LoginPage onSuccess={onSuccess} />;

  return <>{children}</>;
}
