import { useEffect } from "react";
import { Link, NavLink, Outlet, useLocation } from "react-router-dom";
import { engine } from "../lib/audioEngine";
import { speaker } from "../lib/tts";
import { useApp } from "../state";
import { Icon, Mark } from "./Icon";
import { MiniPlayer } from "./MiniPlayer";
import { releaseComfort } from "../lib/comfort";
import { useComfortThemeOn } from "../lib/comfortTheme";

const NAV = [
  { to: "/home", label: "Home", icon: "home", testid: "nav-home" },
  { to: "/chat", label: "Chat", icon: "chat", testid: "nav-chat" },
  { to: "/dashboard", label: "Dashboard", icon: "chart", testid: "nav-dashboard" },
  { to: "/journal", label: "Journal", icon: "journal", testid: "nav-journal" },
  { to: "/library", label: "Library", icon: "library", testid: "nav-library" },
  { to: "/settings", label: "Settings", icon: "settings", testid: "nav-settings" },
] as const;

/**
 * Signed-in layout. One <nav> serves both sizes: a bottom bar on phones and a side rail from
 * 768px up, so every nav test id exists exactly once.
 */
export function Layout() {
  const { me } = useApp();
  // The account's sound defaults follow it to any device. One effect each, so changing the timer
  // never resets a volume the user has just set on the mini-player.
  const volume = me?.settings.sound_volume;
  const timer = me?.settings.sound_timer;
  useEffect(() => {
    if (volume != null) engine.setMaster(volume);
  }, [volume]);
  useEffect(() => {
    engine.setDefaultTimer(timer || null);
  }, [timer]);
  // Speech belongs to a message on the page, and so does its Stop button: leaving the page stops it.
  // (Calming sounds carry on; the mini-player controls them everywhere.)
  const { pathname } = useLocation();
  useEffect(() => () => speaker.stop(), [pathname]);
  return (
    <div className="md:flex md:min-h-dvh">
      <a href="#main" className="sr-only-focusable fixed left-2 top-2 z-50 rounded-full bg-accent px-4 py-2 text-on-accent">
        Skip to content
      </a>

      <header className="flex h-[var(--top-h)] items-center justify-between px-4 md:hidden">
        <Link to="/home" className="flex items-center gap-2 rounded-full pr-2 font-serif text-lg font-semibold">
          <Mark size={26} />
          MindGuard
        </Link>
        <Link to="/support" className="link text-sm">
          Get support
        </Link>
      </header>

      <nav
        aria-label="Main"
        className="fixed inset-x-0 bottom-0 z-30 border-t border-line bg-navbg pb-[env(safe-area-inset-bottom)] md:sticky md:top-0 md:flex md:h-dvh md:w-60 md:shrink-0 md:flex-col md:border-r md:border-t-0 md:bg-transparent md:px-4 md:py-6 md:pb-6"
      >
        <Link to="/home" className="mb-8 hidden items-center gap-2.5 rounded-full px-2 font-serif text-xl font-semibold md:flex">
          <Mark size={30} />
          MindGuard
        </Link>
        <ul className="grid h-[var(--nav-h-mobile)] grid-cols-6 md:flex md:h-auto md:flex-col md:gap-1">
          {NAV.map((item) => (
            <li key={item.to} className="flex">
              <NavLink
                to={item.to}
                data-testid={item.testid}
                className={({ isActive }) =>
                  [
                    "flex w-full flex-col items-center justify-center gap-0.5 rounded-xl text-[11px] font-semibold leading-tight",
                    "md:flex-row md:justify-start md:gap-3 md:px-3 md:py-2.5 md:text-[15px]",
                    isActive ? "text-ink md:bg-card md:shadow-[var(--shadow)]" : "text-muted hover:text-ink",
                  ].join(" ")
                }
              >
                {({ isActive }) => (
                  <>
                    <span
                      className={[
                        "flex h-7 w-11 items-center justify-center rounded-full md:h-auto md:w-auto",
                        isActive ? "bg-soft md:bg-transparent" : "",
                      ].join(" ")}
                    >
                      <Icon name={item.icon} size={21} />
                    </span>
                    <span>{item.label}</span>
                  </>
                )}
              </NavLink>
            </li>
          ))}
        </ul>
        <div className="mt-auto hidden px-3 md:block">
          <Link to="/support" className="link text-sm">
            Talk to a counsellor
          </Link>
        </div>
      </nav>

      <main
        id="main"
        tabIndex={-1}
        className="min-w-0 flex-1 pb-[calc(var(--nav-h)+var(--player-h)+env(safe-area-inset-bottom))] outline-none md:pb-[var(--player-h)]"
      >
        <ModelsBanner />
        <ComfortBar />
        <Outlet />
      </main>
      <MiniPlayer />
    </div>
  );
}

/**
 * Development only (demo mode): says plainly when the trained models are missing, because the app
 * then runs on a keyword list for emotions and on patterns for crisis detection, and testing it in
 * that state is misleading.
 */
function ModelsBanner() {
  const { meta } = useApp();
  const m = meta?.models;
  if (!meta?.demo_mode || !m || (m.emotion === "trained" && m.crisis === "classifier")) return null;
  const parts = [
    m.emotion === "keyword" && "emotions are read from a keyword list",
    m.crisis !== "classifier" && `crisis detection is on its fallback (${m.crisis === "semantic" ? "patterns and similarity" : "patterns only"})`,
  ].filter(Boolean);
  const what = parts.join(" and ");
  return (
    <div role="status" data-testid="models-banner" className="mx-4 mt-3 rounded-xl border-2 border-dashed border-[var(--line-strong)] bg-soft px-4 py-3 text-sm md:mx-8">
      <p className="font-semibold">Running without the trained models.</p>
      <p className="mt-0.5">
        {what.charAt(0).toUpperCase() + what.slice(1)}, so results here are not what the real app does. Run{" "}
        <code className="rounded bg-[var(--line)] px-1">make models</code> (needs{" "}
        <code className="rounded bg-[var(--line)] px-1">gh auth login</code>), then restart. See docs/SETUP.md.
      </p>
    </div>
  );
}

/** Standard page frame: a centred column with a heading. */
export function Page({
  title,
  intro,
  children,
  wide = false,
  titleId,
}: {
  title: string;
  intro?: React.ReactNode;
  children: React.ReactNode;
  wide?: boolean;
  titleId?: string;
}) {
  return (
    <div className={`mx-auto w-full px-4 pb-10 pt-2 md:px-8 md:pt-10 ${wide ? "max-w-wide" : "max-w-content"}`}>
      <h1 id={titleId} className="text-[1.75rem] font-semibold md:text-[2.1rem]">
        {title}
      </h1>
      {intro && <div className="mt-1 text-muted">{intro}</div>}
      <div className="mt-5">{children}</div>
    </div>
  );
}

/** While comfort mode has the amber colours on, a way back from any page (lib/comfortTheme.ts). */
function ComfortBar() {
  const { me } = useApp();
  const on = useComfortThemeOn();
  if (!on || !me) return null;
  return (
    <div data-testid="comfort-bar" role="status" className="mx-4 mt-3 flex flex-wrap items-center justify-between gap-2 rounded-2xl bg-soft px-4 py-2 text-sm md:mx-8">
      <span>Softer colours for now (comfort mode).</span>
      <button type="button" data-testid="comfort-bar-release" className="link" onClick={() => releaseComfort(me.settings.theme)}>
        Back to my usual colours
      </button>
    </div>
  );
}
