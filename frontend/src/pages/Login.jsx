import { useState } from "react";
import { Navigate } from "react-router-dom";
import { QRCodeSVG } from "qrcode.react";
import { useAuth } from "../auth/AuthContext";
import { KeyRound, LogOut, Mail, MessageCircle, PhoneCall, ShieldCheck, Smartphone } from "lucide-react";
import { Button, ErrorBox, Field, Input } from "../components/ui";
import logo from "../assets/logo.svg";
import heroArt from "../assets/illustrations/credit-hero.svg";
import secureArt from "../assets/illustrations/secure.svg";

const POINTS = [
  { icon: MessageCircle, text: "Customers get their CIBIL or CRIF report right on WhatsApp" },
  { icon: PhoneCall, text: "Follow up unpaid reports with notes and reminders" },
  { icon: ShieldCheck, text: "Personal details stay masked; every reveal is audited" },
];

function Shell({ title, subtitle, art, children }) {
  return (
    <div className="flex min-h-screen bg-white">
      <div className="relative hidden w-[46%] flex-col justify-between overflow-hidden bg-gradient-to-br from-brand-700 via-brand-800 to-brand-950 p-10 text-white lg:flex">
        <div className="flex items-center gap-2.5">
          <img src={logo} alt="" className="h-9 w-9 rounded-xl ring-2 ring-white/20" />
          <span className="text-base font-bold">CIBIL Admin</span>
        </div>
        <img src={heroArt} alt="" className="mx-auto w-full max-w-md drop-shadow-2xl" />
        <ul className="space-y-3">
          {POINTS.map(({ icon: Icon, text }) => (
            <li key={text} className="flex items-center gap-3 text-sm text-brand-50">
              <span className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-white/10">
                <Icon className="h-4 w-4" aria-hidden="true" />
              </span>
              {text}
            </li>
          ))}
        </ul>
      </div>
      <div className="flex flex-1 items-center justify-center bg-slate-50 p-4 sm:p-8 lg:bg-white">
        <div className="w-full max-w-sm rounded-2xl bg-white p-6 shadow-card ring-1 ring-slate-200 sm:p-8 lg:shadow-none lg:ring-0">
          <div className="mb-6 flex items-center gap-2.5 lg:hidden">
            <img src={logo} alt="" className="h-9 w-9" />
            <span className="text-base font-bold text-slate-900">CIBIL Admin</span>
          </div>
          {art && <img src={art} alt="" className="mb-4 h-24" />}
          <h1 className="text-2xl font-bold tracking-tight text-slate-900">{title}</h1>
          {subtitle && <p className="mb-6 mt-1 text-sm text-slate-500">{subtitle}</p>}
          {!subtitle && <div className="mb-6" />}
          {children}
        </div>
      </div>
    </div>
  );
}

export function Login() {
  const { session, login } = useAuth();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);

  if (session?.fully_authenticated) return <Navigate to="/" replace />;
  if (session) return <Navigate to="/2fa" replace />;

  const submit = async (e) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await login(email, password);
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  };

  return (
    <Shell title="Welcome back" subtitle="Sign in with your staff account to continue.">
      <form onSubmit={submit} className="space-y-4">
        <Field label="Email">
          <Input
            icon={Mail}
            type="email"
            placeholder="you@company.com"
            autoComplete="username"
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            required
          />
        </Field>
        <Field label="Password">
          <Input
            icon={KeyRound}
            type="password"
            autoComplete="current-password"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            required
          />
        </Field>
        <ErrorBox error={error} />
        <Button type="submit" size="lg" className="w-full" disabled={busy} loading={busy}>
          {busy ? "Signing in…" : "Sign in"}
        </Button>
      </form>
    </Shell>
  );
}

export function TwoFactor() {
  const { session, verify, startSetup, confirmSetup, logout } = useAuth();
  const [token, setToken] = useState("");
  const [otpauth, setOtpauth] = useState(null);
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);

  if (!session) return <Navigate to="/login" replace />;
  if (session.fully_authenticated) return <Navigate to="/" replace />;
  const enrolling = !session.two_factor?.enrolled;

  const run = async (fn) => {
    setBusy(true);
    setError(null);
    try {
      await fn();
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  };

  const codeForm = (onSubmit) => (
    <form
      onSubmit={(e) => {
        e.preventDefault();
        run(() => onSubmit(token));
      }}
      className="space-y-4"
    >
      <Field label="6-digit code from your authenticator app">
        <Input
          icon={Smartphone}
          className="text-center font-mono text-lg tracking-[0.5em]"
          placeholder="••••••"
          inputMode="numeric"
          autoComplete="one-time-code"
          pattern="\d{6}"
          maxLength={6}
          value={token}
          onChange={(e) => setToken(e.target.value.replace(/\D/g, ""))}
          required
          autoFocus
        />
      </Field>
      <ErrorBox error={error} />
      <Button type="submit" size="lg" className="w-full" disabled={busy || token.length !== 6} loading={busy}>
        {busy ? "Checking…" : "Continue"}
      </Button>
    </form>
  );

  return (
    <Shell
      title={enrolling ? "Set up two-factor authentication" : "Two-factor authentication"}
      subtitle={
        enrolling ? undefined : "Open your authenticator app and type the 6-digit code it shows right now."
      }
      art={secureArt}
    >
      {enrolling && !otpauth && (
        <div className="space-y-4">
          <p className="text-sm leading-relaxed text-slate-600">
            Your role requires a second factor. You'll need an authenticator app such as Google Authenticator
            or Microsoft Authenticator.
          </p>
          <ErrorBox error={error} />
          <Button
            size="lg"
            className="w-full"
            icon={ShieldCheck}
            disabled={busy}
            loading={busy}
            onClick={() => run(async () => setOtpauth((await startSetup()).otpauth_url))}
          >
            Start setup
          </Button>
        </div>
      )}
      {enrolling && otpauth && (
        <div className="space-y-4">
          <p className="text-sm text-slate-600">
            Scan this code with your authenticator app, then enter the code it shows.
          </p>
          <div className="flex justify-center rounded-xl bg-white p-4 ring-1 ring-slate-200">
            <QRCodeSVG value={otpauth} size={180} />
          </div>
          {codeForm(confirmSetup)}
        </div>
      )}
      {!enrolling && codeForm(verify)}
      <button
        type="button"
        onClick={logout}
        className="mt-5 flex w-full items-center justify-center gap-1.5 rounded-lg py-1.5 text-sm font-medium text-slate-500 hover:text-slate-800"
      >
        <LogOut className="h-4 w-4" aria-hidden="true" />
        Sign out
      </button>
    </Shell>
  );
}
