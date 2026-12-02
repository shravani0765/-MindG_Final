import { useRef, type KeyboardEvent } from "react";

const LEVELS = [1, 2, 3, 4, 5] as const;

/**
 * Optional "how strong is it?" from 1 to 5. It only picks a lighter or deeper calming sound.
 * A radio group: one tab stop, arrow keys move between levels; tapping the chosen level clears it.
 */
export function IntensityPicker({ value, onChange, compact = false }: { value: number | null; onChange: (v: number | null) => void; compact?: boolean }) {
  const refs = useRef<(HTMLButtonElement | null)[]>([]);
  const focusable = value ?? 1;
  const onKey = (e: KeyboardEvent<HTMLButtonElement>, n: number) => {
    const step = e.key === "ArrowRight" || e.key === "ArrowDown" ? 1 : e.key === "ArrowLeft" || e.key === "ArrowUp" ? -1 : 0;
    if (!step) return;
    e.preventDefault();
    const next = ((n - 1 + step + LEVELS.length) % LEVELS.length) + 1;
    onChange(next);
    refs.current[next - 1]?.focus();
  };
  return (
    <div className="flex items-center gap-1.5">
      <span id={compact ? "intensity-label-compact" : "intensity-label"} className="mr-1 text-sm text-muted">
        {compact ? "Strength" : "How strong?"}
        <span className="sr-only"> (optional, 1 to 5)</span>
      </span>
      <div role="radiogroup" aria-labelledby={compact ? "intensity-label-compact" : "intensity-label"} className="flex items-center gap-1.5">
        {LEVELS.map((n) => (
          <button
            key={n}
            ref={(el) => {
              refs.current[n - 1] = el;
            }}
            type="button"
            role="radio"
            data-testid={`intensity-${n}`}
            aria-checked={value === n}
            aria-label={`${n} of 5`}
            tabIndex={n === focusable ? 0 : -1}
            onClick={() => onChange(value === n ? null : n)}
            onKeyDown={(e) => onKey(e, n)}
            className={[
              "h-7 w-7 rounded-full border text-xs font-semibold",
              value === n ? "border-transparent bg-accent text-on-accent" : "border-field text-ink hover:bg-soft",
            ].join(" ")}
          >
            {n}
          </button>
        ))}
      </div>
    </div>
  );
}
