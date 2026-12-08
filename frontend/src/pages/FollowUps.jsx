import { useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import {
  ArrowRight,
  Bell,
  CalendarClock,
  CircleX,
  MessageCircle,
  NotebookPen,
  Phone,
  PhoneCall,
  PlayCircle,
  Search,
  Send,
  StickyNote,
  UserRound,
  X,
} from "lucide-react";
import { get, patch, post, del } from "../api/client";
import { useAuth } from "../auth/AuthContext";
import { dateTime, label, relative, rupees } from "../components/format";
import {
  Avatar,
  Badge,
  Button,
  Card,
  DataTable,
  DetailList,
  Empty,
  ErrorBox,
  Field,
  Filters,
  Hint,
  Input,
  Modal,
  Notice,
  PageHeader,
  Pagination,
  Select,
  Spinner,
  Textarea,
  buttonClass,
} from "../components/ui";
import { useAction } from "../components/useAction";
import { useList } from "../components/useList";

const PRIORITY = { 1: "Low", 2: "Normal", 3: "High" };
const PRIORITY_STYLE = {
  1: "text-slate-500",
  2: "text-slate-700",
  3: "font-semibold text-red-700",
};

function Priority({ value }) {
  return (
    <span className={`inline-flex items-center gap-1.5 ${PRIORITY_STYLE[value] || ""}`}>
      <span
        aria-hidden="true"
        className={`h-2 w-2 rounded-full ${value === 3 ? "bg-red-500" : value === 1 ? "bg-slate-300" : "bg-brand-400"}`}
      />
      {PRIORITY[value]}
    </span>
  );
}

const CHANNEL_ICON = { call: Phone, whatsapp: MessageCircle, other: StickyNote };

// lead: stopped before a payment link was sent; payment: link sent, not paid yet.
function Stage({ value }) {
  return value === "lead" ? <Badge tone="slate">Lead</Badge> : <Badge tone="amber">Payment pending</Badge>;
}

export function FollowUps() {
  const navigate = useNavigate();
  // The number is kept out of the URL (personal data). A search looks at open and closed follow-ups.
  const [phone, setPhone] = useState("");
  const [search, setSearch] = useState({});
  const list = useList("follow-ups", { open: "true" }, search);
  const { filters, setFilter, setFilters } = list;

  const columns = [
    {
      key: "report_ref",
      title: "Report",
      render: (r) => <span className="mono font-semibold">{r.report_ref}</span>,
    },
    { key: "customer_phone", title: "Customer" },
    { key: "stage", title: "Stage", render: (r) => <Stage value={r.stage} /> },
    { key: "report_status", title: "Where they stopped", render: (r) => <Badge value={r.report_status} /> },
    {
      key: "amount_paise",
      title: "Amount",
      render: (r) => <span className="font-medium text-slate-900">{rupees(r.amount_paise)}</span>,
    },
    { key: "status", title: "Status", render: (r) => <Badge value={r.status} /> },
    {
      key: "assigned_to_email",
      title: "Assigned to",
      render: (r) =>
        r.assigned_to_email ? (
          <span className="flex items-center gap-2">
            <Avatar text={r.assigned_to_email} className="h-6 w-6 text-[10px]" />
            {r.assigned_to_email}
          </span>
        ) : (
          <em className="text-slate-400">Unassigned</em>
        ),
    },
    { key: "priority", title: "Priority", render: (r) => <Priority value={r.priority} /> },
    {
      key: "escalation_level",
      title: "Esc.",
      render: (r) =>
        r.escalation_level ? (
          <Badge tone="red">L{r.escalation_level}</Badge>
        ) : (
          <span className="text-slate-400">—</span>
        ),
    },
    { key: "next_reminder_at", title: "Next reminder", render: (r) => relative(r.next_reminder_at) },
    { key: "last_note_at", title: "Last note", render: (r) => relative(r.last_note_at) },
  ];

  return (
    <>
      <PageHeader
        title="Follow-ups"
        subtitle="Everyone who started on WhatsApp and hasn't paid yet. Call or message them, then note what happened."
        icon={PhoneCall}
      />
      <Hint id="followups" title="How to work this list">
        A lead appears here as soon as the customer starts on WhatsApp. &ldquo;Lead&rdquo; means they stopped
        before the payment link; &ldquo;Payment pending&rdquo; means the link was sent. Click a row to open
        it. After every call or chat, add a note with the outcome, and schedule a reminder if the customer
        asks you to call back.
      </Hint>
      <Card flush>
        <form
          className="flex flex-wrap items-end gap-3 border-b border-slate-100 bg-slate-50/60 px-4 pt-4 sm:px-5"
          onSubmit={(e) => {
            e.preventDefault();
            setSearch(phone.trim() ? { phone: phone.trim(), open: "", status: "" } : {});
            list.setPage(1);
          }}
        >
          <Field label="Customer number" className="w-full sm:w-64">
            <Input
              icon={Phone}
              value={phone}
              onChange={(e) => setPhone(e.target.value)}
              placeholder="+91 98765 43210"
              inputMode="tel"
            />
          </Field>
          <div className="flex gap-2">
            <Button type="submit" icon={Search}>
              Search
            </Button>
            {search.phone && (
              <Button
                variant="secondary"
                icon={X}
                onClick={() => {
                  setPhone("");
                  setSearch({});
                }}
              >
                Clear
              </Button>
            )}
          </div>
          {search.phone && (
            <p className="w-full text-xs text-slate-500">
              Showing open and closed follow-ups for this exact number (Show and Status are ignored).
            </p>
          )}
        </form>
        <Filters>
          <Field label="Show">
            <Select
              value={filters.open}
              onChange={(e) => setFilters({ open: e.target.value, status: "" })}
              options={[
                ["true", "Open"],
                ["false", "Closed"],
                ["", "All"],
              ]}
            />
          </Field>
          <Field label="Assigned">
            <Select
              value={filters.assignee || ""}
              onChange={(e) => setFilter("assignee", e.target.value)}
              options={[
                ["", "Anyone"],
                ["me", "Me"],
                ["unassigned", "Unassigned"],
              ]}
            />
          </Field>
          <Field label="Stage">
            <Select
              value={filters.stage || ""}
              onChange={(e) => setFilter("stage", e.target.value)}
              options={[
                ["", "Any"],
                ["lead", "Lead (no payment link)"],
                ["payment", "Payment pending"],
              ]}
            />
          </Field>
          <Field label="Overdue">
            <Select
              value={filters.overdue || ""}
              onChange={(e) => setFilter("overdue", e.target.value)}
              options={[
                ["", "Any"],
                ["true", "Overdue only"],
              ]}
            />
          </Field>
          <Field label="Status">
            <Select
              value={filters.status || ""}
              // A status already says open or closed: "Show" would only contradict it.
              onChange={(e) =>
                setFilters(e.target.value ? { status: e.target.value, open: "" } : { status: "" })
              }
              options={[
                ["", "Any"],
                ["open", "Open"],
                ["in_progress", "In progress"],
                ["escalated", "Escalated"],
                ["closed_paid", "Closed — paid"],
                ["closed_lost", "Closed — lost"],
                ["closed_manual", "Closed — manually"],
              ]}
            />
          </Field>
        </Filters>
        {list.error && (
          <div className="px-4 pt-4 sm:px-5">
            <ErrorBox error={list.error} />
          </div>
        )}
        <DataTable
          loading={list.isLoading}
          columns={columns}
          rows={list.rows}
          onRowClick={(r) => navigate(`/follow-ups/${r.id}`)}
          empty={
            search.phone
              ? "No follow-up for that exact number. Check the digits and try again."
              : "No follow-ups match these filters. Nice — nothing is waiting here."
          }
          emptyArt="done"
        />
        <Pagination page={list.page} count={list.count} onPage={list.setPage} />
      </Card>
    </>
  );
}

export function FollowUpDetail() {
  const { id } = useParams();
  const { can } = useAuth();
  const fu = useQuery({ queryKey: ["follow-ups", id], queryFn: () => get(`follow-ups/${id}`) });
  const notes = useQuery({
    queryKey: ["follow-ups", id, "notes"],
    queryFn: () => get(`follow-ups/${id}/notes`),
  });
  const reminders = useQuery({
    queryKey: ["follow-ups", id, "reminders"],
    queryFn: () => get(`follow-ups/${id}/reminders`),
  });
  const assignees = useQuery({
    queryKey: ["assignees"],
    queryFn: () => get("follow-ups/assignees"),
    enabled: can("followup.assign"),
  });
  const action = useAction(["follow-ups"]);
  const [note, setNote] = useState({ body: "", channel: "call", outcome: "" });
  const [when, setWhen] = useState("");
  const [closing, setClosing] = useState(null);
  const [reason, setReason] = useState("");
  const [notice, setNotice] = useState("");

  if (fu.isLoading) return <Spinner />;
  if (fu.error) return <ErrorBox error={fu.error} />;
  const f = fu.data;
  const open = !f.closed_at;
  const manage = can("followup.manage") && open;

  const update = (body) => action.run(() => patch(`follow-ups/${id}`, body));

  return (
    <>
      <PageHeader
        back={{ to: "/follow-ups", text: "All follow-ups" }}
        title={
          <>
            Follow-up · <span className="mono text-[0.9em]">{f.report_ref}</span>
          </>
        }
        subtitle={`${f.customer_phone} · ${rupees(f.amount_paise)} to collect`}
        icon={PhoneCall}
        actions={
          <Link to={`/report-requests/${f.report_request}`} className={buttonClass({ variant: "secondary" })}>
            Open report request
            <ArrowRight className="h-4 w-4" aria-hidden="true" />
          </Link>
        }
      />
      <ErrorBox error={action.error} />
      {notice && <Notice onClose={() => setNotice("")}>{notice}</Notice>}
      <div className="grid gap-4 lg:grid-cols-3">
        <Card title="Status" icon={Bell} className="lg:col-span-1">
          <DetailList
            rows={[
              ["Status", <Badge key="s" value={f.status} />],
              ["Stage", <Stage key="st" value={f.stage} />],
              ["Where they stopped", <Badge key="rs" value={f.report_status} />],
              ["Priority", <Priority key="p" value={f.priority} />],
              ["Escalation", f.escalation_level ? `Level ${f.escalation_level}` : "None"],
              ["Next reminder", dateTime(f.next_reminder_at)],
              ["Created", dateTime(f.created_at)],
              ...(f.closed_at ? [["Closed", dateTime(f.closed_at)]] : []),
            ]}
          />
          {f.close_reason && (
            <p className="mt-3 rounded-lg bg-slate-50 p-2.5 text-sm text-slate-600">{f.close_reason}</p>
          )}
          {can("followup.assign") && open && (
            <div className="mt-4 space-y-3 border-t border-slate-100 pt-4">
              <Field label="Assigned to">
                <Select
                  value={f.assigned_to || ""}
                  disabled={action.busy}
                  onChange={(e) => update({ assigned_to: e.target.value || null })}
                  options={[
                    ["", "Unassigned"],
                    ...(assignees.data || []).map((u) => [u.id, `${u.email} (${label(u.role)})`]),
                  ]}
                />
              </Field>
              <Field label="Priority">
                <Select
                  value={String(f.priority)}
                  disabled={action.busy}
                  onChange={(e) => update({ priority: Number(e.target.value) })}
                  options={[
                    ["1", "Low"],
                    ["2", "Normal"],
                    ["3", "High"],
                  ]}
                />
              </Field>
            </div>
          )}
          {!can("followup.assign") && (
            <p className="mt-4 flex items-center gap-2 border-t border-slate-100 pt-4 text-sm text-slate-600">
              <UserRound className="h-4 w-4 text-slate-400" aria-hidden="true" />
              Assigned to: {f.assigned_to_email || "nobody"}
            </p>
          )}
          {manage && (
            <div className="mt-4 flex flex-col gap-2 border-t border-slate-100 pt-4">
              {f.status === "open" && (
                <Button
                  variant="secondary"
                  icon={PlayCircle}
                  disabled={action.busy}
                  onClick={() => update({ status: "in_progress" })}
                >
                  Mark in progress
                </Button>
              )}
              {can("payment.resend_link") && ["awaiting_payment", "generated"].includes(f.report_status) && (
                <Button
                  variant="success"
                  icon={Send}
                  disabled={action.busy}
                  onClick={async () => {
                    const link = await action.run(() =>
                      post(`report-requests/${f.report_request}/payment-links/resend`),
                    );
                    if (link) setNotice(`Payment link sent (${link.sent_count} time(s) so far).`);
                  }}
                >
                  Resend payment link
                </Button>
              )}
              <Button variant="ghost-danger" icon={CircleX} onClick={() => setClosing("closed_lost")}>
                Close…
              </Button>
            </div>
          )}
        </Card>

        <Card
          title="Notes"
          icon={NotebookPen}
          description="What was said on each contact"
          className="lg:col-span-2"
        >
          {manage && (
            <form
              className="mb-5 space-y-3 rounded-xl bg-slate-50 p-3 ring-1 ring-inset ring-slate-200"
              onSubmit={async (e) => {
                e.preventDefault();
                if ((await action.run(() => post(`follow-ups/${id}/notes`, note))) !== undefined)
                  setNote({ ...note, body: "", outcome: "" });
              }}
            >
              <Textarea
                placeholder="What happened on this contact?"
                value={note.body}
                onChange={(e) => setNote({ ...note, body: e.target.value })}
                aria-label="Note"
                required
              />
              <div className="flex flex-wrap items-center gap-2">
                <div className="w-full sm:w-40">
                  <Select
                    aria-label="Channel"
                    value={note.channel}
                    onChange={(e) => setNote({ ...note, channel: e.target.value })}
                    options={[
                      ["call", "Phone call"],
                      ["whatsapp", "WhatsApp"],
                      ["other", "Other"],
                    ]}
                  />
                </div>
                <div className="w-full sm:w-52">
                  <Select
                    aria-label="Outcome"
                    value={note.outcome}
                    onChange={(e) => setNote({ ...note, outcome: e.target.value })}
                    options={[
                      ["", "Outcome…"],
                      ["no_answer", "No answer"],
                      ["callback", "Asked for callback"],
                      ["promised_to_pay", "Promised to pay"],
                      ["paid_claimed", "Says already paid"],
                      ["not_interested", "Not interested"],
                      ["wrong_number", "Wrong number"],
                      ["other", "Other"],
                    ]}
                  />
                </div>
                <Button
                  type="submit"
                  icon={NotebookPen}
                  className="w-full sm:ml-auto sm:w-auto"
                  disabled={action.busy || !note.body.trim()}
                >
                  Add note
                </Button>
              </div>
            </form>
          )}
          {notes.isLoading ? (
            <Spinner />
          ) : (notes.data || []).length === 0 ? (
            <Empty compact art="chat" text="No notes yet. The first call is the most important one!" />
          ) : (
            <ol className="relative space-y-4 before:absolute before:bottom-2 before:left-4 before:top-2 before:w-px before:bg-slate-200">
              {notes.data.map((n) => {
                const Icon = CHANNEL_ICON[n.channel] || StickyNote;
                return (
                  <li key={n.id} className="relative flex gap-3">
                    <span className="relative z-10 flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-white text-brand-700 ring-1 ring-slate-200">
                      <Icon className="h-4 w-4" aria-hidden="true" />
                    </span>
                    <div className="min-w-0 flex-1 rounded-xl bg-slate-50 p-3 text-sm ring-1 ring-inset ring-slate-100">
                      <p className="whitespace-pre-wrap text-slate-800">{n.body}</p>
                      <p className="mt-1.5 flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-slate-500">
                        <span className="font-medium text-slate-600">{n.author}</span>
                        <span>· {label(n.channel)}</span>
                        {n.outcome && <Badge tone="slate">{label(n.outcome)}</Badge>}
                        <span>· {dateTime(n.created_at)}</span>
                      </p>
                    </div>
                  </li>
                );
              })}
            </ol>
          )}
        </Card>

        <Card title="Reminders" icon={CalendarClock} className="lg:col-span-3" flush>
          {manage && (
            <form
              className="flex flex-wrap items-end gap-3 border-b border-slate-100 bg-slate-50/60 px-4 py-4 sm:px-5"
              onSubmit={async (e) => {
                e.preventDefault();
                if (
                  (await action.run(() =>
                    post(`follow-ups/${id}/reminders`, { scheduled_for: new Date(when).toISOString() }),
                  )) !== undefined
                )
                  setWhen("");
              }}
            >
              <Field label="Schedule a reminder" className="w-full sm:w-64">
                <Input
                  type="datetime-local"
                  value={when}
                  onChange={(e) => setWhen(e.target.value)}
                  required
                />
              </Field>
              <Button type="submit" icon={CalendarClock} disabled={action.busy || !when}>
                Schedule
              </Button>
            </form>
          )}
          <DataTable
            rows={reminders.data || []}
            loading={reminders.isLoading}
            empty="No reminders scheduled."
            columns={[
              { key: "scheduled_for", title: "When", render: (r) => dateTime(r.scheduled_for) },
              { key: "kind", title: "Kind", render: (r) => label(r.kind) },
              { key: "status", title: "Status", render: (r) => <Badge value={r.status} /> },
              { key: "skip_reason", title: "Note", render: (r) => label(r.skip_reason) },
              {
                key: "actions",
                title: "",
                render: (r) =>
                  manage &&
                  r.status === "scheduled" && (
                    <Button
                      variant="ghost-danger"
                      size="sm"
                      onClick={() => action.run(() => del(`reminders/${r.id}`))}
                    >
                      Cancel
                    </Button>
                  ),
              },
            ]}
          />
        </Card>
      </div>

      <Modal
        open={!!closing}
        title="Close follow-up"
        icon={CircleX}
        danger
        onClose={() => setClosing(null)}
        footer={
          <>
            <Button variant="secondary" onClick={() => setClosing(null)}>
              Back
            </Button>
            <Button
              variant="danger"
              disabled={!reason.trim() || action.busy}
              loading={action.busy}
              onClick={async () => {
                if (await action.run(() => update({ status: closing, close_reason: reason })))
                  setClosing(null);
              }}
            >
              Close follow-up
            </Button>
          </>
        }
      >
        <Field label="Outcome">
          <Select
            value={closing || ""}
            onChange={(e) => setClosing(e.target.value)}
            options={[
              ["closed_lost", "Lost — customer won't pay"],
              ["closed_manual", "Closed for another reason"],
            ]}
          />
        </Field>
        <Field label="Reason (required)">
          <Textarea value={reason} onChange={(e) => setReason(e.target.value)} />
        </Field>
        <Notice tone="warning" className="mb-0">
          Pending reminders are cancelled. This can't be reopened.
        </Notice>
      </Modal>
    </>
  );
}
