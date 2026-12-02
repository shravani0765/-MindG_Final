import { useEffect, useMemo, useState } from "react";
import { api, errorText } from "../api";
import { EmotionChip } from "../components/EmotionChip";
import { Page } from "../components/Layout";
import { addDays, localDateOf, longDate, todayIn } from "../lib/dates";
import { clockTime } from "../lib/format";
import { useDocumentTitle } from "../lib/hooks";
import { useApp } from "../state";
import type { Message } from "../types";

interface Entry {
  user: Message;
  replies: Message[];
}

function groupByDay(messages: Message[], tz: string): { date: string; entries: Entry[] }[] {
  const days = new Map<string, Entry[]>();
  let current: Entry | null = null;
  for (const m of messages) {
    const date = localDateOf(m.created_at, tz);
    if (!days.has(date)) days.set(date, []);
    if (m.role === "user") {
      current = { user: m, replies: [] };
      days.get(date)!.push(current);
    } else if (current) {
      current.replies.push(m);
    }
  }
  return [...days.entries()]
    .map(([date, entries]) => ({ date, entries }))
    .filter((d) => d.entries.length > 0)
    .sort((a, b) => b.date.localeCompare(a.date));
}

export function Journal() {
  const { me } = useApp();
  const tz = me?.settings.timezone ?? "Asia/Kolkata";
  const today = todayIn(tz);
  const [from, setFrom] = useState(addDays(today, -6));
  const [to, setTo] = useState(today);
  const [messages, setMessages] = useState<Message[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  useDocumentTitle("Journal");

  useEffect(() => {
    if (!from || !to) return;
    if (from > to) {
      setError("The start date needs to be on or before the end date.");
      return;
    }
    setError(null);
    let cancelled = false;
    api
      .history(from, to)
      .then((r) => !cancelled && setMessages(r.messages))
      .catch((e) => !cancelled && setError(errorText(e)));
    return () => {
      cancelled = true;
    };
  }, [from, to]);

  const groups = useMemo(() => groupByDay(messages ?? [], tz), [messages, tz]);

  return (
    <Page title="Journal" intro="Everything you've written, by day. Only you can see it.">
      <form className="mg-card flex flex-wrap items-end gap-3 p-4" onSubmit={(e) => e.preventDefault()} aria-label="Date range">
        <div>
          <label htmlFor="journal-from" className="label">
            From
          </label>
          <input id="journal-from" data-testid="journal-from" type="date" className="field" value={from} max={to || today} onChange={(e) => setFrom(e.target.value)} />
        </div>
        <div>
          <label htmlFor="journal-to" className="label">
            To
          </label>
          <input id="journal-to" data-testid="journal-to" type="date" className="field" value={to} min={from} max={today} onChange={(e) => setTo(e.target.value)} />
        </div>
      </form>

      <div aria-live="polite" className="mt-5">
        {error && (
          <p role="alert" className="font-semibold">
            {error}
          </p>
        )}
        {!error && messages === null && <p className="text-muted">Loading…</p>}
        {!error && messages !== null && groups.length === 0 && (
          <div className="mg-card p-5">
            <p className="font-serif text-xl font-semibold">No check-ins in these dates.</p>
            <p className="mt-1">Try a wider range, or write something in Chat.</p>
          </div>
        )}
      </div>

      <div className="flex flex-col gap-6">
        {groups.map((g) => (
          <section key={g.date} aria-labelledby={`day-${g.date}`}>
            <h2 id={`day-${g.date}`} className="mb-2 px-1 text-lg font-semibold">
              {longDate(g.date)}
              {g.date === today && <span className="ml-2 font-sans text-sm font-normal text-muted">Today</span>}
            </h2>
            <ol className="flex flex-col gap-3">
              {g.entries.map(({ user, replies }) => (
                <li key={user.id} data-testid="journal-entry" className="mg-card p-4">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="text-sm text-muted">{clockTime(user.created_at, tz)}</span>
                    {user.emotion && <EmotionChip message={user} />}
                    {user.intensity ? <span className="text-sm text-muted">strength {user.intensity}/5</span> : null}
                    {user.crisis_level && user.crisis_level !== "none" && (
                      <span className="text-sm text-muted">Support resources were shown</span>
                    )}
                  </div>
                  <p className="mt-2 whitespace-pre-wrap break-words text-[1.05rem]">{user.text}</p>
                  {replies.map((r) => (
                    <p key={r.id} className="mt-2 whitespace-pre-wrap break-words border-l-2 border-line pl-3 text-[0.95rem] text-muted">
                      <span className="sr-only">MindGuard replied: </span>
                      {r.text}
                    </p>
                  ))}
                </li>
              ))}
            </ol>
          </section>
        ))}
      </div>
    </Page>
  );
}
