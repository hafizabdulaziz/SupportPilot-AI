import type { AuthState } from './types.ts';

export type GuardView = 'loading' | 'login' | 'app';

/** Pure route guard decision, shared by the React guard and unit tests. */
export function guardView(state: AuthState): GuardView {
  if (state.status === 'initializing') return 'loading';
  if (state.status === 'authenticated' && state.accessToken && state.user) return 'app';
  return 'login';
}
