/** Optional "how strong is it?" from 1 to 5. It only picks a lighter or deeper calming sound. */
export function IntensityPicker({ value, onChange, compact = false }: { value: number | null; onChange: (v: number | null) => void; compact?: boolean }) {
  return (
    <div role="group" aria-label="How strong is it? (optional)" className="flex items-center gap-1.5">
      {!compact && <span className="mr-1 text-sm text-muted">How strong?</span>}
      {[1, 2, 3, 4, 5].map((n) => (
        <button
          key={n}
          type="button"
          data-testid={`intensity-${n}`}
          aria-pressed={value === n}
          aria-label={`Strength ${n} of 5`}
          onClick={() => onChange(value === n ? null : n)}
          className={[
            "h-7 w-7 rounded-full border text-xs font-semibold",
            value === n ? "border-transparent bg-accent text-on-accent" : "border-field text-ink hover:bg-soft",
          ].join(" ")}
        >
          {n}
        </button>
      ))}
    </div>
  );
}
