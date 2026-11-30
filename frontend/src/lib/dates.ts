// Calendar days are bucketed in the user's time zone (design §5.2), so "today" comes from it.

export function browserTimeZone(): string {
  try {
    return Intl.DateTimeFormat().resolvedOptions().timeZone || "Asia/Kolkata";
  } catch {
    return "Asia/Kolkata";
  }
}

/** YYYY-MM-DD for "now" in the given IANA time zone. */
export function todayIn(timeZone: string): string {
  try {
    return new Intl.DateTimeFormat("en-CA", { timeZone, year: "numeric", month: "2-digit", day: "2-digit" }).format(
      new Date(),
    );
  } catch {
    return new Intl.DateTimeFormat("en-CA", { year: "numeric", month: "2-digit", day: "2-digit" }).format(new Date());
  }
}

function parse(iso: string): Date {
  const [y, m, d] = iso.split("-").map(Number);
  return new Date(Date.UTC(y!, (m ?? 1) - 1, d ?? 1));
}

export function addDays(iso: string, n: number): string {
  const d = parse(iso);
  d.setUTCDate(d.getUTCDate() + n);
  return d.toISOString().slice(0, 10);
}

export function weekdayShort(iso: string): string {
  return new Intl.DateTimeFormat("en-GB", { weekday: "short", timeZone: "UTC" }).format(parse(iso));
}

export function dayNumber(iso: string): string {
  return String(parse(iso).getUTCDate());
}

export function longDate(iso: string): string {
  return new Intl.DateTimeFormat("en-GB", { weekday: "long", day: "numeric", month: "long", timeZone: "UTC" }).format(
    parse(iso),
  );
}

export function shortDate(iso: string): string {
  return new Intl.DateTimeFormat("en-GB", { day: "numeric", month: "short", timeZone: "UTC" }).format(parse(iso));
}

/** Date part of an ISO timestamp, in the user's time zone. */
export function localDateOf(isoTimestamp: string, timeZone: string): string {
  try {
    return new Intl.DateTimeFormat("en-CA", { timeZone, year: "numeric", month: "2-digit", day: "2-digit" }).format(
      new Date(isoTimestamp),
    );
  } catch {
    return isoTimestamp.slice(0, 10);
  }
}

/** Explicit region from the browser language (en-IN → IN), if any. "en" alone gives none. */
export function browserCountry(): string | null {
  const langs = typeof navigator !== "undefined" ? [navigator.language, ...(navigator.languages ?? [])] : [];
  for (const lang of langs) {
    if (!lang) continue;
    try {
      const region = new Intl.Locale(lang).region;
      if (region && /^[A-Z]{2}$/.test(region)) return region;
    } catch {
      const m = /[-_]([A-Za-z]{2})\b/.exec(lang);
      if (m) return m[1]!.toUpperCase();
    }
  }
  return null;
}
