import { useEffect } from "react";
import { Navigate, Outlet, Route, Routes } from "react-router-dom";
import { Layout } from "./components/Layout";
import { Mark } from "./components/Icon";
import { Chat } from "./pages/Chat";
import { Home } from "./pages/Home";
import { AgeGate, Consent, Login, SignUp, Welcome } from "./pages/Onboarding";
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
        <Route element={<RequireAuth />}>
          <Route path="/home" element={<Home />} />
          <Route path="/chat" element={<Chat />} />
        </Route>
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </div>
  );
}
