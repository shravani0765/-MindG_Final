import type { Streak } from "../types";
import { Icon } from "./Icon";

export function StreakCard({ streak }: { streak: Streak | null }) {
  return (
    <section data-testid="streak" aria-labelledby="streak-title" className="mg-card flex items-center gap-4 p-4 md:p-5">
      <span aria-hidden="true" className="mg-decor flex h-12 w-12 shrink-0 items-center justify-center rounded-full bg-highlight text-on-highlight">
        <Icon name="flame" size={24} />
      </span>
      <div>
        <h2 id="streak-title" className="eyebrow font-sans">
          Check-in streak
        </h2>
        {streak ? (
          <p className="mt-0.5">
            <span className="font-serif text-2xl font-semibold">
              {streak.current} {streak.current === 1 ? "day" : "days"}
            </span>
            <span className="ml-2 text-sm text-muted">Best: {streak.best}</span>
          </p>
        ) : (
          <p className="mt-0.5 text-muted">Loading…</p>
        )}
      </div>
    </section>
  );
}
