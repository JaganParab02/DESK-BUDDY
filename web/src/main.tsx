import React, { useCallback, useEffect, useRef, useState } from "react";
import { createRoot } from "react-dom/client";
import {
  BrowserRouter,
  Routes,
  Route,
  Link,
  NavLink,
  Navigate,
  useLocation,
  useNavigate,
} from "react-router-dom";
import {
  Activity,
  ArrowRight,
  AudioLines,
  Bell,
  Brain,
  CalendarDays,
  ChevronRight,
  House,
  ListTree,
  Menu as MenuIcon,
  Monitor,
  PanelLeftClose,
  RefreshCw,
  Settings,
  ShieldCheck,
  UserRound,
  X,
} from "lucide-react";
import { ApiError, Client, explain, type Account } from "./api/client";
import {
  Brand,
  Button,
  Card,
  Dialog,
  Empty,
  Field,
  Menu,
  Notice,
  Toast,
  Select,
  Skeleton,
  Status,
} from "./ui";
import "./style.css";
import "./workspace/workspace.css";
import {
  useNotifications,
  NotificationCenter,
} from "./workspace/Notifications";
import { Dashboard } from "./workspace/Dashboard";
import { Assistant } from "./workspace/Assistant";
import { Devices, Workflows } from "./workspace/Operations";
import { Memory, SettingsPage } from "./workspace/Memory";
import { Schedules } from "./workspace/Schedules";

const areas = [
  ["Home", House],
  ["Assistant", AudioLines],
  ["Devices", Monitor],
  ["Workflows", ListTree],
  ["Memory", Brain],
  ["Schedules", CalendarDays],
  ["Notifications", Bell],
  ["Settings", Settings],
] as const;
type Session = { account: Account; expires: number };
const pathFor = (name: string) =>
  name === "Home" ? "/" : "/" + name.toLowerCase();
function Signal() {
  return (
    <div className="signal" aria-hidden="true">
      <div className="rings">
        <i />
        <i />
        <i />
        <b>
          <AudioLines />
        </b>
      </div>
    </div>
  );
}
function Auth({
  client,
  onSession,
  notice,
  dismiss,
  theme,
  change,
}: {
  client: Client;
  onSession: (s: Session) => void;
  notice: string;
  dismiss: () => void;
  theme: string;
  change: (t: string) => void;
}) {
  const register = useLocation().pathname === "/register",
    navigate = useNavigate();
  const [policy, setPolicy] = useState<boolean | null>(null),
    [busy, setBusy] = useState(false),
    [error, setError] = useState(""),
    [success, setSuccess] = useState("");
  const pending = useRef<AbortController | null>(null);
  useEffect(() => {
    const ac = new AbortController();
    client
      .request("get", "/auth/policy", { signal: ac.signal })
      .then((p) => setPolicy(p.registration_open))
      .catch(() => {
        if (!ac.signal.aborted) setPolicy(false);
      });
    return () => {
      ac.abort();
      pending.current?.abort();
    };
  }, [client]);
  useEffect(() => {
    pending.current?.abort();
    setBusy(false);
    setError("");
    document.title = (register ? "Create account" : "Sign in") + " · DeskBuddy";
  }, [register]);
  async function submit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (busy) return;
    const form = e.currentTarget;
    const fields = new FormData(form);
    const name = String(fields.get("name")),
      password = String(fields.get("password"));
    const ac = new AbortController();
    pending.current = ac;
    setError("");
    setSuccess("");
    setBusy(true);
    try {
      if (register) {
        await client.register(
          { username: name, email: String(fields.get("email")), password },
          ac.signal,
        );
        form.reset();
        setSuccess("Account created. Sign in to continue.");
        navigate("/login");
      } else {
        const session = await client.signIn(name, password, ac.signal);
        if (!ac.signal.aborted) onSession(session);
      }
    } catch (err) {
      if (!ac.signal.aborted) setError(explain(err));
    } finally {
      if (!ac.signal.aborted) setBusy(false);
    }
  }
  return (
    <main className="auth">
      <section className="intro">
        <Brand />
        <div className="auth-art">
          <Signal />
        </div>
        <div className="intro-copy">
          <h1>
            Your DeskBuddy
            <br />
            workspace.
          </h1>
          <p>One place to connect to your assistant and manage your account.</p>
        </div>
      </section>
      <section className="auth-pane">
        <header>
          <Select value={theme} onChange={change} />
        </header>
        <div className="formwrap">
          <div className="tile">
            <UserRound />
          </div>
          <h2>{register ? "Create your account" : "Welcome back"}</h2>
          <p>
            {register
              ? "Register with this DeskBuddy backend."
              : "Sign in to your personal workspace."}
          </p>
          {notice && <Toast onDismiss={dismiss}>{notice}</Toast>}
          {success && <Notice>{success}</Notice>}
          {error && <Notice error>{error}</Notice>}
          {register && policy === null ? (
            <Skeleton>Checking registration policy...</Skeleton>
          ) : register && !policy ? (
            <Empty title="Registration unavailable">
              Account creation requires an open registration policy.
            </Empty>
          ) : (
            <form key={String(register)} onSubmit={submit}>
              <Field
                label={register ? "Username" : "Username or email"}
                name="name"
                autoComplete="username"
                maxLength={200}
              />
              {register && (
                <Field
                  label="Email"
                  name="email"
                  type="email"
                  autoComplete="email"
                />
              )}
              <Field
                label="Password"
                name="password"
                type="password"
                autoComplete={register ? "new-password" : "current-password"}
                minLength={register ? 10 : 1}
              />
              <Button disabled={busy}>
                {busy
                  ? "Please wait…"
                  : register
                    ? "Create account"
                    : "Sign in"}{" "}
                <ArrowRight size={17} />
              </Button>
            </form>
          )}
          {register ? (
            <Link to="/login">Return to sign in</Link>
          ) : (
            policy && <Link to="/register">Create an account</Link>
          )}
        </div>
      </section>
    </main>
  );
}
function Shell({
  client,
  session,
  logout,
  theme,
  change,
}: {
  client: Client;
  session: Session;
  logout: (msg: string) => void;
  theme: string;
  change: (t: string) => void;
}) {
  const location = useLocation(),
    area = areas.find(([n]) => pathFor(n) === location.pathname)?.[0];
  const notifications = useNotifications(client);
  const [collapsed, fold] = useState(false),
    [drawer, openDrawer] = useState(false),
    [confirm, setConfirm] = useState(false),
    [ending, setEnding] = useState(false);
  const [status, setStatus] = useState<"checking" | "ready" | "offline">(
      "checking",
    ),
    [tick, refresh] = useState(0),
    [stamp, setStamp] = useState("");
  useEffect(() => {
    document.title = (area ?? "Home") + " · DeskBuddy";
    openDrawer(false);
  }, [area]);
  useEffect(() => {
    const ac = new AbortController();
    let busy = false;
    async function check() {
      if (busy) return;
      busy = true;
      try {
        const r = await client.request("get", "/health/ready", {
          signal: ac.signal,
        });
        await client.request("get", "/auth/me", { signal: ac.signal });
        if (!ac.signal.aborted)
          setStatus(
            (r as { status?: string })?.status === "ready"
              ? "ready"
              : "offline",
          );
      } catch {
        if (!ac.signal.aborted) setStatus("offline");
      } finally {
        busy = false;
        if (!ac.signal.aborted)
          setStamp(
            new Date().toLocaleTimeString([], {
              hour: "2-digit",
              minute: "2-digit",
            }),
          );
      }
    }
    void check();
    const timer = setInterval(check, 30000);
    return () => {
      ac.abort();
      clearInterval(timer);
    };
  }, [client, tick]);
  const label =
    status === "ready"
      ? "Connected"
      : status === "offline"
        ? "Unavailable"
        : "Checking";
  function nav() {
    return (
      <nav aria-label="Workspace">
        {areas.map(([name, Icon]) => (
          <NavLink
            key={name}
            end
            to={pathFor(name)}
            title={name}
            aria-label={name}
            onClick={() => openDrawer(false)}
          >
            <Icon size={19} />
            <span>
              {name}
              {name === "Notifications" &&
                !!notifications.feed.data?.unread &&
                " (" + notifications.feed.data.unread + ")"}
            </span>
          </NavLink>
        ))}
      </nav>
    );
  }
  async function end() {
    setEnding(true);
    try {
      await client.logout();
      logout("Signed out on all devices.");
    } catch (e) {
      logout(
        e instanceof ApiError && e.status === 401
          ? "Session expired."
          : "Signed out here. Account-wide sign-out could not be confirmed.",
      );
    }
  }
  if (!area) return <Navigate to="/" replace />;
  return (
    <div className={"shell " + (collapsed ? "collapsed" : "")}>
      <a className="skip" href="#content">
        Skip to content
      </a>
      <aside>
        <Brand />
        {nav()}
        <Button
          className="ghost collapse"
          onClick={() => fold(!collapsed)}
          aria-label={collapsed ? "Expand navigation" : "Collapse navigation"}
        >
          <PanelLeftClose size={18} />
          <span>Collapse sidebar</span>
        </Button>
      </aside>
      <div className="body">
        <header className="top">
          <Button
            className="ghost mobile"
            aria-label="Open navigation"
            onClick={() => openDrawer(true)}
          >
            <MenuIcon />
          </Button>
          <div className="crumb">
            Workspace <ChevronRight size={14} />
            <strong>{area}</strong>
          </div>
          <Status ok={status === "ready"}>{label}</Status>
          <Menu label={session.account.username}>
            <Select value={theme} onChange={change} />
            <Button className="ghost" onClick={() => setConfirm(true)}>
              Sign out
            </Button>
          </Menu>
        </header>
        <main id="content" tabIndex={-1} className="content">
          <h1>{area === "Home" ? "Home" : area}</h1>
          {area === "Home" ? (
            <>
              <div className="hero">
                <div>
                  <h2>Welcome, {session.account.username}.</h2>
                  <Link className="assistant-link" to="/assistant">
                    Talk to your assistant <ArrowRight size={17} />
                  </Link>
                </div>
                <Signal />
              </div>
              <Dashboard client={client} />
              <h2 className="section-title">Workspace status</h2>
              <div className="cards">
                <Card>
                  <div className="card-head">
                    <div className="tile">
                      <Activity />
                    </div>
                    <h3>Backend connection</h3>
                  </div>
                  {status === "checking" ? (
                    <Skeleton />
                  ) : (
                    <Status ok={status === "ready"}>{label}</Status>
                  )}
                  <footer>
                    Last checked {stamp || "—"}
                    <Button
                      className="ghost"
                      aria-label="Check connection"
                      onClick={() => {
                        setStatus("checking");
                        refresh((t) => t + 1);
                      }}
                    >
                      <RefreshCw size={16} />
                    </Button>
                  </footer>
                </Card>
                <Card>
                  <div className="card-head">
                    <div className="tile">
                      <ShieldCheck />
                    </div>
                    <h3>Account session</h3>
                  </div>
                  <strong>{session.account.username}</strong>
                  <footer>
                    Expires at{" "}
                    {new Date(session.expires).toLocaleTimeString([], {
                      hour: "2-digit",
                      minute: "2-digit",
                    })}
                  </footer>
                </Card>
              </div>
            </>
          ) : area === "Devices" ? (
            <Devices client={client} />
          ) : area === "Workflows" ? (
            <Workflows client={client} />
          ) : area === "Schedules" ? (
            <Schedules client={client} />
          ) : area === "Settings" ? (
            <SettingsPage
              client={client}
              name={session.account.username}
              theme={theme}
              change={change}
            />
          ) : area === "Memory" ? (
            <Memory client={client} />
          ) : area === "Notifications" ? (
            <NotificationCenter client={client} state={notifications} />
          ) : null}
          <div hidden={area !== "Assistant"}>
            <Assistant client={client} active={area === "Assistant"} />
          </div>
        </main>
      </div>
      {drawer && (
        <Dialog title="Workspace navigation" onClose={() => openDrawer(false)}>
          <Button
            className="ghost"
            aria-label="Close navigation"
            onClick={() => openDrawer(false)}
          >
            <X />
          </Button>
          {nav()}
        </Dialog>
      )}
      {confirm && (
        <Dialog
          title="Sign out of DeskBuddy?"
          onClose={() => {
            if (!ending) setConfirm(false);
          }}
        >
          <p>This ends your account’s active sessions on all devices.</p>
          <div className="actions">
            <Button
              className="ghost"
              disabled={ending}
              onClick={() => setConfirm(false)}
            >
              Cancel
            </Button>
            <Button disabled={ending} onClick={end}>
              {ending ? "Signing out…" : "Sign out everywhere"}
            </Button>
          </div>
        </Dialog>
      )}
    </div>
  );
}
function App() {
  const [session, setSession] = useState<Session | null>(null),
    [notice, setNotice] = useState(""),
    [theme, setTheme] = useState(() => {
      try {
        return localStorage.getItem("deskbuddy-appearance") || "System";
      } catch {
        return "System";
      }
    });
  const navigate = useNavigate();
  const leave = useCallback(
    (msg: string) => {
      setSession(null);
      setNotice(msg);
      navigate("/login", { replace: true });
    },
    [navigate],
  );
  const expired = useRef(leave);
  expired.current = leave;
  const [client] = useState(
    () =>
      new Client(import.meta.env.VITE_API_BASE || "/api", () =>
        expired.current("Your session expired. Sign in again."),
      ),
  );
  useEffect(() => {
    if (!session) return;
    const timer = setTimeout(
      () => {
        client.reset();
        expired.current("Your session expired. Sign in again.");
      },
      Math.max(0, session.expires - Date.now()),
    );
    return () => clearTimeout(timer);
  }, [session, client]);
  useEffect(() => {
    document.documentElement.dataset.theme = theme;
    try {
      localStorage.setItem("deskbuddy-appearance", theme);
    } catch {
      /* Appearance works without storage. */
    }
  }, [theme]);
  const auth = (
    <Auth
      client={client}
      theme={theme}
      change={setTheme}
      notice={notice}
      dismiss={() => setNotice("")}
      onSession={(s) => {
        setNotice("");
        setSession(s);
        navigate("/", { replace: true });
      }}
    />
  );
  return (
    <Routes>
      <Route
        path="/login"
        element={session ? <Navigate to="/" replace /> : auth}
      />
      <Route
        path="/register"
        element={session ? <Navigate to="/" replace /> : auth}
      />
      <Route
        path="*"
        element={
          session ? (
            <Shell
              client={client}
              session={session}
              logout={leave}
              theme={theme}
              change={setTheme}
            />
          ) : (
            <Navigate to="/login" replace />
          )
        }
      />
    </Routes>
  );
}
createRoot(document.getElementById("root")!).render(
  <BrowserRouter>
    <App />
  </BrowserRouter>,
);
