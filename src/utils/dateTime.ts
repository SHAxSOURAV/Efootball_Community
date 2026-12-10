/**
 * Timezone-safe date/time parsing & formatting utilities.
 * Backend always stores and emits UTC (ISO-8601 with `Z`).
 * All UI displays convert UTC timestamps into the user's device local timezone.
 */

export function parseUtcDate(value?: string | null): Date | null {
  if (!value) return null;
  const trimmed = value.trim();
  if (!trimmed) return null;

  // If an ISO timestamp lacks an explicit offset (`Z` or `±HH:MM`), treat it as UTC.
  const hasZone = /([zZ]|[+-]\d{2}:\d{2})$/.test(trimmed);
  const normalized =
    !hasZone && /^\d{4}-\d{2}-\d{2}T/.test(trimmed) ? `${trimmed}Z` : trimmed;

  const date = new Date(normalized);
  return Number.isNaN(date.getTime()) ? null : date;
}

export function formatRelativeTime(value?: string | null): string {
  const date = parseUtcDate(value);
  if (!date) return "";
  const diffMs = Math.max(0, Date.now() - date.getTime());
  const mins = Math.floor(diffMs / 60000);
  if (mins < 1) return "Just now";
  if (mins < 60) return `${mins}m`;
  const hrs = Math.floor(mins / 60);
  if (hrs < 24) return `${hrs}h`;
  const days = Math.floor(hrs / 24);
  if (days < 7) return `${days}d`;
  return date.toLocaleDateString(undefined, {
    month: "short",
    day: "numeric",
  });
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

export function formatCompactDateTime(value?: string | null): string {
  const date = parseUtcDate(value);
  if (!date) return "—";
  const sameYear = date.getFullYear() === new Date().getFullYear();
  return date.toLocaleString(undefined, {
    ...(sameYear ? {} : { year: "numeric" }),
    month: "short",
    day: "numeric",
    hour: "numeric",
    minute: "2-digit",
  });
}

export function formatLastSeen(
  isOnline?: boolean | null,
  lastSeenAt?: string | null
): string {
  if (isOnline) return "Active now";
  const date = parseUtcDate(lastSeenAt);
  if (!date) return "Offline";

  const diffMs = Math.max(0, Date.now() - date.getTime());
  const mins = Math.floor(diffMs / 60000);
  if (mins < 1) return "Last seen just now";
  if (mins < 60) return `Last seen ${mins}m ago`;
  const hrs = Math.floor(mins / 60);
  if (hrs < 24) return `Last seen ${hrs}h ago`;
  const days = Math.floor(hrs / 24);
  if (days < 7) return `Last seen ${days}d ago`;
  return `Last seen ${date.toLocaleDateString(undefined, {
    month: "short",
    day: "numeric",
  })}`;
}

export function formatMessageTime(value?: string | null): string {
  const date = parseUtcDate(value);
  if (!date) return "";
  const now = new Date();
  const sameDay =
    date.getFullYear() === now.getFullYear() &&
    date.getMonth() === now.getMonth() &&
    date.getDate() === now.getDate();

  if (sameDay) {
    return date.toLocaleTimeString(undefined, {
      hour: "numeric",
      minute: "2-digit",
    });
  }
  return date.toLocaleString(undefined, {
    month: "short",
    day: "numeric",
    hour: "numeric",
    minute: "2-digit",
  });
}
