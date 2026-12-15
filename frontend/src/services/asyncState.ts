/** Small reducer shared by dashboard/team views for loading, error and empty states. */

export type AsyncStatus = 'idle' | 'loading' | 'success' | 'error';

export interface AsyncState<T> {
  status: AsyncStatus;
  data: T | null;
  error: string | null;
}

export type AsyncAction<T> =
  | { type: 'loading' }
  | { type: 'success'; data: T }
  | { type: 'error'; error: string }
  | { type: 'reset' };

export function initialAsyncState<T>(): AsyncState<T> {
  return { status: 'idle', data: null, error: null };
}

export function asyncReducer<T>(state: AsyncState<T>, action: AsyncAction<T>): AsyncState<T> {
  switch (action.type) {
    case 'loading':
      // Keep the previous data visible while refreshing; error is cleared.
      return { status: 'loading', data: state.data, error: null };
    case 'success':
      return { status: 'success', data: action.data, error: null };
    case 'error':
      return { status: 'error', data: null, error: action.error };
    case 'reset':
      return initialAsyncState<T>();
    default:
      return state;
  }
}

/** True when a successfully loaded list has no entries (empty state). */
export function isAsyncEmpty<T>(state: AsyncState<T[]>): boolean {
  return state.status === 'success' && (state.data?.length ?? 0) === 0;
}
