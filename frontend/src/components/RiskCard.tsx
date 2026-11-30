import { Link } from "react-router-dom";
import type { Risk } from "../types";
import { SIGNAL_LABELS } from "../lib/format";

const LEVEL_STYLE: Record<Risk["level"], { dot: string; note: string }> = {
  Low: { dot: "bg-positive", note: "Your recent check-ins suggest things are fairly steady." },
  Medium: { dot: "bg-highlight", note: "Your recent check-ins suggest some strain building up." },
  High: { dot: "bg-[var(--lavender)]", note: "Your recent check-ins suggest a lot of strain lately." },
};

/** Burnout-risk estimate with its readable reason (design §5.3). Always framed as an estimate. */
export function RiskCard({ risk, loading = false }: { risk: Risk | null; loading?: boolean }) {
  return (
    <section data-testid="risk-card" aria-labelledby="risk-title" className="mg-card p-5">
      <h2 id="risk-title" className="eyebrow font-sans">
        Burnout risk estimate
      </h2>
      {risk ? (
        <>
          <p className="mt-2 flex items-center gap-2.5">
            <span aria-hidden="true" className={`mg-decor inline-block h-3 w-3 rounded-full ring-2 ring-[var(--line-strong)] ${LEVEL_STYLE[risk.level].dot}`} />
            <span data-testid="risk-level" className="font-serif text-2xl font-semibold">
              {risk.level}
            </span>
            {risk.insufficient && <span className="text-sm text-muted">· early days</span>}
          </p>
          <p data-testid="risk-reason" className="mt-2">
            {risk.insufficient ? "Not enough check-ins yet to see a pattern." : risk.reason}
          </p>
          {!risk.insufficient && risk.factors.length > 0 && (
            <p className="mt-2 text-sm text-muted">
              Signals noticed: {risk.factors.map((f) => SIGNAL_LABELS[f] ?? f.replace(/_/g, " ")).join(", ")}
            </p>
          )}
          {!risk.insufficient && <p className="mt-2 text-sm text-muted">{LEVEL_STYLE[risk.level].note} It's an estimate, not a diagnosis.</p>}
          {risk.level === "High" && !risk.insufficient && (
            <p className="mt-3">
              <Link to="/support" className="link">
                Talk to a counsellor
              </Link>
            </p>
          )}
        </>
      ) : (
        <p className="mt-2 text-muted">{loading ? "Loading…" : "Not available right now."}</p>
      )}
    </section>
  );
}
