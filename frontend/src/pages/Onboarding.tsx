import { useEffect, useRef, useState, type ReactNode } from "react";
import { Link, Navigate, useNavigate } from "react-router-dom";
import { api, errorText } from "../api";
import { Disclaimer } from "../components/Disclaimer";
import { Mark } from "../components/Icon";
import { browserCountry, browserTimeZone } from "../lib/dates";
import { useDocumentTitle } from "../lib/hooks";
import { onboarding, useApp } from "../state";
import type { PrivacyNotice } from "../types";

/** Centred single-column frame for the signed-out screens. */
export function OnboardingFrame({ children, step }: { children: ReactNode; step?: string }) {
  return (
    <div className="mx-auto flex min-h-dvh w-full max-w-lg flex-col px-4 pb-8 pt-6 md:pt-14">
      <div className="mb-6 flex items-center justify-between">
        <Link to="/" className="flex items-center gap-2 rounded-full pr-2 font-serif text-lg font-semibold">
          <Mark size={28} />
          MindGuard
        </Link>
        {step && <span className="text-sm text-muted">{step}</span>}
      </div>
      <main id="main" className="flex flex-1 flex-col">
        {children}
      </main>
    </div>
  );
}

export function Welcome() {
  const { me } = useApp();
  useDocumentTitle("");
  if (me) return <Navigate to="/home" replace />;
  return (
    <OnboardingFrame>
      <div className="mg-card p-6 md:p-8">
        <h1 className="text-[2rem] font-semibold leading-tight md:text-[2.4rem]">A quiet place to check in with yourself.</h1>
        <p className="mt-3 text-[1.05rem]">
          Write a line about your day. MindGuard notices how you seem to be feeling, keeps a private mood history, and
          suggests one small thing that might help.
        </p>
        <ul className="mt-5 space-y-2 text-[0.95rem]">
          <li className="flex gap-2">
            <span aria-hidden="true" className="mg-decor mt-2 h-2 w-2 shrink-0 rounded-full bg-positive ring-1 ring-[var(--line-strong)]" />
            No name needed. You can stay anonymous.
          </li>
          <li className="flex gap-2">
            <span aria-hidden="true" className="mg-decor mt-2 h-2 w-2 shrink-0 rounded-full bg-positive ring-1 ring-[var(--line-strong)]" />
            Your check-ins are encrypted, and you can download or delete them any time.
          </li>
          <li className="flex gap-2">
            <span aria-hidden="true" className="mg-decor mt-2 h-2 w-2 shrink-0 rounded-full bg-positive ring-1 ring-[var(--line-strong)]" />
            Nothing leaves this service unless you switch it on.
          </li>
        </ul>
        <div className="mt-7 flex flex-col gap-3 sm:flex-row sm:items-center">
          <Link to="/age" data-testid="start-button" className="btn-primary">
            Get started
          </Link>
          <Link to="/login" data-testid="login-link" className="btn-quiet">
            I already have an account
          </Link>
        </div>
      </div>
      <div className="mt-5 px-1">
        <Disclaimer withLink={false} />
      </div>
      <p className="mt-2 px-1 text-sm">
        India: Tele-MANAS{" "}
        <a href="tel:14416" className="link">
          14416
        </a>{" "}
        (24x7, free) · Emergency{" "}
        <a href="tel:112" className="link">
          112
        </a>
      </p>
    </OnboardingFrame>
  );
}

export function AgeGate() {
  const { me } = useApp();
  const navigate = useNavigate();
  const [under18, setUnder18] = useState(false);
  const headingRef = useRef<HTMLHeadingElement>(null);
  useDocumentTitle(under18 ? "Support" : "Your age");

  useEffect(() => {
    if (under18) headingRef.current?.focus();
  }, [under18]);

  if (me) return <Navigate to="/home" replace />;

  if (under18) {
    return (
      <OnboardingFrame>
        <section data-testid="under18-screen" className="mg-card p-6 md:p-8" aria-labelledby="u18-title">
          <h1 id="u18-title" ref={headingRef} tabIndex={-1} className="text-[1.8rem] font-semibold outline-none">
            Thank you for being honest.
          </h1>
          <p className="mt-3">
            This version of MindGuard is for adults, so we can't create an account for you. That isn't because what
            you're feeling matters any less. It matters a lot.
          </p>
          <p className="mt-3">
            Talking to a trusted adult can really help: a parent, a relative, a teacher, a school counsellor or a doctor.
            You don't have to have the right words. "I've been finding things hard lately" is enough to start.
          </p>
          <div className="mt-5 rounded-2xl border border-line bg-inset p-4">
            <h2 className="font-sans text-base font-semibold">Tele-MANAS (Government of India)</h2>
            <p className="text-sm text-muted">Free, confidential, 24x7, in 20 languages</p>
            <div className="mt-3 flex flex-col gap-2 sm:flex-row">
              <a href="tel:14416" className="btn-primary min-h-[3.25rem] text-lg">
                Call 14416
              </a>
              <a href="tel:18008914416" className="btn-quiet min-h-[3.25rem]">
                Or 1-800-891-4416
              </a>
            </div>
          </div>
          <p className="mt-4">
            If you are in danger right now, call{" "}
            <a href="tel:112" className="link">
              112
            </a>
            .
          </p>
          <button type="button" className="btn-quiet mt-6" onClick={() => setUnder18(false)}>
            Back
          </button>
        </section>
      </OnboardingFrame>
    );
  }

  return (
    <OnboardingFrame step="Step 1 of 3">
      <section className="mg-card p-6 md:p-8" aria-labelledby="age-title">
        <h1 id="age-title" className="text-[1.8rem] font-semibold">
          Are you 18 or older?
        </h1>
        <p className="mt-2">This version of MindGuard is for adults. We only store that you confirmed you're 18+, never your age.</p>
        <div className="mt-6 flex flex-col gap-3 sm:flex-row">
          <button
            type="button"
            data-testid="age-yes"
            className="btn-primary"
            onClick={() => {
              onboarding.confirmAge();
              navigate("/consent");
            }}
          >
            Yes, I'm 18 or older
          </button>
          <button type="button" data-testid="age-no" className="btn-quiet" onClick={() => setUnder18(true)}>
            No, I'm under 18
          </button>
        </div>
      </section>
    </OnboardingFrame>
  );
}

export function Consent() {
  const { me, meta } = useApp();
  const navigate = useNavigate();
  const [notice, setNotice] = useState<PrivacyNotice | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [accepted, setAccepted] = useState(false);
  const [llm, setLlm] = useState(false);
  useDocumentTitle("Privacy notice");

  useEffect(() => {
    api
      .notice()
      .then(setNotice)
      .catch((e) => setError(errorText(e)));
  }, []);

  if (me) return <Navigate to="/home" replace />;
  if (!onboarding.ageConfirmed()) return <Navigate to="/age" replace />;

  return (
    <OnboardingFrame step="Step 2 of 3">
      <section className="mg-card p-6 md:p-8" aria-labelledby="notice-title">
        <h1 id="notice-title" className="text-[1.8rem] font-semibold">
          {notice?.title ?? "Privacy notice"}
        </h1>
        {notice ? (
          <>
            <p className="mt-2">{notice.summary}</p>
            <div className="mt-4 max-h-[46vh] space-y-4 overflow-y-auto rounded-2xl border border-line bg-inset p-4" tabIndex={0} aria-label="Privacy notice text">
              {notice.sections.map((s) => (
                <div key={s.heading}>
                  <h2 className="font-sans text-base font-semibold">{s.heading}</h2>
                  <p className="mt-0.5 text-[0.95rem]">{s.body}</p>
                </div>
              ))}
              <p className="text-sm text-muted">
                Version {notice.version} · Grievance contact: {notice.grievance_contact}
              </p>
            </div>
          </>
        ) : (
          <p className="mt-3 text-muted">{error ?? "Loading the notice…"}</p>
        )}

        <form
          className="mt-5 space-y-4"
          onSubmit={(e) => {
            e.preventDefault();
            if (!accepted) return;
            onboarding.accept(llm && !!meta?.llm_available);
            navigate("/signup");
          }}
        >
          <label className="flex items-start gap-3">
            <input
              type="checkbox"
              data-testid="consent-checkbox"
              className="mt-1 h-5 w-5 shrink-0"
              checked={accepted}
              onChange={(e) => setAccepted(e.target.checked)}
              required
            />
            <span>
              <span className="font-semibold">I have read the privacy notice and agree</span> to MindGuard storing my
              check-ins to run the features above. <span className="text-muted">(Required)</span>
            </span>
          </label>

          {meta?.llm_available && (
            <label className="flex items-start gap-3 rounded-2xl bg-soft p-3">
              <input
                type="checkbox"
                data-testid="llm-consent-checkbox"
                className="mt-1 h-5 w-5 shrink-0"
                checked={llm}
                onChange={(e) => setLlm(e.target.checked)}
              />
              <span>
                <span className="font-semibold">Optional: turn on AI replies.</span>{" "}
                <span className="text-[0.95rem]">{notice?.llm_disclosure}</span>{" "}
                <span className="text-muted">(Off unless you tick this.)</span>
              </span>
            </label>
          )}

          <div className="flex flex-col gap-3 pt-1 sm:flex-row">
            <button type="submit" data-testid="consent-continue" className="btn-primary" disabled={!accepted || !notice}>
              Continue
            </button>
            <Link to="/age" className="btn-quiet">
              Back
            </Link>
          </div>
        </form>
      </section>
    </OnboardingFrame>
  );
}

function onboardingBody(consentVersion: string, llm: boolean, countries: Record<string, string> | undefined) {
  const guess = browserCountry();
  const country = guess && countries && guess in countries ? guess : "IN";
  return {
    age_confirmed: true as const,
    consent_version: consentVersion,
    llm_consent: llm,
    timezone: browserTimeZone(),
    country,
  };
}

export function SignUp() {
  const { me, meta, setMe } = useApp();
  const navigate = useNavigate();
  const [code, setCode] = useState<string | null>(null);
  const [copied, setCopied] = useState(false);
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const codeHeading = useRef<HTMLHeadingElement>(null);
  useDocumentTitle(code ? "Your recovery code" : "Create your space");

  useEffect(() => {
    if (code) codeHeading.current?.focus();
  }, [code]);

  const consent = onboarding.consent();
  if (me && !code) return <Navigate to="/home" replace />;
  if (!code) {
    if (!onboarding.ageConfirmed()) return <Navigate to="/age" replace />;
    if (!consent) return <Navigate to="/consent" replace />;
  }

  const version = meta?.consent_version ?? "2026-11-30";

  const anonymous = async () => {
    setBusy(true);
    setError(null);
    try {
      const res = await api.anonymous(onboardingBody(version, consent?.llm ?? false, meta?.countries));
      setCode(res.recovery_code);
      setMe(res.user);
    } catch (e) {
      setError(errorText(e));
    } finally {
      setBusy(false);
    }
  };

  const register = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const res = await api.register({ ...onboardingBody(version, consent?.llm ?? false, meta?.countries), email, password });
      onboarding.clear();
      setMe(res.user);
      navigate("/home", { replace: true });
    } catch (e) {
      setError(errorText(e));
    } finally {
      setBusy(false);
    }
  };

  if (code) {
    return (
      <OnboardingFrame>
        <section className="mg-card p-6 md:p-8" aria-labelledby="code-title">
          <h1 id="code-title" ref={codeHeading} tabIndex={-1} className="text-[1.8rem] font-semibold outline-none">
            Save your recovery code
          </h1>
          <p className="mt-2">
            This is the only way back into your anonymous account on another device or after you log out. We can't show
            it again or reset it.
          </p>
          <p
            data-testid="recovery-code"
            className="mt-5 select-all rounded-2xl border-2 border-dashed border-field bg-inset px-4 py-4 text-center font-mono text-[1.35rem] font-bold tracking-[0.08em] sm:text-2xl"
          >
            {code}
          </p>
          <div className="mt-4 flex flex-col gap-3 sm:flex-row">
            <button
              type="button"
              className="btn-quiet"
              onClick={async () => {
                try {
                  await navigator.clipboard.writeText(code);
                  setCopied(true);
                } catch {
                  setCopied(false);
                  setError("Couldn't copy automatically. Please select the code and copy it, or write it down.");
                }
              }}
            >
              {copied ? "Copied" : "Copy code"}
            </button>
            <button
              type="button"
              data-testid="recovery-saved"
              className="btn-primary"
              onClick={() => {
                onboarding.clear();
                navigate("/home", { replace: true });
              }}
            >
              I've saved it
            </button>
          </div>
          <p className="mt-3 min-h-[1.5rem] text-sm" aria-live="polite">
            {copied ? "Copied to your clipboard." : error}
          </p>
        </section>
      </OnboardingFrame>
    );
  }

  return (
    <OnboardingFrame step="Step 3 of 3">
      <section className="mg-card p-6 md:p-8" aria-labelledby="signup-title">
        <h1 id="signup-title" className="text-[1.8rem] font-semibold">
          Create your space
        </h1>
        <p className="mt-2">The quickest way in: no email, no name. You'll get a recovery code to keep.</p>
        <button type="button" data-testid="signup-anonymous" className="btn-primary mt-5 w-full sm:w-auto" onClick={anonymous} disabled={busy}>
          Continue anonymously
        </button>

        <div className="my-6 flex items-center gap-3 text-sm text-muted">
          <span className="h-px flex-1 bg-[var(--line)]" />
          or use an email
          <span className="h-px flex-1 bg-[var(--line)]" />
        </div>

        <form onSubmit={register} className="space-y-4">
          <div>
            <label htmlFor="su-email" className="label">
              Email
            </label>
            <input
              id="su-email"
              data-testid="signup-email"
              type="email"
              autoComplete="email"
              className="field"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              required
            />
          </div>
          <div>
            <label htmlFor="su-password" className="label">
              Password
            </label>
            <input
              id="su-password"
              data-testid="signup-password"
              type="password"
              autoComplete="new-password"
              className="field"
              minLength={8}
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              aria-describedby="su-password-hint"
              required
            />
            <p id="su-password-hint" className="mt-1 text-sm text-muted">
              At least 8 characters.
            </p>
          </div>
          <button type="submit" data-testid="signup-submit" className="btn-quiet" disabled={busy}>
            Create account with email
          </button>
        </form>
        {error && (
          <p role="alert" className="mt-4 font-semibold">
            {error}
          </p>
        )}
      </section>
    </OnboardingFrame>
  );
}

export function Login() {
  const { me, setMe } = useApp();
  const navigate = useNavigate();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [code, setCode] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  useDocumentTitle("Log in");

  if (me) return <Navigate to="/home" replace />;

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    const body = code.trim() ? { recovery_code: code.trim() } : email.trim() && password ? { email: email.trim(), password } : null;
    if (!body) {
      setError("Enter your email and password, or your recovery code.");
      return;
    }
    setBusy(true);
    try {
      const res = await api.login(body);
      setMe(res.user);
      navigate("/home", { replace: true });
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  };

  return (
    <OnboardingFrame>
      <section className="mg-card p-6 md:p-8" aria-labelledby="login-title">
        <h1 id="login-title" className="text-[1.8rem] font-semibold">
          Welcome back
        </h1>
        <form onSubmit={submit} className="mt-5 space-y-4" noValidate>
          <fieldset className="space-y-4">
            <legend className="font-semibold">With email</legend>
            <div>
              <label htmlFor="li-email" className="label">
                Email
              </label>
              <input
                id="li-email"
                data-testid="login-email"
                type="email"
                autoComplete="email"
                className="field"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
              />
            </div>
            <div>
              <label htmlFor="li-password" className="label">
                Password
              </label>
              <input
                id="li-password"
                data-testid="login-password"
                type="password"
                autoComplete="current-password"
                className="field"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
              />
            </div>
          </fieldset>
          <div className="flex items-center gap-3 text-sm text-muted">
            <span className="h-px flex-1 bg-[var(--line)]" />
            or
            <span className="h-px flex-1 bg-[var(--line)]" />
          </div>
          <div>
            <label htmlFor="li-code" className="label">
              Recovery code (anonymous accounts)
            </label>
            <input
              id="li-code"
              data-testid="login-code"
              type="text"
              autoComplete="off"
              autoCapitalize="characters"
              spellCheck={false}
              placeholder="XXXX-XXXX-XXXX-XXXX"
              className="field font-mono tracking-wider"
              value={code}
              onChange={(e) => setCode(e.target.value)}
            />
          </div>
          <div className="flex flex-col gap-3 pt-1 sm:flex-row sm:items-center">
            <button type="submit" data-testid="login-submit" className="btn-primary" disabled={busy}>
              {busy ? "Logging in…" : "Log in"}
            </button>
            <Link to="/" className="btn-quiet">
              Back
            </Link>
          </div>
          {error && (
            <p role="alert" className="font-semibold">
              {error}
            </p>
          )}
        </form>
      </section>
    </OnboardingFrame>
  );
}
