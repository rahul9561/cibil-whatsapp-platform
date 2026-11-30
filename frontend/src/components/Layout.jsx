import { useEffect, useState } from "react";
import { NavLink, Navigate, Outlet, useLocation } from "react-router-dom";
import {
  ChartColumn,
  CreditCard,
  FileText,
  LayoutDashboard,
  LogOut,
  Menu,
  MessageCircle,
  PhoneCall,
  ScrollText,
  Settings,
  UserCog,
  Users,
  X,
} from "lucide-react";
import { useAuth } from "../auth/AuthContext";
import { label } from "./format";
import { Avatar, Spinner } from "./ui";
import logo from "../assets/logo.svg";
import noAccessArt from "../assets/illustrations/no-access.svg";

// Navigation mirrors the API's capability checks; the API remains the enforcement point.
export const NAV = [
  { to: "/", text: "Dashboard", cap: "dashboard.view", end: true, icon: LayoutDashboard, group: "Work" },
  { to: "/follow-ups", text: "Follow-ups", cap: "followup.view", icon: PhoneCall, group: "Work" },
  { to: "/report-requests", text: "Report requests", cap: "report.view", icon: FileText, group: "Work" },
  { to: "/payments", text: "Payments & refunds", cap: "payment.view", icon: CreditCard, group: "Work" },
  { to: "/customers", text: "Customers", cap: "customer.view", icon: Users, group: "Work" },
  { to: "/messages", text: "WhatsApp messages", cap: "customer.view", icon: MessageCircle, group: "Work" },
  { to: "/analytics", text: "Revenue", cap: "analytics.revenue", icon: ChartColumn, group: "Admin" },
  { to: "/staff", text: "Staff", cap: "staff.manage", icon: UserCog, group: "Admin" },
  { to: "/audit", text: "Audit log", cap: "audit.view", icon: ScrollText, group: "Admin" },
  { to: "/settings", text: "Settings", cap: "settings.manage", icon: Settings, group: "Admin" },
];

export function RequireAuth() {
  const { session } = useAuth();
  if (session === undefined)
    return (
      <div className="flex min-h-screen items-center justify-center">
        <Spinner />
      </div>
    );
  if (!session) return <Navigate to="/login" replace />;
  if (!session.fully_authenticated) return <Navigate to="/2fa" replace />;
  return <Layout />;
}

function Brand() {
  return (
    <div className="flex items-center gap-2.5 px-5 py-5">
      <img src={logo} alt="" className="h-9 w-9" />
      <div className="leading-tight">
        <p className="text-sm font-bold text-white">CIBIL Admin</p>
        <p className="text-[11px] font-medium text-brand-200">Credit report desk</p>
      </div>
    </div>
  );
}

function NavItems({ items, onNavigate }) {
  const groups = [...new Set(items.map((i) => i.group))];
  return groups.map((group) => (
    <div key={group} className="mb-4">
      <p className="mb-1.5 px-3 text-[10px] font-semibold uppercase tracking-widest text-brand-300/80">
        {group}
      </p>
      <ul className="space-y-0.5">
        {items
          .filter((i) => i.group === group)
          .map(({ to, text, end, icon: Icon }) => (
            <li key={to}>
              <NavLink
                to={to}
                end={end}
                onClick={onNavigate}
                className={({ isActive }) =>
                  `flex items-center gap-3 rounded-xl px-3 py-2 text-sm font-medium transition-colors focus-visible:ring-offset-brand-950 ${
                    isActive
                      ? "bg-white text-brand-800 shadow-sm"
                      : "text-brand-100 hover:bg-white/10 hover:text-white"
                  }`
                }
              >
                <Icon className="h-[18px] w-[18px] shrink-0" aria-hidden="true" />
                {text}
              </NavLink>
            </li>
          ))}
      </ul>
    </div>
  ));
}

function UserCard({ user, onLogout }) {
  return (
    <div className="m-3 rounded-2xl bg-white/10 p-3">
      <div className="flex items-center gap-2.5">
        <Avatar text={user.first_name ? `${user.first_name} ${user.last_name}` : user.email} />
        <div className="min-w-0">
          <p className="truncate text-xs font-semibold text-white" title={user.email}>
            {user.email}
          </p>
          <p className="text-[11px] text-brand-200">{label(user.role)}</p>
        </div>
      </div>
      <button
        type="button"
        onClick={onLogout}
        className="mt-3 flex w-full items-center justify-center gap-2 rounded-lg bg-white/10 px-3 py-1.5 text-xs font-semibold text-white transition hover:bg-white/20 focus-visible:ring-offset-brand-950"
      >
        <LogOut className="h-3.5 w-3.5" aria-hidden="true" />
        Sign out
      </button>
    </div>
  );
}

function Layout() {
  const { session, can, logout } = useAuth();
  const user = session.user;
  const items = NAV.filter((item) => can(item.cap));
  const [drawer, setDrawer] = useState(false);
  const location = useLocation();
  const current = items.find((i) =>
    i.end ? location.pathname === i.to : location.pathname.startsWith(i.to),
  );

  useEffect(() => {
    if (!drawer) return undefined;
    const onKey = (e) => e.key === "Escape" && setDrawer(false);
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [drawer]);

  return (
    <div className="flex min-h-screen">
      <a
        href="#main"
        className="sr-only z-50 rounded-lg bg-white px-3 py-2 text-sm font-semibold focus:not-sr-only focus:fixed focus:left-3 focus:top-3"
      >
        Skip to content
      </a>

      <aside className="sticky top-0 hidden h-screen w-64 shrink-0 flex-col bg-gradient-to-b from-brand-950 via-brand-900 to-brand-950 lg:flex">
        <Brand />
        <nav className="flex-1 overflow-y-auto px-3 pt-2" aria-label="Main">
          <NavItems items={items} />
        </nav>
        <UserCard user={user} onLogout={logout} />
      </aside>

      {drawer && (
        <div className="fixed inset-0 z-40 lg:hidden">
          <div
            className="absolute inset-0 animate-fade-in bg-slate-900/50"
            onClick={() => setDrawer(false)}
          />
          <aside className="relative flex h-full w-72 max-w-[85vw] animate-slide-in flex-col bg-gradient-to-b from-brand-950 via-brand-900 to-brand-950 shadow-pop">
            <div className="flex items-center justify-between pr-3">
              <Brand />
              <button
                type="button"
                onClick={() => setDrawer(false)}
                className="rounded-lg p-2 text-brand-100 hover:bg-white/10"
              >
                <X className="h-5 w-5" aria-hidden="true" />
                <span className="sr-only">Close menu</span>
              </button>
            </div>
            <nav className="flex-1 overflow-y-auto px-3 pt-2" aria-label="Main mobile">
              <NavItems items={items} onNavigate={() => setDrawer(false)} />
            </nav>
            <UserCard user={user} onLogout={logout} />
          </aside>
        </div>
      )}

      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-30 flex items-center gap-3 border-b border-slate-200 bg-white/90 px-4 py-2.5 backdrop-blur lg:hidden">
          <button
            type="button"
            onClick={() => setDrawer(true)}
            className="rounded-lg p-2 text-slate-700 hover:bg-slate-100"
            aria-expanded={drawer}
          >
            <Menu className="h-5 w-5" aria-hidden="true" />
            <span className="sr-only">Open menu</span>
          </button>
          <img src={logo} alt="" className="h-7 w-7" />
          <p className="truncate text-sm font-semibold text-slate-900">{current?.text || "CIBIL Admin"}</p>
          <Avatar text={user.email} className="ml-auto" />
        </header>
        <main id="main" className="mx-auto w-full max-w-7xl flex-1 px-4 py-5 sm:px-6 lg:px-8 lg:py-8">
          <Outlet />
        </main>
      </div>
    </div>
  );
}

export function RequireCap({ cap, children }) {
  const { can } = useAuth();
  if (!can(cap))
    return (
      <div className="mx-auto mt-10 flex max-w-md flex-col items-center rounded-2xl bg-white p-8 text-center shadow-card ring-1 ring-slate-200">
        <img src={noAccessArt} alt="" className="mb-4 h-28" />
        <h1 className="text-lg font-semibold text-slate-900">This page is not for your role</h1>
        <p className="mt-1 text-sm text-slate-500">
          You don't have access to this page. Ask an admin if you think you need it.
        </p>
      </div>
    );
  return children;
}
