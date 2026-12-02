import { useEffect, useState } from "react";
import { engine } from "../lib/audioEngine";
import { mmss } from "../lib/format";
import { useEngine } from "../lib/sound";
import { Icon } from "./Icon";

const TIMERS = [2, 5, 10, 20] as const;

/**
 * Always-visible controls while a calming sound is playing or paused, on every page, so a sound
 * started in Chat or the Library can be paused, turned down, put on a sleep timer or stopped from
 * anywhere. Sits above the phone nav bar; at the bottom of the content column on wider screens.
 */
export function MiniPlayer() {
  const st = useEngine();
  const visible = st.playing || st.paused;
  const [, tick] = useState(0);

  // Reserve room for the bar so it never covers page content, the chat composer or toasts.
  useEffect(() => {
    document.documentElement.style.setProperty("--player-h", visible ? "3.75rem" : "0px");
    return () => document.documentElement.style.setProperty("--player-h", "0px");
  }, [visible]);

  useEffect(() => {
    if (!st.timerEndsAt) return;
    const id = window.setInterval(() => tick((n) => n + 1), 1000);
    return () => window.clearInterval(id);
  }, [st.timerEndsAt]);

  if (!visible) return null;
  const remaining = st.timerEndsAt ? Math.max(0, (st.timerEndsAt - Date.now()) / 1000) : null;

  return (
    <div
      data-testid="mini-player"
      role="region"
      aria-label="Sound player"
      className="fixed inset-x-0 bottom-[calc(var(--nav-h-mobile)+env(safe-area-inset-bottom))] z-30 border-t border-line bg-card md:bottom-0 md:left-60"
    >
      <div className="mx-auto flex h-[3.75rem] max-w-content items-center gap-2 px-3 md:px-6">
        <button
          type="button"
          data-testid={st.playing ? "mini-pause" : "mini-play"}
          className="btn-quiet !min-h-[2.5rem] !px-3"
          onClick={() => (st.playing ? void engine.pause() : void engine.resume())}
        >
          <Icon name={st.playing ? "pause" : "play"} size={16} />
          <span className="sr-only">{st.playing ? "Pause" : "Play"}</span>
        </button>
        <p data-testid="mini-label" className="min-w-0 flex-1 truncate text-sm font-semibold">
          {st.label}
          {remaining != null && (
            <span data-testid="mini-remaining" className="ml-2 font-normal tabular-nums text-muted">
              · stops in {mmss(remaining)}
            </span>
          )}
        </p>
        <label className="hidden items-center gap-2 text-sm sm:flex">
          <span className="sr-only">Volume</span>
          <Icon name="volume" size={16} />
          <input
            type="range"
            data-testid="mini-volume"
            min={0}
            max={1}
            step={0.05}
            value={st.master}
            aria-valuetext={`${Math.round(st.master * 100)}%`}
            onChange={(e) => engine.setMaster(Number(e.target.value))}
            className="w-24 accent-[var(--accent)]"
          />
        </label>
        <label className="text-sm">
          <span className="sr-only">Sleep timer</span>
          <select
            data-testid="mini-timer"
            className="rounded-lg border border-field bg-inset px-2 py-1 text-sm"
            value=""
            onChange={(e) => {
              const v = e.target.value;
              if (v === "off") engine.startTimer(null);
              else if (v) engine.startTimer(Number(v));
            }}
          >
            <option value="">{remaining == null ? "Timer" : "Change timer"}</option>
            {TIMERS.map((m) => (
              <option key={m} value={m}>
                {m} min
              </option>
            ))}
            {remaining != null && <option value="off">No timer</option>}
          </select>
        </label>
        <button type="button" data-testid="mini-stop" className="btn-quiet !min-h-[2.5rem] !px-3" onClick={() => engine.stop()}>
          <Icon name="close" size={16} />
          <span className="sr-only">Stop the sound</span>
        </button>
      </div>
    </div>
  );
}
