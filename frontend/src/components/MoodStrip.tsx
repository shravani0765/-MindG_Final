import { capitalize } from "../lib/format";
import { dayNumber, longDate, weekdayShort } from "../lib/dates";
import type { MoodDay } from "../types";

/**
 * Seven days, oldest first. Each day shows its mood as a word (the identity) on a soft tint
 * (supporting only), so colour is never the only cue. Empty days are visibly empty.
 * Phones get a vertical list; from 640px it is a horizontal strip.
 */
export function MoodStrip({ days, today }: { days: MoodDay[]; today: string }) {
  return (
    <ol data-testid="mood-strip" aria-label="Mood, last 7 days" className="flex flex-col gap-1.5 sm:grid sm:grid-cols-7 sm:gap-2">
      {days.map((d) => {
        const empty = !d.mood && d.checkins === 0;
        const isToday = d.date === today;
        const moodWord = d.mood ? capitalize(d.mood) : empty ? "No check-in" : "Logged";
        const summary = `${longDate(d.date)}${isToday ? " (today)" : ""}: ${empty ? "no check-in" : moodWord}${
          d.stress != null ? `, stress ${d.stress} of 10` : ""
        }`;
        return (
          <li
            key={d.date}
            data-testid="mood-day"
            data-mood={d.mood ?? "none"}
            data-date={d.date}
            className={[
              "flex items-center gap-3 rounded-xl px-3 py-2 sm:flex-col sm:gap-1 sm:px-1 sm:py-2.5 sm:text-center",
              empty ? "border border-dashed border-field" : "border border-line",
            ].join(" ")}
            style={d.mood ? { background: `var(--mood-${d.mood})`, color: "var(--mood-ink)" } : undefined}
          >
            <span className="sr-only">{summary}</span>
            <span aria-hidden="true" className="flex w-14 items-baseline gap-1 sm:w-auto sm:flex-col sm:items-center sm:gap-0">
              <span className={`text-xs font-semibold uppercase tracking-wide ${empty ? "text-muted" : ""}`}>{weekdayShort(d.date)}</span>
              <span className={`text-sm ${isToday ? "font-bold underline underline-offset-2" : ""} ${empty ? "text-muted" : ""}`}>
                {dayNumber(d.date)}
              </span>
            </span>
            <span aria-hidden="true" className={`flex-1 text-sm font-semibold sm:text-[0.8rem] sm:leading-tight ${empty ? "font-normal text-muted" : ""}`}>
              {empty ? (
                <>
                  <span className="sm:hidden">No check-in</span>
                  <span className="hidden sm:inline">—</span>
                </>
              ) : (
                moodWord
              )}
            </span>
            {d.stress != null && (
              <span aria-hidden="true" className="text-xs tabular-nums sm:text-[0.7rem]">
                {d.stress.toFixed(1)}
                <span className="sm:hidden">/10 stress</span>
              </span>
            )}
          </li>
        );
      })}
    </ol>
  );
}
