export const MIN_DOB_YEAR = 1900;
export const MIN_DOB_AGE_YEARS = 13;

export interface ParsedDob {
  day: number;
  month: number; // 1-12
  year: number;
  date: Date;
  iso: string;
  display: string;
}

function pad2(n: number): string {
  return String(n).padStart(2, "0");
}

function pad4(n: number): string {
  return String(n).padStart(4, "0");
}

/**
 * Formats free-form numeric / date typing into DD/MM/YYYY as the user types.
 * Avoids inserting trailing slashes at boundaries so backspace stays smooth.
 */
export function formatDobInput(raw: string): string {
  const digits = raw.replace(/\D/g, "").slice(0, 8);
  if (digits.length <= 2) return digits;
  if (digits.length <= 4) {
    return `${digits.slice(0, 2)}/${digits.slice(2)}`;
  }
  return `${digits.slice(0, 2)}/${digits.slice(2, 4)}/${digits.slice(4, 8)}`;
}

/**
 * Converts a backend ISO date string (YYYY-MM-DD) into DD/MM/YYYY for UI display.
 */
export function isoToDisplayDob(value?: string | null): string {
  if (!value) return "";
  const trimmed = value.trim();
  const isoMatch = /^(\d{4})-(\d{2})-(\d{2})$/.exec(trimmed);
  if (isoMatch) {
    const [, yyyy, mm, dd] = isoMatch;
    return `${dd}/${mm}/${yyyy}`;
  }
  const dmyMatch = /^(\d{2})\/(\d{2})\/(\d{4})$/.exec(trimmed);
  if (dmyMatch) {
    return trimmed;
  }
  return "";
}

export function formatPartsToDisplayDob(
  year: number,
  monthOneBased: number,
  day: number
): string {
  return `${pad2(day)}/${pad2(monthOneBased)}/${pad4(year)}`;
}

/**
 * Checks whether a given calendar date (1-based month) is at least `minAge`
 * years old relative to `referenceDate`, matching backend validation exactly.
 */
export function isAtLeastAge(
  year: number,
  monthOneBased: number,
  day: number,
  minAge = MIN_DOB_AGE_YEARS,
  referenceDate = new Date()
): boolean {
  const todayYear = referenceDate.getFullYear();
  const todayMonth = referenceDate.getMonth() + 1;
  const todayDay = referenceDate.getDate();

  const beforeBirthdayThisYear =
    todayMonth < monthOneBased ||
    (todayMonth === monthOneBased && todayDay < day);

  const age = todayYear - year - (beforeBirthdayThisYear ? 1 : 0);
  return age >= minAge;
}

export function isDateInPast(
  year: number,
  monthOneBased: number,
  day: number,
  referenceDate = new Date()
): boolean {
  const todayYear = referenceDate.getFullYear();
  const todayMonth = referenceDate.getMonth() + 1;
  const todayDay = referenceDate.getDate();

  if (year !== todayYear) return year < todayYear;
  if (monthOneBased !== todayMonth) return monthOneBased < todayMonth;
  return day < todayDay;
}

/**
 * Returns the latest selectable DOB year/month/day that satisfies MIN_DOB_AGE_YEARS.
 */
export function getMaxSelectableDobParts(referenceDate = new Date()): {
  year: number;
  monthOneBased: number;
  day: number;
} {
  const targetYear = referenceDate.getFullYear() - MIN_DOB_AGE_YEARS;
  const targetMonth = referenceDate.getMonth() + 1;
  const targetDay = referenceDate.getDate();
  const daysInTargetMonth = new Date(targetYear, targetMonth, 0).getDate();
  return {
    year: targetYear,
    monthOneBased: targetMonth,
    day: Math.min(targetDay, daysInTargetMonth),
  };
}

/**
 * Parses a DD/MM/YYYY string into a validated calendar date and ISO YYYY-MM-DD string.
 */
export function parseDisplayDob(display: string): ParsedDob | null {
  const trimmed = display.trim();
  const match = /^(\d{2})\/(\d{2})\/(\d{4})$/.exec(trimmed);
  if (!match) return null;

  const day = Number(match[1]);
  const month = Number(match[2]);
  const year = Number(match[3]);

  if (year < MIN_DOB_YEAR || month < 1 || month > 12 || day < 1 || day > 31) {
    return null;
  }

  const date = new Date(year, month - 1, day);
  date.setFullYear(year);

  if (
    date.getFullYear() !== year ||
    date.getMonth() !== month - 1 ||
    date.getDate() !== day
  ) {
    return null;
  }

  return {
    day,
    month,
    year,
    date,
    iso: `${pad4(year)}-${pad2(month)}-${pad2(day)}`,
    display: `${pad2(day)}/${pad2(month)}/${pad4(year)}`,
  };
}

/**
 * Validates DD/MM/YYYY input on the client.
 * When `liveOnly` is true, avoids showing an incomplete error while typing.
 */
export function validateDobClient(
  display: string,
  liveOnly = false,
  referenceDate = new Date()
): string | null {
  const trimmed = display.trim();
  if (!trimmed) return null;

  const digits = trimmed.replace(/\D/g, "");
  if (liveOnly && digits.length >= 2) {
    const day = Number(digits.slice(0, 2));
    if (day < 1 || day > 31) {
      return "Day must be between 01 and 31.";
    }
  }
  if (liveOnly && digits.length >= 4) {
    const month = Number(digits.slice(2, 4));
    if (month < 1 || month > 12) {
      return "Month must be between 01 and 12.";
    }
  }
  if (liveOnly && trimmed.length < 10) {
    return null;
  }

  if (!/^\d{2}\/\d{2}\/\d{4}$/.test(trimmed)) {
    return "Date of birth must be DD/MM/YYYY (e.g. 14/05/2001).";
  }

  const parsed = parseDisplayDob(trimmed);
  if (!parsed) {
    return "Please enter a valid calendar date (DD/MM/YYYY).";
  }

  if (!isDateInPast(parsed.year, parsed.month, parsed.day, referenceDate)) {
    return "Date of birth must be in the past.";
  }

  if (
    !isAtLeastAge(
      parsed.year,
      parsed.month,
      parsed.day,
      MIN_DOB_AGE_YEARS,
      referenceDate
    )
  ) {
    return `You must be at least ${MIN_DOB_AGE_YEARS} years old.`;
  }

  return null;
}
