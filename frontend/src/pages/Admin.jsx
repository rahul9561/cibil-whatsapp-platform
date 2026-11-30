import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import {
  ChevronRight,
  KeyRound,
  MessageCircle,
  Pencil,
  Plug,
  ReceiptIndianRupee,
  ScrollText,
  Search,
  Settings as SettingsIcon,
  ShieldCheck,
  ShieldX,
  Timer,
  UserCog,
  UserPlus,
} from "lucide-react";
import { get, patch, post } from "../api/client";
import { useAuth } from "../auth/AuthContext";
import { dateTime, label } from "../components/format";
import {
  Avatar,
  Badge,
  Button,
  Card,
  DataTable,
  DetailList,
  ErrorBox,
  Field,
  Filters,
  Input,
  Modal,
  Notice,
  PageHeader,
  Pagination,
  Select,
  Spinner,
} from "../components/ui";
import { useAction } from "../components/useAction";
import { useList } from "../components/useList";

const ROLES = [
  ["agent", "Follow-up Agent"],
  ["admin", "Admin"],
  ["finance", "Finance"],
  ["auditor", "Auditor (read-only)"],
  ["super_admin", "Super Admin"],
];

const ROLE_STYLE = {
  super_admin: "bg-violet-50 text-violet-800 ring-violet-600/25",
  admin: "bg-brand-50 text-brand-800 ring-brand-600/25",
  finance: "bg-emerald-50 text-emerald-800 ring-emerald-600/25",
  agent: "bg-sky-50 text-sky-800 ring-sky-600/25",
  auditor: "bg-slate-100 text-slate-700 ring-slate-500/25",
};

function RoleBadge({ role }) {
  return (
    <span
      className={`inline-flex rounded-md px-2 py-0.5 text-xs font-semibold ring-1 ring-inset ${ROLE_STYLE[role] || ROLE_STYLE.auditor}`}
    >
      {label(role)}
    </span>
  );
}

export function Staff() {
  const { session } = useAuth();
  const list = useList("users");
  const action = useAction(["users"]);
  const [creating, setCreating] = useState(false);
  const [form, setForm] = useState({ email: "", first_name: "", last_name: "", role: "agent", password: "" });
  const [editing, setEditing] = useState(null);

  return (
    <>
      <PageHeader
        title="Staff"
        subtitle="Who can sign in to this dashboard, and what they are allowed to do."
        icon={UserCog}
        actions={
          <Button
            icon={UserPlus}
            onClick={() => {
              action.clearError();
              setCreating(true);
            }}
          >
            Add staff member
          </Button>
        }
      />
      <Card flush>
        {(list.error || (!creating && !editing && action.error)) && (
          <div className="px-4 pt-4 sm:px-5">
            <ErrorBox error={list.error || (!creating && !editing && action.error)} />
          </div>
        )}
        <DataTable
          loading={list.isLoading}
          rows={list.rows}
          empty="No staff."
          columns={[
            {
              key: "email",
              title: "Staff member",
              render: (u) => {
                const name = `${u.first_name} ${u.last_name}`.trim();
                return (
                  <span className="flex items-center gap-3">
                    <Avatar text={name || u.email} />
                    <span className="min-w-0">
                      <span className="block font-medium text-slate-900">{name || "—"}</span>
                      <span className="block text-xs text-slate-500">{u.email}</span>
                    </span>
                  </span>
                );
              },
            },
            { key: "role", title: "Role", render: (u) => <RoleBadge role={u.role} /> },
            {
              key: "is_active",
              title: "Status",
              render: (u) => (
                <Badge value={u.is_active ? "active" : "cancelled"}>
                  {u.is_active ? "Active" : "Deactivated"}
                </Badge>
              ),
            },
            {
              key: "two_factor_enrolled",
              title: "2FA",
              render: (u) =>
                u.two_factor_enrolled ? (
                  <span className="inline-flex items-center gap-1 text-emerald-700">
                    <ShieldCheck className="h-4 w-4" aria-hidden="true" />
                    Enrolled
                  </span>
                ) : (
                  <span className="inline-flex items-center gap-1 text-slate-500">
                    <ShieldX className="h-4 w-4" aria-hidden="true" />
                    Not set up
                  </span>
                ),
            },
            { key: "last_login", title: "Last sign-in", render: (u) => dateTime(u.last_login) },
            {
              key: "actions",
              title: "",
              render: (u) =>
                u.id !== session.user.id && (
                  <Button
                    variant="ghost"
                    size="sm"
                    icon={Pencil}
                    onClick={() => {
                      action.clearError();
                      setEditing({ ...u });
                    }}
                  >
                    Edit
                  </Button>
                ),
            },
          ]}
        />
        <Pagination page={list.page} count={list.count} onPage={list.setPage} />
      </Card>

      <Modal
        open={creating}
        title="Add staff member"
        icon={UserPlus}
        onClose={() => setCreating(false)}
        footer={
          <>
            <Button variant="secondary" onClick={() => setCreating(false)}>
              Cancel
            </Button>
            <Button
              disabled={action.busy}
              loading={action.busy}
              onClick={async () => {
                if (await action.run(() => post("users", form))) {
                  setCreating(false);
                  setForm({ ...form, email: "", password: "", first_name: "", last_name: "" });
                }
              }}
            >
              Create
            </Button>
          </>
        }
      >
        <Field label="Email">
          <Input
            type="email"
            value={form.email}
            onChange={(e) => setForm({ ...form, email: e.target.value })}
          />
        </Field>
        <div className="grid grid-cols-2 gap-3">
          <Field label="First name">
            <Input
              value={form.first_name}
              onChange={(e) => setForm({ ...form, first_name: e.target.value })}
            />
          </Field>
          <Field label="Last name">
            <Input value={form.last_name} onChange={(e) => setForm({ ...form, last_name: e.target.value })} />
          </Field>
        </div>
        <Field label="Role">
          <Select
            value={form.role}
            onChange={(e) => setForm({ ...form, role: e.target.value })}
            options={ROLES}
          />
        </Field>
        <Field
          label="Temporary password"
          hint="At least 12 characters. Share it securely; 2FA is set up at first sign-in for admin and finance roles."
        >
          <Input
            icon={KeyRound}
            type="password"
            autoComplete="new-password"
            value={form.password}
            onChange={(e) => setForm({ ...form, password: e.target.value })}
          />
        </Field>
        <ErrorBox error={action.error} />
      </Modal>

      <Modal
        open={!!editing}
        title={`Edit ${editing?.email || ""}`}
        icon={Pencil}
        onClose={() => setEditing(null)}
        footer={
          <>
            <Button variant="secondary" onClick={() => setEditing(null)}>
              Cancel
            </Button>
            <Button
              disabled={action.busy}
              loading={action.busy}
              onClick={async () => {
                const body = {
                  role: editing.role,
                  is_active: editing.is_active,
                  first_name: editing.first_name,
                  last_name: editing.last_name,
                };
                if (await action.run(() => patch(`users/${editing.id}`, body))) setEditing(null);
              }}
            >
              Save
            </Button>
          </>
        }
      >
        {editing && (
          <>
            <Field label="Role">
              <Select
                value={editing.role}
                onChange={(e) => setEditing({ ...editing, role: e.target.value })}
                options={ROLES}
              />
            </Field>
            <label className="flex cursor-pointer items-start gap-3 rounded-xl p-3 text-sm ring-1 ring-inset ring-slate-200 hover:bg-slate-50">
              <input
                type="checkbox"
                className="mt-0.5"
                checked={editing.is_active}
                onChange={(e) => setEditing({ ...editing, is_active: e.target.checked })}
              />
              <span>
                <span className="block font-medium text-slate-900">Active</span>
                <span className="text-xs text-slate-500">Unticking signs them out everywhere.</span>
              </span>
            </label>
            <div className="rounded-xl bg-red-50/60 p-3 ring-1 ring-inset ring-red-100">
              <Button
                variant="danger"
                size="sm"
                icon={ShieldX}
                disabled={action.busy || !editing.two_factor_enrolled}
                onClick={async () => {
                  if (await action.run(() => post(`users/${editing.id}/reset-2fa`))) setEditing(null);
                }}
              >
                Reset 2FA
              </Button>
              <p className="mt-1.5 text-xs text-slate-600">
                For a lost phone. They will set up 2FA again at next sign-in.
              </p>
            </div>
            <ErrorBox error={action.error} />
          </>
        )}
      </Modal>
    </>
  );
}

export function Audit() {
  const list = useList("audit-logs");
  const [verify, setVerify] = useState(null);
  const action = useAction();
  const [open, setOpen] = useState(null);
  return (
    <>
      <PageHeader
        title="Audit log"
        subtitle="Append-only; each entry is chained to the previous one by hash."
        icon={ScrollText}
        actions={
          <Button
            variant="secondary"
            icon={ShieldCheck}
            disabled={action.busy}
            loading={action.busy}
            onClick={async () => setVerify(await action.run(() => get("audit-logs/verify")))}
          >
            Verify integrity
          </Button>
        }
      />
      {verify && (
        <Notice tone={verify.ok ? "success" : "danger"} onClose={() => setVerify(null)}>
          {verify.ok
            ? `Chain intact: ${verify.entries_checked} entries verified.`
            : `Chain broken at entry #${verify.first_bad_id} — investigate immediately.`}
        </Notice>
      )}
      <Card flush>
        <Filters cols={3}>
          <Field label="Action starts with">
            <Input
              icon={Search}
              value={list.filters.action || ""}
              onChange={(e) => list.setFilter("action", e.target.value)}
              placeholder="e.g. refund."
            />
          </Field>
          <Field label="Actor type">
            <Select
              value={list.filters.actor_type || ""}
              onChange={(e) => list.setFilter("actor_type", e.target.value)}
              options={[
                ["", "Any"],
                ["user", "Staff"],
                ["system", "System"],
                ["webhook", "Webhook"],
                ["anonymous", "Anonymous"],
              ]}
            />
          </Field>
          <Field label="Object id">
            <Input
              value={list.filters.object_id || ""}
              onChange={(e) => list.setFilter("object_id", e.target.value.trim())}
            />
          </Field>
        </Filters>
        {(list.error || action.error) && (
          <div className="px-4 pt-4 sm:px-5">
            <ErrorBox error={list.error || action.error} />
          </div>
        )}
        <DataTable
          loading={list.isLoading}
          rows={list.rows}
          empty="No entries."
          emptyArt="search"
          onRowClick={(e) => setOpen(open === e.id ? null : e.id)}
          columns={[
            { key: "created_at", title: "When", render: (e) => dateTime(e.created_at) },
            { key: "actor_label", title: "Who", render: (e) => e.actor_label || label(e.actor_type) },
            {
              key: "action",
              title: "Action",
              render: (e) => (
                <span className="mono rounded bg-slate-100 px-1.5 py-0.5 text-xs text-slate-800">
                  {e.action}
                </span>
              ),
            },
            {
              key: "object_type",
              title: "Object",
              render: (e) => `${e.object_type}${e.object_id ? ` · ${e.object_id.slice(0, 8)}` : ""}`,
            },
            { key: "ip", title: "IP", render: (e) => <span className="mono text-xs">{e.ip || "—"}</span> },
            {
              key: "changes",
              title: "Details",
              render: (e) =>
                open === e.id ? (
                  <pre className="max-w-lg whitespace-pre-wrap rounded-lg bg-slate-900 p-3 text-xs text-slate-100">
                    {JSON.stringify(e.changes, null, 2)}
                  </pre>
                ) : (
                  <span className="inline-flex items-center gap-0.5 text-xs font-medium text-brand-700">
                    Show
                    <ChevronRight className="h-3.5 w-3.5" aria-hidden="true" />
                  </span>
                ),
            },
          ]}
        />
        <Pagination page={list.page} count={list.count} onPage={list.setPage} />
      </Card>
    </>
  );
}

function AdapterValue({ value }) {
  if (value === "mock") return <Badge value="pending">mock</Badge>;
  if (!value) return <Badge value="failed">not configured</Badge>;
  return <Badge value="active">{value}</Badge>;
}

export function Settings() {
  const q = useQuery({ queryKey: ["settings"], queryFn: () => get("settings") });
  if (q.isLoading) return <Spinner />;
  if (q.error) return <ErrorBox error={q.error} />;
  const s = q.data;
  const value = (v) => (v === "mock" ? <Badge value="pending">mock</Badge> : v);
  return (
    <>
      <PageHeader
        title="Settings"
        subtitle="Read-only here; values come from the server environment."
        icon={SettingsIcon}
      />
      <div className="grid gap-4 lg:grid-cols-2">
        <Card title="Reports & payments" icon={ReceiptIndianRupee}>
          <DetailList
            rows={[
              ["Report price", `₹${s.report_price_paise / 100}`],
              ["Report validity", `${s.report_validity_days} days`],
              ["PDF retention", `${s.report_pdf_retention_days} days`],
              ["Payment link expiry", `${s.payment_link_expiry_hours} hours`],
            ]}
          />
        </Card>
        <Card title="OTP & reminders" icon={Timer}>
          <DetailList
            rows={[
              ["OTP attempts / resends", `${s.otp_max_attempts} / ${s.otp_max_resends}`],
              [
                "Reminder schedule",
                <span key="r" className="flex flex-wrap justify-end gap-1">
                  {s.followup_reminder_offsets_hours.map((h, i) => (
                    <span key={i} className="rounded-md bg-slate-100 px-1.5 py-0.5 text-xs font-semibold">
                      {h}h
                    </span>
                  ))}
                </span>,
              ],
            ]}
          />
        </Card>
        <Card title="WhatsApp templates" icon={MessageCircle}>
          <DetailList
            rows={Object.entries(s.whatsapp_templates).map(([k, v]) => [
              label(k),
              <span key={k} className="mono">
                {value(v)}
              </span>,
            ])}
          />
        </Card>
        <Card title="Integrations" icon={Plug}>
          <DetailList
            rows={Object.entries(s.adapters).map(([k, v]) => [label(k), <AdapterValue key={k} value={v} />])}
          />
        </Card>
      </div>
    </>
  );
}
