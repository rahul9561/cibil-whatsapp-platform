import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import {
  ChevronDown,
  ChevronLeft,
  ChevronRight,
  CircleAlert,
  CircleCheck,
  CircleDashed,
  CircleX,
  Clock,
  Info,
  Lightbulb,
  LoaderCircle,
  X,
} from "lucide-react";
import { REPORT_TYPES, initials, label, tone } from "./format";
import allDoneArt from "../assets/illustrations/all-done.svg";
import chatArt from "../assets/illustrations/chat.svg";
import emptyArt from "../assets/illustrations/empty.svg";
import searchArt from "../assets/illustrations/search.svg";

/* ------------------------------------------------------------------ buttons */

const BUTTON_VARIANTS = {
  primary:
    "bg-brand-600 text-white shadow-sm hover:bg-brand-700 active:bg-brand-800 disabled:bg-brand-300 disabled:shadow-none",
  secondary:
    "bg-white text-slate-700 shadow-sm ring-1 ring-inset ring-slate-300 hover:bg-slate-50 hover:text-slate-900 disabled:text-slate-400 disabled:shadow-none",
  danger: "bg-red-600 text-white shadow-sm hover:bg-red-700 active:bg-red-800 disabled:bg-red-300",
  success:
    "bg-emerald-600 text-white shadow-sm hover:bg-emerald-700 active:bg-emerald-800 disabled:bg-emerald-300",
  ghost: "text-brand-700 hover:bg-brand-50 disabled:text-slate-400 disabled:hover:bg-transparent",
  "ghost-danger": "text-red-700 hover:bg-red-50 disabled:text-slate-400",
};
const BUTTON_SIZES = {
  sm: "h-8 gap-1.5 rounded-lg px-2.5 text-xs",
  md: "h-9 gap-2 rounded-lg px-3.5 text-sm",
  lg: "h-11 gap-2 rounded-xl px-5 text-sm",
};

export function buttonClass({ variant = "primary", size = "md", className = "" } = {}) {
  return `inline-flex shrink-0 select-none items-center justify-center whitespace-nowrap font-semibold transition-colors disabled:cursor-not-allowed ${BUTTON_SIZES[size]} ${BUTTON_VARIANTS[variant]} ${className}`;
}

export function Button({
  variant = "primary",
  size = "md",
  icon: Icon,
  loading = false,
  className = "",
  children,
  ...props
}) {
  return (
    <button type="button" className={buttonClass({ variant, size, className })} {...props}>
      {loading ? (
        <LoaderCircle className="h-4 w-4 animate-spin" aria-hidden="true" />
      ) : (
        Icon && <Icon className="h-4 w-4" aria-hidden="true" />
      )}
      {children}
    </button>
  );
}

/* ------------------------------------------------------------------- badges */

const TONES = {
  green: { cls: "bg-emerald-50 text-emerald-800 ring-emerald-600/25", icon: CircleCheck },
  amber: { cls: "bg-amber-50 text-amber-900 ring-amber-600/30", icon: Clock },
  red: { cls: "bg-red-50 text-red-800 ring-red-600/25", icon: CircleX },
  blue: { cls: "bg-brand-50 text-brand-800 ring-brand-600/25", icon: CircleDashed },
  slate: { cls: "bg-slate-100 text-slate-700 ring-slate-500/25", icon: null },
};

// Status pill: colour + icon carry the meaning, so it reads without relying on colour alone.
export function Badge({ value, children, tone: forced }) {
  const t = TONES[forced || tone(value)];
  const Icon = t.icon;
  return (
    <span
      className={`inline-flex items-center gap-1 whitespace-nowrap rounded-full px-2 py-0.5 text-xs font-medium ring-1 ring-inset ${t.cls}`}
    >
      {Icon && <Icon className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />}
      {children ?? label(value)}
    </span>
  );
}

const TYPE_STYLES = {
  cibil: "bg-sky-50 text-sky-800 ring-sky-600/30",
  crif: "bg-violet-50 text-violet-800 ring-violet-600/30",
};

// Which bureau the report comes from (`report_type`): CIBIL or CRIF High Mark.
export function ReportTypeBadge({ type }) {
  if (!type) return <span className="text-slate-400">—</span>;
  const info = REPORT_TYPES[type] || { short: label(type), long: label(type) };
  return (
    <span
      title={info.long}
      className={`inline-flex items-center rounded-md px-1.5 py-0.5 text-[11px] font-bold uppercase tracking-wide ring-1 ring-inset ${TYPE_STYLES[type] || TONES.slate.cls}`}
    >
      {info.short}
    </span>
  );
}

export function Avatar({ text, className = "" }) {
  return (
    <span
      aria-hidden="true"
      className={`inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-brand-100 text-xs font-bold text-brand-800 ${className}`}
    >
      {initials(text)}
    </span>
  );
}

/* ----------------------------------------------------------- page structure */

export function Card({ title, icon: Icon, description, actions, children, className = "", flush = false }) {
  return (
    <section className={`rounded-2xl bg-white shadow-card ring-1 ring-slate-200/80 ${className}`}>
      {(title || actions) && (
        <header className="flex flex-wrap items-start justify-between gap-3 border-b border-slate-100 px-4 py-3.5 sm:px-5">
          <div className="flex min-w-0 items-center gap-2.5">
            {Icon && (
              <span className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-brand-50 text-brand-700">
                <Icon className="h-4 w-4" aria-hidden="true" />
              </span>
            )}
            <div className="min-w-0">
              {title && <h2 className="text-sm font-semibold text-slate-900">{title}</h2>}
              {description && <p className="text-xs text-slate-500">{description}</p>}
            </div>
          </div>
          {actions && <div className="flex flex-wrap gap-2">{actions}</div>}
        </header>
      )}
      <div className={flush ? "" : "p-4 sm:p-5"}>{children}</div>
    </section>
  );
}

export function PageHeader({ title, subtitle, icon: Icon, actions, back }) {
  return (
    <div className="mb-5">
      {back && (
        <Link
          to={back.to}
          className="mb-2 inline-flex items-center gap-1 rounded text-sm font-medium text-slate-500 hover:text-slate-800"
        >
          <ChevronLeft className="h-4 w-4" aria-hidden="true" />
          {back.text}
        </Link>
      )}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex min-w-0 items-center gap-3">
          {Icon && (
            <span className="hidden h-11 w-11 shrink-0 items-center justify-center rounded-xl bg-gradient-to-br from-brand-500 to-brand-700 text-white shadow-sm sm:flex">
              <Icon className="h-5 w-5" aria-hidden="true" />
            </span>
          )}
          <div className="min-w-0">
            <h1 className="truncate text-xl font-bold tracking-tight text-slate-900 sm:text-2xl">{title}</h1>
            {subtitle && <p className="mt-0.5 text-sm text-slate-500">{subtitle}</p>}
          </div>
        </div>
        {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
      </div>
    </div>
  );
}

// Label/value pairs for detail panels.
export function DetailList({ rows }) {
  return (
    <dl className="divide-y divide-slate-100 text-sm">
      {rows.map(([k, v]) => (
        <div key={k} className="flex items-center justify-between gap-4 py-2.5 first:pt-0 last:pb-0">
          <dt className="shrink-0 text-slate-500">{k}</dt>
          <dd className="min-w-0 text-right font-medium text-slate-800">{v}</dd>
        </div>
      ))}
    </dl>
  );
}

/* -------------------------------------------------------------------- forms */

const inputClass =
  "block w-full rounded-lg border-0 bg-white px-3 py-2 text-sm text-slate-900 shadow-sm ring-1 ring-inset ring-slate-300 placeholder:text-slate-400 transition focus:outline-none focus:ring-2 focus:ring-inset focus:ring-brand-600 disabled:cursor-not-allowed disabled:bg-slate-50 disabled:text-slate-500";

export function Field({ label: text, children, hint, className = "" }) {
  return (
    <label className={`block text-sm ${className}`}>
      <span className="mb-1.5 block text-xs font-semibold uppercase tracking-wide text-slate-600">
        {text}
      </span>
      {children}
      {hint && <span className="mt-1.5 block text-xs text-slate-500">{hint}</span>}
    </label>
  );
}

export function Input({ icon: Icon, className = "", ...props }) {
  if (!Icon) return <input className={`${inputClass} ${className}`} {...props} />;
  return (
    <span className="relative block">
      <Icon
        className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400"
        aria-hidden="true"
      />
      <input className={`${inputClass} pl-9 ${className}`} {...props} />
    </span>
  );
}

export function Textarea(props) {
  return <textarea className={`${inputClass} resize-y`} rows={3} {...props} />;
}

export function Select({ options, className = "", ...props }) {
  return (
    <span className="relative block">
      <select className={`${inputClass} appearance-none pr-9 ${className}`} {...props}>
        {options.map(([value, text]) => (
          <option key={value} value={value}>
            {text}
          </option>
        ))}
      </select>
      <ChevronDown
        className="pointer-events-none absolute right-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400"
        aria-hidden="true"
      />
    </span>
  );
}

// Consistent filter row above a list.
export function Filters({ children, cols = 4 }) {
  const grid = { 2: "sm:grid-cols-2", 3: "sm:grid-cols-3", 4: "sm:grid-cols-2 lg:grid-cols-4" }[cols];
  return (
    <div className={`grid gap-3 border-b border-slate-100 bg-slate-50/60 px-4 py-4 sm:px-5 ${grid}`}>
      {children}
    </div>
  );
}

/* ---------------------------------------------------------------- feedback */

export function ErrorBox({ error }) {
  if (!error) return null;
  return (
    <div
      role="alert"
      className="mb-3 flex items-start gap-2.5 rounded-xl bg-red-50 p-3 text-sm text-red-800 ring-1 ring-inset ring-red-200"
    >
      <CircleAlert className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
      <span>{error.message || String(error)}</span>
    </div>
  );
}

const NOTICE_TONES = {
  success: { cls: "bg-emerald-50 text-emerald-800 ring-emerald-200", icon: CircleCheck },
  info: { cls: "bg-brand-50 text-brand-900 ring-brand-200", icon: Info },
  warning: { cls: "bg-amber-50 text-amber-900 ring-amber-200", icon: CircleAlert },
  danger: { cls: "bg-red-50 text-red-800 ring-red-200", icon: CircleX },
};

export function Notice({ tone: t = "success", children, onClose, className = "" }) {
  const { cls, icon: Icon } = NOTICE_TONES[t];
  return (
    <div
      role="status"
      className={`mb-4 flex items-start gap-2.5 rounded-xl p-3 text-sm ring-1 ring-inset ${cls} ${className}`}
    >
      <Icon className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
      <div className="min-w-0 flex-1">{children}</div>
      {onClose && (
        <button type="button" onClick={onClose} className="rounded p-0.5 opacity-70 hover:opacity-100">
          <X className="h-4 w-4" aria-hidden="true" />
          <span className="sr-only">Dismiss</span>
        </button>
      )}
    </div>
  );
}

export function Spinner({ text = "Loading…" }) {
  return (
    <div role="status" className="flex items-center justify-center gap-2 p-8 text-sm text-slate-500">
      <LoaderCircle className="h-5 w-5 animate-spin text-brand-600" aria-hidden="true" />
      {text}
    </div>
  );
}

export function Skeleton({ className = "" }) {
  return <div className={`animate-pulse rounded-md bg-slate-200/70 ${className}`} />;
}

function TableSkeleton({ cols = 5, rows = 5 }) {
  return (
    <div role="status" aria-label="Loading" className="space-y-3 p-4 sm:p-5">
      {Array.from({ length: rows }, (_, i) => (
        <div key={i} className="flex gap-4">
          {Array.from({ length: cols }, (_, j) => (
            <Skeleton key={j} className={`h-4 ${j === 0 ? "w-24" : "flex-1"}`} />
          ))}
        </div>
      ))}
    </div>
  );
}

const ART = { empty: emptyArt, search: searchArt, done: allDoneArt, chat: chatArt };

export function Empty({ text = "Nothing here yet.", title, art = "empty", action, compact = false }) {
  return (
    <div className={`flex flex-col items-center text-center ${compact ? "px-4 py-6" : "px-6 py-10"}`}>
      <img
        src={ART[art] || emptyArt}
        alt=""
        className={compact ? "mb-2 h-16 w-auto" : "mb-3 h-28 w-auto"}
        draggable="false"
      />
      {title && <p className="text-sm font-semibold text-slate-800">{title}</p>}
      <p className="max-w-sm text-sm text-slate-500">{text}</p>
      {action && <div className="mt-4">{action}</div>}
    </div>
  );
}

// First-time hint for a page. Dismissal is remembered per browser; it always renders if storage is unavailable.
export function Hint({ id, title, children }) {
  const key = `hint:${id}`;
  const [hidden, setHidden] = useState(() => {
    try {
      return window.localStorage.getItem(key) === "1";
    } catch {
      return false;
    }
  });
  if (hidden) return null;
  const close = () => {
    setHidden(true);
    try {
      window.localStorage.setItem(key, "1");
    } catch {
      /* storage blocked: hide for this visit only */
    }
  };
  return (
    <aside className="mb-4 flex items-start gap-3 rounded-2xl bg-gradient-to-r from-amber-50 to-orange-50 p-3.5 text-sm ring-1 ring-inset ring-amber-200/70 sm:p-4">
      <span className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-amber-100 text-amber-700">
        <Lightbulb className="h-4 w-4" aria-hidden="true" />
      </span>
      <div className="min-w-0 flex-1 text-amber-950">
        {title && <p className="font-semibold">{title}</p>}
        <div className="text-amber-900/90">{children}</div>
      </div>
      <button
        type="button"
        onClick={close}
        className="rounded-md px-2 py-1 text-xs font-semibold text-amber-800 hover:bg-amber-100"
      >
        Got it
      </button>
    </aside>
  );
}

/* -------------------------------------------------------------------- modal */

export function Modal({ open, title, onClose, children, footer, icon: Icon, danger = false }) {
  const panel = useRef(null);
  const closeRef = useRef(onClose);
  closeRef.current = onClose;
  // Runs only when the dialog opens/closes (not on every render), so typing inside keeps focus.
  useEffect(() => {
    if (!open) return undefined;
    const onKey = (e) => e.key === "Escape" && closeRef.current();
    window.addEventListener("keydown", onKey);
    const previous = document.activeElement;
    panel.current?.focus();
    return () => {
      window.removeEventListener("keydown", onKey);
      previous?.focus?.();
    };
  }, [open]);
  if (!open) return null;
  return (
    <div
      className="fixed inset-0 z-50 flex animate-fade-in items-end justify-center bg-slate-900/50 p-0 backdrop-blur-[2px] sm:items-center sm:p-4"
      onClick={onClose}
    >
      <div
        ref={panel}
        tabIndex={-1}
        role="dialog"
        aria-modal="true"
        aria-label={title}
        className="max-h-[92vh] w-full max-w-md animate-slide-up overflow-y-auto rounded-t-2xl bg-white shadow-pop focus:outline-none sm:rounded-2xl"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-start gap-3 px-5 pt-5">
          {Icon && (
            <span
              className={`flex h-10 w-10 shrink-0 items-center justify-center rounded-full ${danger ? "bg-red-100 text-red-700" : "bg-brand-100 text-brand-700"}`}
            >
              <Icon className="h-5 w-5" aria-hidden="true" />
            </span>
          )}
          <h3 className="flex-1 pt-2 text-base font-semibold text-slate-900">{title}</h3>
          <button
            type="button"
            onClick={onClose}
            className="rounded-lg p-1.5 text-slate-400 hover:bg-slate-100 hover:text-slate-600"
          >
            <X className="h-5 w-5" aria-hidden="true" />
            <span className="sr-only">Close</span>
          </button>
        </div>
        <div className="space-y-4 px-5 py-4">{children}</div>
        {footer && (
          <div className="flex flex-col-reverse gap-2 border-t border-slate-100 bg-slate-50/70 px-5 py-3 sm:flex-row sm:justify-end">
            {footer}
          </div>
        )}
      </div>
    </div>
  );
}

/* -------------------------------------------------------------------- table */

export function DataTable({ columns, rows, onRowClick, empty, emptyArt = "empty", loading = false }) {
  if (loading) return <TableSkeleton cols={Math.min(columns.length, 6)} />;
  if (!rows?.length) return <Empty text={empty} art={emptyArt} />;
  return (
    <div className="overflow-x-auto">
      <table className="min-w-full text-sm">
        <thead className="bg-slate-50/80">
          <tr>
            {columns.map((c) => (
              <th
                key={c.key}
                scope="col"
                className="whitespace-nowrap border-b border-slate-200 px-4 py-2.5 text-left text-[11px] font-semibold uppercase tracking-wider text-slate-500 first:pl-4 sm:first:pl-5"
              >
                {c.title}
              </th>
            ))}
          </tr>
        </thead>
        <tbody className="divide-y divide-slate-100">
          {rows.map((row) => (
            <tr
              key={row.id}
              onClick={onRowClick ? () => onRowClick(row) : undefined}
              onKeyDown={
                onRowClick
                  ? (e) => {
                      if (e.target === e.currentTarget && (e.key === "Enter" || e.key === " ")) {
                        e.preventDefault();
                        onRowClick(row);
                      }
                    }
                  : undefined
              }
              tabIndex={onRowClick ? 0 : undefined}
              className={
                onRowClick
                  ? "group cursor-pointer transition-colors hover:bg-brand-50/50 focus-visible:bg-brand-50/60 focus-visible:ring-inset focus-visible:ring-offset-0"
                  : "hover:bg-slate-50/60"
              }
            >
              {columns.map((c) => (
                <td
                  key={c.key}
                  className="whitespace-nowrap px-4 py-3 align-middle text-slate-700 first:pl-4 sm:first:pl-5"
                >
                  {c.render ? c.render(row) : (row[c.key] ?? "—")}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export function Pagination({ page, count, pageSize = 25, onPage }) {
  const pages = Math.max(1, Math.ceil((count || 0) / pageSize));
  return (
    <div className="flex flex-wrap items-center justify-between gap-3 border-t border-slate-100 px-4 py-3 text-sm text-slate-600 sm:px-5">
      <span>
        <span className="font-semibold text-slate-900">{count ?? 0}</span> total
      </span>
      <div className="flex items-center gap-2">
        <Button
          variant="secondary"
          size="sm"
          icon={ChevronLeft}
          disabled={page <= 1}
          onClick={() => onPage(page - 1)}
        >
          Previous
        </Button>
        <span className="px-1 tabular-nums">
          Page {page} of {pages}
        </span>
        <Button variant="secondary" size="sm" disabled={page >= pages} onClick={() => onPage(page + 1)}>
          Next
          <ChevronRight className="h-4 w-4" aria-hidden="true" />
        </Button>
      </div>
    </div>
  );
}

/* -------------------------------------------------------------- stat tiles */

const STAT_TONES = {
  brand: "bg-brand-50 text-brand-700",
  green: "bg-emerald-50 text-emerald-700",
  amber: "bg-amber-50 text-amber-700",
  red: "bg-red-50 text-red-700",
  violet: "bg-violet-50 text-violet-700",
  slate: "bg-slate-100 text-slate-600",
};

export function Stat({ title, value, hint, icon: Icon, tone: t = "brand", to }) {
  const body = (
    <div className="relative flex h-full flex-col gap-2 rounded-2xl bg-white p-3.5 shadow-card ring-1 ring-slate-200/80 transition group-hover:-translate-y-0.5 group-hover:shadow-md group-hover:ring-brand-300 sm:flex-row sm:items-start sm:gap-3 sm:p-4">
      {Icon && (
        <span
          className={`flex h-9 w-9 shrink-0 items-center justify-center rounded-xl sm:h-10 sm:w-10 ${STAT_TONES[t]}`}
        >
          <Icon className="h-5 w-5" aria-hidden="true" />
        </span>
      )}
      <div className="min-w-0 flex-1 pr-4">
        <p className="text-xs font-medium text-slate-500">{title}</p>
        <p className="mt-0.5 text-2xl font-bold tabular-nums tracking-tight text-slate-900">{value ?? "—"}</p>
        {hint && <p className="mt-0.5 truncate text-xs text-slate-500">{hint}</p>}
      </div>
      {to && (
        <ChevronRight
          className="absolute right-3 top-4 h-4 w-4 text-slate-300 transition group-hover:text-brand-600"
          aria-hidden="true"
        />
      )}
    </div>
  );
  if (!to) return body;
  return (
    <Link to={to} className="group block rounded-2xl">
      {body}
    </Link>
  );
}

/* --------------------------------------------------------------------- tabs */

export function Tabs({ tabs, value, onChange }) {
  return (
    <div
      role="tablist"
      className="mb-4 inline-flex max-w-full gap-1 overflow-x-auto rounded-xl bg-slate-200/60 p-1"
    >
      {tabs.map(({ key, text, icon: Icon }) => (
        <button
          key={key}
          role="tab"
          aria-selected={value === key}
          type="button"
          onClick={() => onChange(key)}
          className={`inline-flex items-center gap-2 whitespace-nowrap rounded-lg px-3.5 py-1.5 text-sm font-medium transition ${
            value === key
              ? "bg-white text-brand-700 shadow-sm"
              : "text-slate-600 hover:bg-white/60 hover:text-slate-900"
          }`}
        >
          {Icon && <Icon className="h-4 w-4" aria-hidden="true" />}
          {text}
        </button>
      ))}
    </div>
  );
}
