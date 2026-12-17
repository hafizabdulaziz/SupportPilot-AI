import { useCallback, useEffect, useRef, useState } from 'react';
import { getApiBaseUrl } from '../auth/api.ts';

export type SystemHealthStatus = 'checking' | 'operational' | 'degraded' | 'unreachable';

export interface SystemHealth {
  status: SystemHealthStatus;
  label: string;
  detail: string;
  checkedAt: Date | null;
  refresh: () => void;
}

const LABELS: Record<SystemHealthStatus, { label: string; detail: string }> = {
  checking: { label: 'Checking core API', detail: 'Contacting the SupportPilot API…' },
  operational: {
    label: 'Core platform ready',
    detail: 'The API and database readiness check succeeded. Integration providers are listed separately.',
  },
  degraded: {
    label: 'Core service degraded',
    detail: 'The API responded but reported it is not ready.',
  },
  unreachable: {
    label: 'API unreachable',
    detail: 'The SupportPilot API could not be reached from this browser.',
  },
};

/**
 * Real system status from the backend readiness endpoint. In the Docker
 * topology nginx proxies /health to the API; in development the explicit API
 * origin is used.
 */
export function useSystemHealth(): SystemHealth {
  const [status, setStatus] = useState<SystemHealthStatus>('checking');
  const [checkedAt, setCheckedAt] = useState<Date | null>(null);
  const [nonce, setNonce] = useState(0);
  const inFlight = useRef<AbortController | null>(null);

  const refresh = useCallback(() => setNonce((value) => value + 1), []);

  useEffect(() => {
    const controller = new AbortController();
    inFlight.current?.abort();
    inFlight.current = controller;
    setStatus('checking');

    const base = getApiBaseUrl();
    void (async () => {
      try {
        const response = await fetch(`${base}/health/ready`, {
          method: 'GET',
          headers: { Accept: 'application/json' },
          signal: controller.signal,
          credentials: 'omit',
        });
        if (controller.signal.aborted) return;
        if (!response.ok) {
          setStatus('degraded');
        } else {
          // Guard against a SPA fallback document being mistaken for a
          // healthy API response when no proxy is configured.
          const body = (await response.json().catch(() => null)) as {
            status?: unknown;
          } | null;
          setStatus(body?.status === 'ready' ? 'operational' : 'degraded');
        }
      } catch {
        if (!controller.signal.aborted) setStatus('unreachable');
      } finally {
        if (!controller.signal.aborted) setCheckedAt(new Date());
      }
    })();

    return () => controller.abort();
  }, [nonce]);

  // Re-check periodically without ever overlapping requests.
  useEffect(() => {
    const timer = window.setInterval(refresh, 60_000);
    return () => window.clearInterval(timer);
  }, [refresh]);

  return {
    status,
    label: LABELS[status].label,
    detail: LABELS[status].detail,
    checkedAt,
    refresh,
  };
}
