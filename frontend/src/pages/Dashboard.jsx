import { Suspense, lazy, useState } from "react";
import { Link } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import {
  ArrowRight,
  BadgeCheck,
  ChartColumn,
  CircleX,
  Download,
  FileText,
  Funnel,
  Hourglass,
  IndianRupee,
  PhoneCall,
  Send,
  TrendingUp,
  TriangleAlert,
  Users,
  Wallet,
} from "lucide-react";
import { buildUrl, get } from "../api/client";
import { useAuth } from "../auth/AuthContext";
import { label, rupees } from "../components/format";
import {
  Card,
  DataTable,
  Empty,
  ErrorBox,
  Field,
  Input,
  PageHeader,
  Select,
  Skeleton,
  Spinner,
  Stat,
  buttonClass,
} from "../components/ui";
import welcomeArt from "../assets/illustrations/welcome.svg";

// The chart library is large and only finance/admin roles see revenue: load it on demand.
const LazyRevenueChart = lazy(() => import("../components/RevenueChart"));

function RevenueChart(props) {
  // No data: show the empty state without downloading the chart library at all.
  if (!props.rows.length) return <Empty compact art="search" text="No payments in this period." />;
  return (
    <Suspense fallback={<Spinner text="Loading chart…" />}>
      <LazyRevenueChart {...props} />
    </Suspense>
  );
}

const isoDay = (d) => d.toLocaleDateString("en-CA", { timeZone: "Asia/Kolkata" });
const daysAgo = (n) => isoDay(new Date(Date.now() - n * 86400000));

export function Dashboard() {
  const { can } = useAuth();
  const summary = useQuery({
    queryKey: ["dashboard"],
    queryFn: () => get("dashboard/summary"),
    refetchInterval: 60000,
  });
  const funnel = useQuery({
    queryKey: ["funnel"],
    queryFn: () => get("analytics/funnel", { from: daysAgo(29), to: daysAgo(0) }),
  });
  const revenue = useQuery({
    queryKey: ["revenue", "dashboard"],
    queryFn: () => get("analytics/revenue", { from: daysAgo(29), to: daysAgo(0) }),
    enabled: can("analytics.revenue"),
  });

  if (summary.isLoading)
    return (
      <div role="status" aria-label="Loading dashboard" className="space-y-4">
        <Skeleton className="h-40 rounded-2xl" />
        <div className="grid grid-cols-2 gap-3 lg:grid-cols-5">
          {[1, 2, 3, 4, 5].map((i) => (
            <Skeleton key={i} className="h-24 rounded-2xl" />
          ))}
        </div>
      </div>
    );
  if (summary.error) return <ErrorBox error={summary.error} />;
  const s = summary.data;
  const stages = funnel.data?.stages || {};
  const started = stages.started || 0;

  return (
    <>
      <WelcomeBanner can={can} />
      <SectionTitle>Today at a glance</SectionTitle>
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-5">
        <Stat title="Requests started" value={s.today.started} icon={FileText} />
        <Stat title="Reports generated" value={s.today.generated} icon={BadgeCheck} tone="green" />
        <Stat
          title="Payments"
          value={s.today.payments}
          icon={IndianRupee}
          tone="green"
          hint={s.today.revenue_paise !== undefined ? rupees(s.today.revenue_paise) : undefined}
        />
        <Stat title="Delivered" value={s.today.delivered} icon={Send} tone="violet" />
        <Stat title="Failed / no history" value={s.today.failed} icon={CircleX} tone="red" />
      </div>

      <SectionTitle>Needs attention</SectionTitle>
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <Stat
          to="/report-requests?unpaid=true"
          title="Unpaid reports"
          value={s.unpaid.count}
          hint={`${rupees(s.unpaid.value_paise)} waiting`}
          icon={Wallet}
          tone="amber"
        />
        <Stat to="/follow-ups?open=true" title="Open follow-ups" value={s.followups.open} icon={PhoneCall} />
        <Stat
          to="/follow-ups?open=true&overdue=true"
          title="Overdue"
          value={s.followups.overdue}
          hint="Reminder time has passed"
          icon={Hourglass}
          tone="red"
        />
        <Stat
          to="/follow-ups?status=escalated"
          title="Escalated"
          value={s.followups.escalated}
          hint={`${s.followups.unassigned} unassigned`}
          icon={TriangleAlert}
          tone="amber"
        />
      </div>

      <div className="mt-6 grid gap-4 lg:grid-cols-2">
        <Card title="Customer journey" description="Last 30 days, first message to payment" icon={Funnel}>
          {funnel.isLoading ? (
            <Spinner />
          ) : (
            <ul className="space-y-4 text-sm">
              {Object.entries(stages).map(([stage, n], i) => {
                const pct = started ? Math.round((n / started) * 100) : 0;
                return (
                  <li key={stage}>
                    <div className="mb-1.5 flex items-baseline justify-between gap-2">
                      <span className="flex items-center gap-2 font-medium text-slate-700">
                        <span className="flex h-5 w-5 items-center justify-center rounded-full bg-slate-100 text-[10px] font-bold text-slate-500">
                          {i + 1}
                        </span>
                        {label(stage)}
                      </span>
                      <span className="tabular-nums text-slate-500">
                        <span className="font-semibold text-slate-900">{n}</span>
                        {started ? ` · ${pct}%` : ""}
                      </span>
                    </div>
                    <div className="h-2.5 overflow-hidden rounded-full bg-slate-100">
                      <div
                        className="h-full rounded-full bg-gradient-to-r from-brand-600 to-brand-400 transition-all"
                        style={{ width: `${started ? (n / started) * 100 : 0}%` }}
                      />
                    </div>
                  </li>
                );
              })}
            </ul>
          )}
        </Card>
        {can("analytics.revenue") && (
          <Card
            title="Net revenue"
            description="Last 30 days, after refunds"
            icon={TrendingUp}
            actions={
              <Link to="/analytics" className={buttonClass({ variant: "ghost", size: "sm" })}>
                Details
                <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
              </Link>
            }
          >
            <RevenueChart rows={revenue.data || []} />
          </Card>
        )}
      </div>
    </>
  );
}

function SectionTitle({ children }) {
  return (
    <h2 className="mb-2.5 mt-6 text-xs font-semibold uppercase tracking-wider text-slate-500">{children}</h2>
  );
}

function greeting() {
  const hour = Number(
    new Date().toLocaleString("en-GB", { timeZone: "Asia/Kolkata", hour: "2-digit", hour12: false }),
  );
  if (hour < 12) return "Good morning";
  if (hour < 17) return "Good afternoon";
  return "Good evening";
}

function WelcomeBanner({ can }) {
  const { session } = useAuth();
  const name = session.user.first_name || session.user.email.split("@")[0];
  const today = new Date().toLocaleDateString("en-IN", {
    timeZone: "Asia/Kolkata",
    weekday: "long",
    day: "numeric",
    month: "long",
  });
  return (
    <section className="relative overflow-hidden rounded-2xl bg-gradient-to-br from-brand-600 via-brand-700 to-brand-900 p-5 text-white shadow-card sm:p-7">
      <div className="pointer-events-none absolute -right-10 -top-16 h-56 w-56 rounded-full bg-white/10" />
      <div className="pointer-events-none absolute -bottom-24 right-48 h-44 w-44 rounded-full bg-white/5" />
      <div className="relative flex items-center gap-6">
        <div className="min-w-0 flex-1">
          <p className="text-sm font-medium text-brand-100">
            {greeting()}, <span className="capitalize">{name}</span> · {today}
          </p>
          <h1 className="mt-1 text-2xl font-bold tracking-tight sm:text-3xl">Dashboard</h1>
          <p className="mt-1 max-w-lg text-sm text-brand-100">
            Here is how today is going. Figures are in Indian time and refresh every minute.
          </p>
          <div className="mt-4 flex flex-wrap gap-2">
            {can("followup.view") && (
              <Link
                to="/follow-ups?open=true&assignee=me"
                className="inline-flex items-center gap-2 rounded-lg bg-white px-3.5 py-2 text-sm font-semibold text-brand-800 shadow-sm hover:bg-brand-50 focus-visible:ring-offset-brand-700"
              >
                <PhoneCall className="h-4 w-4" aria-hidden="true" />
                My follow-ups
              </Link>
            )}
            {can("customer.view") && (
              <Link
                to="/customers"
                className="inline-flex items-center gap-2 rounded-lg bg-white/15 px-3.5 py-2 text-sm font-semibold text-white ring-1 ring-inset ring-white/25 hover:bg-white/25 focus-visible:ring-offset-brand-700"
              >
                <Users className="h-4 w-4" aria-hidden="true" />
                Find a customer
              </Link>
            )}
          </div>
        </div>
        <img src={welcomeArt} alt="" className="hidden h-36 shrink-0 md:block" />
      </div>
    </section>
  );
}

export function Analytics() {
  const [range, setRange] = useState({ from: daysAgo(29), to: daysAgo(0), granularity: "day" });
  const q = useQuery({ queryKey: ["revenue", range], queryFn: () => get("analytics/revenue", range) });
  const rows = q.data || [];
  const total = rows.reduce(
    (acc, r) => ({
      payments: acc.payments + r.payments,
      gross: acc.gross + r.gross_paise,
      refunds: acc.refunds + r.refunds_paise,
      net: acc.net + r.net_paise,
    }),
    { payments: 0, gross: 0, refunds: 0, net: 0 },
  );

  return (
    <>
      <PageHeader
        title="Revenue"
        subtitle="Money collected from report payments, minus refunds."
        icon={ChartColumn}
        actions={
          <a
            href={buildUrl("analytics/revenue", { ...range, export: "csv" })}
            className={buttonClass({ variant: "secondary" })}
          >
            <Download className="h-4 w-4" aria-hidden="true" />
            Download CSV
          </a>
        }
      />
      <div className="mb-4 grid grid-cols-2 gap-3 lg:grid-cols-4">
        <Stat title="Payments" value={total.payments} icon={IndianRupee} />
        <Stat title="Gross" value={rupees(total.gross)} icon={Wallet} tone="green" />
        <Stat title="Refunds" value={rupees(total.refunds)} icon={CircleX} tone="red" />
        <Stat title="Net" value={rupees(total.net)} icon={TrendingUp} tone="violet" />
      </div>
      <Card flush>
        <div className="grid gap-3 border-b border-slate-100 bg-slate-50/60 px-4 py-4 sm:grid-cols-3 sm:px-5">
          <Field label="From">
            <Input
              type="date"
              value={range.from}
              onChange={(e) => setRange({ ...range, from: e.target.value })}
            />
          </Field>
          <Field label="To">
            <Input
              type="date"
              value={range.to}
              onChange={(e) => setRange({ ...range, to: e.target.value })}
            />
          </Field>
          <Field label="Group by">
            <Select
              value={range.granularity}
              onChange={(e) => setRange({ ...range, granularity: e.target.value })}
              options={[
                ["day", "Day"],
                ["week", "Week"],
                ["month", "Month"],
              ]}
            />
          </Field>
        </div>
        {q.error && (
          <div className="px-4 pt-4 sm:px-5">
            <ErrorBox error={q.error} />
          </div>
        )}
        {q.isLoading ? (
          <Spinner />
        ) : (
          <>
            {rows.length > 0 && (
              <div className="px-4 py-4 sm:px-5">
                <RevenueChart rows={rows} />
              </div>
            )}
            <DataTable
              rows={rows.map((r) => ({ ...r, id: r.period }))}
              empty="No payments in this period. Try a wider date range."
              emptyArt="search"
              columns={[
                { key: "period", title: "Period" },
                { key: "payments", title: "Payments" },
                { key: "gross_paise", title: "Gross", render: (r) => rupees(r.gross_paise) },
                { key: "refunds_paise", title: "Refunds", render: (r) => rupees(r.refunds_paise) },
                {
                  key: "net_paise",
                  title: "Net",
                  render: (r) => <span className="font-semibold text-slate-900">{rupees(r.net_paise)}</span>,
                },
              ]}
            />
          </>
        )}
      </Card>
    </>
  );
}
