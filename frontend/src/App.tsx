import { useEffect } from "react";
import { Navigate, Outlet, Route, Routes } from "react-router-dom";
import { Layout } from "./components/Layout";
import { Mark } from "./components/Icon";
import { Chat } from "./pages/Chat";
import { Counsellor } from "./pages/Counsellor";
import { Dashboard } from "./pages/Dashboard";
import { Exercise } from "./pages/Exercise";
import { Home } from "./pages/Home";
import { Journal } from "./pages/Journal";
import { Library } from "./pages/Library";
import { AgeGate, Consent, Login, OnboardingFrame, SignUp, Welcome } from "./pages/Onboarding";
import { Settings } from "./pages/Settings";
import { useApp } from "./state";

function Booting() {
  return (
    <div className="flex min-h-dvh items-center justify-center" role="status">
      <span className="flex items-center gap-2 font-serif text-lg text-ink">
        <Mark size={28} />
        Loading MindGuard…
      </span>
    </div>
  );
}

/** Signed-in area: no session means back to Welcome. */
function RequireAuth() {
  const { me, booting, probed, probe } = useApp();
  const needsProbe = !me && !probed;
  useEffect(() => {
    if (needsProbe && !booting) void probe();
  }, [needsProbe, booting, probe]);
  if (booting || needsProbe) return <Booting />;
  if (!me) return <Navigate to="/" replace />;
  return <Layout />;
}

/** The counsellor page is reachable signed in (with nav) or signed out (plain frame). */
function SupportRoute() {
  const { me, booting } = useApp();
  if (booting) return <Booting />;
  if (me) return <Layout />;
  return (
    <OnboardingFrame>
      <Outlet />
    </OnboardingFrame>
  );
}

function PublicOnly() {
  const { booting } = useApp();
  if (booting) return <Booting />;
  return <Outlet />;
}

export function App() {
  return (
    <div data-testid="app-shell" className="min-h-dvh bg-shell text-ink">
      <Routes>
        <Route element={<PublicOnly />}>
          <Route path="/" element={<Welcome />} />
          <Route path="/age" element={<AgeGate />} />
          <Route path="/consent" element={<Consent />} />
          <Route path="/signup" element={<SignUp />} />
          <Route path="/login" element={<Login />} />
        </Route>
        <Route element={<SupportRoute />}>
          <Route path="/support" element={<Counsellor />} />
        </Route>
        <Route element={<RequireAuth />}>
          <Route path="/home" element={<Home />} />
          <Route path="/chat" element={<Chat />} />
          <Route path="/dashboard" element={<Dashboard />} />
          <Route path="/journal" element={<Journal />} />
          <Route path="/library" element={<Library />} />
          <Route path="/exercise/:id" element={<Exercise />} />
          <Route path="/settings" element={<Settings />} />
        </Route>
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </div>
  );
}
