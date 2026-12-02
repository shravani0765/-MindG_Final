import { lazy, Suspense, useCallback, useEffect, useState } from "react";
import { api, errorText } from "../api";
import { Icon } from "../components/Icon";
import { Page } from "../components/Layout";
import { MoodStrip } from "../components/MoodStrip";
import { RiskCard } from "../components/RiskCard";
import { StreakCard } from "../components/StreakCard";
import { todayIn } from "../lib/dates";
import { capitalize } from "../lib/format";
import { useDocumentTitle } from "../lib/hooks";
import { useApp } from "../state";
import { EMOTION_LABELS, type BurnoutIndex, type EmotionLabel, type MoodDay, type Risk, type Streak } from "../types";
import { useEffectiveTheme } from "../lib/comfortTheme";

// Recharts is the heaviest dependency; load it only on this page.
const StressChart = lazy(() => import("../components/StressChart").then((m) => ({ default: m.StressChart })));

function CheckinForm({ onSaved }: { onSaved: () => void }) {
  const [mood, setMood] = useState<EmotionLabel | "">("");
  const [stress, setStress] = useState(5);
  const [sleep, setSleep] = useState("");
  const [busy, setBusy] = useState(false);
  const [status, setStatus] = useState<{ ok: boolean; text: string } | null>(null);

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    const sleepNum = sleep.trim() === "" ? undefined : Number(sleep);
    if (sleepNum !== undefined && (Number.isNaN(sleepNum) || sleepNum < 0 || sleepNum > 24)) {
      setStatus({ ok: false, text: "Sleep hours should be between 0 and 24." });
      return;
    }
    setBusy(true);
    setStatus(null);
    try {
      await api.checkin({ ...(mood ? { mood } : {}), stress_level: stress, ...(sleepNum !== undefined ? { sleep_hours: sleepNum } : {}) });
      setStatus({ ok: true, text: "Saved for today." });
      onSaved();
    } catch (err) {
      setStatus({ ok: false, text: errorText(err) });
    } finally {
      setBusy(false);
    }
  };

  return (
    <form onSubmit={submit} className="mg-card p-4 md:p-5" aria-labelledby="checkin-title">
      <h2 id="checkin-title" className="text-xl font-semibold">
        Log today by hand
      </h2>
      <p className="mt-1 text-sm text-muted">Your own stress rating replaces the estimate for today.</p>

      <fieldset className="mt-4">
        <legend className="label">Mood (optional)</legend>
        <div className="flex flex-wrap gap-2">
          {EMOTION_LABELS.map((l) => (
            <label key={l} className="cursor-pointer">
              <input type="radio" name="mood" value={l} checked={mood === l} onChange={() => setMood(l)} className="peer sr-only" />
              <span
                className="inline-flex min-h-[2.5rem] items-center rounded-full border border-field px-3.5 font-semibold peer-checked:ring-2 peer-checked:ring-[var(--ink)] peer-checked:ring-offset-2 peer-checked:ring-offset-[var(--bg-card)] peer-focus-visible:outline peer-focus-visible:outline-[3px] peer-focus-visible:outline-offset-2 peer-focus-visible:outline-[var(--ring)]"
                style={{ background: `var(--mood-${l})`, color: "var(--mood-ink)" }}
              >
                {mood === l && <Icon name="check" size={16} className="mr-1" />}
                {capitalize(l)}
              </span>
            </label>
          ))}
        </div>
      </fieldset>

      <div className="mt-4">
        <label htmlFor="checkin-stress" className="label">
          Stress right now: <span className="tabular-nums">{stress}</span> / 10
        </label>
        <input
          id="checkin-stress"
          data-testid="checkin-stress"
          type="range"
          min={1}
          max={10}
          step={1}
          value={stress}
          onChange={(e) => setStress(Number(e.target.value))}
          className="h-8 w-full"
          aria-valuetext={`${stress} out of 10`}
        />
        <div className="flex justify-between text-xs text-muted" aria-hidden="true">
          <span>1 calm</span>
          <span>10 very stressed</span>
        </div>
      </div>

      <div className="mt-4 max-w-[12rem]">
        <label htmlFor="checkin-sleep" className="label">
          Sleep last night (hours)
        </label>
        <input
          id="checkin-sleep"
          type="number"
          inputMode="decimal"
          min={0}
          max={24}
          step={0.5}
          className="field"
          value={sleep}
          onChange={(e) => setSleep(e.target.value)}
        />
      </div>

      <div className="mt-5 flex flex-wrap items-center gap-3">
        <button type="submit" data-testid="checkin-submit" className="btn-primary" disabled={busy}>
          {busy ? "Saving…" : "Save check-in"}
        </button>
        <p aria-live="polite" className={`text-sm ${status?.ok ? "" : "font-semibold"}`}>
          {status && (
            <span className="inline-flex items-center gap-1.5">
              {status.ok && (
                <span aria-hidden="true" className="flex h-5 w-5 items-center justify-center rounded-full bg-positive text-on-positive">
                  <Icon name="check" size={14} />
                </span>
              )}
              {status.text}
            </span>
          )}
        </p>
      </div>
    </form>
  );
}

export function Dashboard() {
  const { me } = useApp();
  const tz = me?.settings.timezone ?? "Asia/Kolkata";
  // What is on screen, including comfort mode's temporary Sanctuary colours, so the chart stays readable.
  const theme = useEffectiveTheme(me?.settings.theme);
  const [days, setDays] = useState<MoodDay[] | null>(null);
  const [streak, setStreak] = useState<Streak | null>(null);
  const [risk, setRisk] = useState<Risk | null>(null);
  const [error, setError] = useState<string | null>(null);
  useDocumentTitle("Dashboard");

  const load = useCallback(() => {
    api
      .mood(7)
      .then((r) => setDays(r.days))
      .catch((e) => setError(errorText(e)));
    api.streak().then(setStreak).catch(() => undefined);
    api.risk().then(setRisk).catch(() => undefined);
  }, []);

  useEffect(load, [load]);

  const today = todayIn(tz);

  return (
    <Page title="Dashboard" intro="Your last seven days at a glance." wide>
      {error && (
        <p role="alert" className="mb-4 font-semibold">
          {error}
        </p>
      )}
      <div className="grid gap-4 md:grid-cols-[minmax(0,1.6fr)_minmax(0,1fr)] md:gap-5">
        <div className="flex min-w-0 flex-col gap-4 md:gap-5">
          <section className="mg-card p-4 md:p-5" aria-labelledby="mood-title">
            <h2 id="mood-title" className="text-xl font-semibold">
              Mood this week
            </h2>
            <div className="mt-3">
              {days ? <MoodStrip days={days} today={today} /> : <p className="text-muted">Loading…</p>}
            </div>
          </section>
          <section className="mg-card p-4 md:p-5">
            {days ? (
              <Suspense fallback={<p className="h-[280px] text-muted">Loading the chart…</p>}>
                <StressChart days={days} theme={theme} />
              </Suspense>
            ) : (
              <p className="text-muted">Loading…</p>
            )}
          </section>
        </div>
        <div className="flex min-w-0 flex-col gap-4 md:gap-5">
          <StreakCard streak={streak} />
          <RiskCard risk={risk} loading={!risk} />
          <BurnoutIndexCard refresh={days} />
          <CheckinForm onSaved={load} />
        </div>
      </div>
    </Page>
  );
}


const TREND_WORDS = { rising: "rising", steady: "steady", improving: "easing" } as const;

/** The paper's 0-100 index over the latest check-ins, beside (never instead of) the risk level above. */
function BurnoutIndexCard({ refresh }: { refresh: unknown }) {
  const [idx, setIdx] = useState<BurnoutIndex | null>(null);
  // Reloaded with the rest of the Dashboard (on open and after a check-in is saved).
  useEffect(() => {
    if (refresh) api.riskIndex().then(setIdx).catch(() => undefined);
  }, [refresh]);
  if (!idx || idx.index == null) return null;
  return (
    <section data-testid="burnout-index" aria-labelledby="index-title" className="mg-card p-4 md:p-5">
      <p id="index-title" className="eyebrow">
        Strain trend
      </p>
      <p className="mt-1 font-serif text-2xl font-semibold">
        <span data-testid="burnout-index-value">{idx.index}</span>
        <span className="text-base font-normal text-muted"> / 100 · {idx.band}</span>
        {idx.trend && <span className="ml-2 text-base font-normal">· {TREND_WORDS[idx.trend]}</span>}
      </p>
      <p className="mt-1 text-sm text-muted">
        Across your last {idx.n} chat check-ins, counting recent and clearer ones more. A trend to notice, not a diagnosis.
      </p>
    </section>
  );
}
