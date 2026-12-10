/**
 * Timezone-safe date/time parsing & formatting utilities.
 * Backend always stores and emits UTC (ISO-8601 with `Z`).
 * Dashboard displays convert UTC timestamps into the admin's browser local timezone.
 */

export function parseUtcDate(value?: string | null): Date | null {
  if (!value) return null;
  const trimmed = value.trim();
  if (!trimmed) return null;

  const hasZone = /([zZ]|[+-]\d{2}:\d{2})$/.test(trimmed);
  const normalized =
    !hasZone && /^\d{4}-\d{2}-\d{2}T/.test(trimmed) ? `${trimmed}Z` : trimmed;

  const date = new Date(normalized);
  return Number.isNaN(date.getTime()) ? null : date;
}

export function formatLocalDateTime(value?: string | null): string {
  const date = parseUtcDate(value);
  if (!date) return "—";
  return date.toLocaleString(undefined, {
    year: "numeric",
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

export function formatLocalDate(value?: string | null): string {
  const date = parseUtcDate(value);
  if (!date) return "—";
  return date.toLocaleDateString(undefined, {
    year: "numeric",
    month: "short",
    day: "numeric",
  });
}
