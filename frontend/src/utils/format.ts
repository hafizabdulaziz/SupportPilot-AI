/** Safe display formatting for API values (naive UTC datetimes from the backend). */

export function formatDateTime(value?: string | null): string {
  if (!value) return 'n/a';
  const normalized = value.endsWith('Z') || value.includes('+') ? value : `${value}Z`;
  const date = new Date(normalized);
  if (Number.isNaN(date.getTime())) return value;
  return date.toLocaleString();
}

export function formatDate(value?: string | null): string {
  if (!value) return 'n/a';
  const normalized = value.endsWith('Z') || value.includes('+') ? value : `${value}Z`;
  const date = new Date(normalized);
  if (Number.isNaN(date.getTime())) return value;
  return date.toLocaleDateString();
}

export function formatNumber(value: number | null | undefined): string {
  if (value === null || value === undefined || !Number.isFinite(value)) return '—';
  return new Intl.NumberFormat().format(value);
}
