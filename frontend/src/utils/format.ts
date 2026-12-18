/** Safe display formatting for API values (naive UTC datetimes from the backend). */

/**
 * Parses an API timestamp. The backend stores and serializes naive UTC
 * datetimes, so a value without an explicit offset is interpreted as UTC
 * instead of the browser's local time.
 */
export function parseApiDate(value?: string | null): Date | null {
  if (!value) return null;
  const normalized = value.endsWith('Z') || value.includes('+') ? value : `${value}Z`;
  const date = new Date(normalized);
  return Number.isNaN(date.getTime()) ? null : date;
}

export function formatDateTime(value?: string | null): string {
  if (!value) return 'n/a';
  const date = parseApiDate(value);
  if (!date) return value;
  return date.toLocaleString();
}

export function formatDate(value?: string | null): string {
  if (!value) return 'n/a';
  const date = parseApiDate(value);
  if (!date) return value;
  return date.toLocaleDateString();
}

export function formatNumber(value: number | null | undefined): string {
  if (value === null || value === undefined || !Number.isFinite(value)) return 'n/a';
  return new Intl.NumberFormat().format(value);
}

export function formatDurationMs(value: number | null | undefined): string {
  if (value === null || value === undefined || !Number.isFinite(value)) return 'n/a';
  if (value < 1000) return `${Math.round(value)} ms`;
  const seconds = value / 1000;
  if (seconds < 60) return `${seconds.toFixed(1)} s`;
  const minutes = Math.floor(seconds / 60);
  const rest = Math.round(seconds % 60);
  return `${minutes}m ${rest}s`;
}
