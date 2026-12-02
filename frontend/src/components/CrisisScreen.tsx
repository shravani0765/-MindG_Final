import { useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { Link } from "react-router-dom";
import { api } from "../api";
import { engine } from "../lib/audioEngine";
import { speaker } from "../lib/tts";
import type { CrisisPayload } from "../types";
import { ResourceList } from "./ResourceList";

const FOCUSABLE =
  'a[href], button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])';

/**
 * Full-screen crisis overlay (design §6.3). Focus stays inside, Escape does nothing, and the
 * only way out is "I'm safe right now" (or following a link to the support page).
 */
export function CrisisScreen({ crisis, onClose }: { crisis: CrisisPayload; onClose: () => void }) {
  const dialogRef = useRef<HTMLDivElement>(null);
  const headingRef = useRef<HTMLHeadingElement>(null);
  const [closing, setClosing] = useState(false);

  // Any calming sound fades out, and none can start while this screen is open: it and the people on
  // it need full attention.
  useEffect(() => {
    engine.block();
    speaker.block();
    return () => {
      engine.unblock();
      speaker.unblock();
    };
  }, []);

  useEffect(() => {
    const root = document.getElementById("root");
    const previouslyFocused = document.activeElement as HTMLElement | null;
    root?.setAttribute("inert", "");
    root?.setAttribute("aria-hidden", "true");
    const prevOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    headingRef.current?.focus();

    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        e.preventDefault();
        e.stopPropagation();
        return;
      }
      if (e.key !== "Tab" || !dialogRef.current) return;
      const items = Array.from(dialogRef.current.querySelectorAll<HTMLElement>(FOCUSABLE));
      if (items.length === 0) return;
      const first = items[0]!;
      const last = items[items.length - 1]!;
      const active = document.activeElement;
      if (e.shiftKey && (active === first || active === headingRef.current || !dialogRef.current.contains(active))) {
        e.preventDefault();
        last.focus();
      } else if (!e.shiftKey && (active === last || !dialogRef.current.contains(active))) {
        e.preventDefault();
        first.focus();
      }
    };
    // If focus somehow escapes (e.g. a click on the backdrop), pull it back in.
    const onFocusIn = (e: FocusEvent) => {
      if (dialogRef.current && !dialogRef.current.contains(e.target as Node)) headingRef.current?.focus();
    };
    document.addEventListener("keydown", onKey, true);
    document.addEventListener("focusin", onFocusIn);
    return () => {
      document.removeEventListener("keydown", onKey, true);
      document.removeEventListener("focusin", onFocusIn);
      root?.removeAttribute("inert");
      root?.removeAttribute("aria-hidden");
      document.body.style.overflow = prevOverflow;
      if (previouslyFocused && document.contains(previouslyFocused)) previouslyFocused.focus();
    };
  }, []);

  const imSafe = async () => {
    setClosing(true);
    try {
      await api.crisisAck();
    } catch {
      // The user's word is what matters here; never trap them behind a network error.
    }
    onClose();
  };

  const urgent = crisis.level === "urgent";

  return createPortal(
    <div
      ref={dialogRef}
      role="alertdialog"
      aria-modal="true"
      aria-labelledby="crisis-title"
      aria-describedby="crisis-desc"
      data-testid="crisis-screen"
      className="fixed inset-0 z-[100] overflow-y-auto bg-card text-ink"
    >
      <div className="mx-auto flex min-h-full w-full max-w-xl flex-col px-5 pb-10 pt-8 md:pt-14">
        <h2 id="crisis-title" ref={headingRef} tabIndex={-1} className="text-[1.9rem] font-semibold outline-none">
          You don't have to go through this alone.
        </h2>
        <div id="crisis-desc" className="mt-3 space-y-2 text-[1.05rem]">
          <p>
            Thank you for telling me. What you're feeling matters, and you deserve support from a real person right now.
          </p>
          <p className="font-semibold">
            MindGuard is an app. It can't contact anyone for you or guarantee a response, but the people below can help
            now.
          </p>
          {urgent && <p>If you might act on these thoughts or you're in danger, call emergency services now.</p>}
        </div>

        <section aria-label="People you can call now" className="mt-6">
          <ResourceList resources={crisis.resources} order={urgent ? "urgent" : "concern"} primaryRed testid="crisis-resource" />
        </section>

        <div className="mt-6 rounded-2xl bg-soft p-4">
          <h3 className="font-sans text-base font-semibold">Reach someone you trust, now</h3>
          <p className="mt-1">
            A friend, family member, roommate or mentor. You can keep it simple: "I'm not okay. Can you stay with me for
            a bit?" If you can, don't stay alone right now.
          </p>
        </div>

        <p className="mt-5">
          <Link to="/support" className="link">
            See all support options
          </Link>
        </p>

        <div className="mt-8 border-t border-line pt-6">
          <button type="button" data-testid="crisis-safe" className="btn-quiet w-full sm:w-auto" onClick={imSafe} disabled={closing}>
            {closing ? "Closing…" : "I'm safe right now"}
          </button>
          <p className="mt-2 text-sm text-muted">These numbers stay one tap away under "Support numbers".</p>
        </div>
      </div>
    </div>,
    document.body,
  );
}
