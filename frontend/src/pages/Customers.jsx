import { useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import {
  BellOff,
  ExternalLink,
  Eye,
  FileText,
  History,
  IdCard,
  Lock,
  MessageCircle,
  Phone,
  Search,
  Send,
  ShieldAlert,
  StickyNote,
  UserRound,
  Users,
  X,
} from "lucide-react";
import { get, post } from "../api/client";
import { useAuth } from "../auth/AuthContext";
import { LANGUAGES, dateTime, label } from "../components/format";
import {
  Badge,
  Button,
  Card,
  DataTable,
  DetailList,
  Empty,
  ErrorBox,
  Field,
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

function kb(bytes) {
  return bytes >= 1024 * 1024 ? `${(bytes / 1024 / 1024).toFixed(1)} MB` : `${Math.round(bytes / 1024)} KB`;
}

// The PAN card the customer sent on WhatsApp. Opening one is written to the audit log.
function Documents({ customerId }) {
  const docs = useQuery({
    queryKey: ["customers", customerId, "documents"],
    queryFn: () => get(`customers/${customerId}/documents`),
  });
  return (
    <Card title="Documents" icon={FileText} description="Sent by the customer · opening one is logged">
      {docs.isLoading ? (
        <Spinner />
      ) : docs.error ? (
        <ErrorBox error={docs.error} />
      ) : docs.data.length === 0 ? (
        <p className="text-sm text-slate-500">No documents sent.</p>
      ) : (
        <ul className="space-y-2">
          {docs.data.map((d) => (
            <li
              key={d.id}
              className="flex items-center justify-between gap-3 rounded-xl bg-slate-50 p-3 text-sm"
            >
              <div className="min-w-0">
                <p className="font-semibold text-slate-900">
                  {label(d.kind)} · {d.content_type === "application/pdf" ? "PDF" : "Photo"}
                </p>
                <p className="text-xs text-slate-500">
                  {dateTime(d.created_at)} · {kb(d.size_bytes)}
                  {d.report_ref ? ` · ${d.report_ref}` : ""}
                </p>
                <p className="text-xs text-slate-500">
                  {d.details_read ? "Details read automatically" : "Couldn't be read automatically"}
                  {" · "}
                  {d.purged_at ? `Deleted ${dateTime(d.purged_at)}` : `Deleted on ${dateTime(d.purge_after)}`}
                </p>
              </div>
              {!d.purged_at && (
                <a
                  href={`/api/v1/customers/${customerId}/documents/${d.id}`}
                  target="_blank"
                  rel="noopener noreferrer"
                  className={buttonClass({ variant: "secondary", size: "sm" })}
                >
                  <ExternalLink className="h-4 w-4" aria-hidden="true" />
                  Open
                </a>
              )}
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
}

function Language({ code }) {
  if (!code) return <span className="text-slate-400">—</span>;
  return <span title={code}>{LANGUAGES[code] || code}</span>;
}

export function Customers() {
  const navigate = useNavigate();
  const [search, setSearch] = useState({}); // kept out of the URL: it is personal data
  const list = useList("customers", {}, search);
  const [phone, setPhone] = useState("");
  const [pan, setPan] = useState("");
  const searching = Boolean(search.phone || search.pan);
  const { can } = useAuth();
  const fullAccess = can("customer.reveal_pii");
  return (
    <>
      <PageHeader
        title="Customers"
        subtitle={
          fullAccess
            ? "Full customer details. Search needs the exact phone number or PAN."
            : "Personal details are masked. Search needs the exact phone number or PAN."
        }
        icon={Users}
      />
      {fullAccess ? (
        <Hint id="customers-full" title="You can see full details">
          Your role shows complete names, mobile numbers and PANs. Every list and customer you open is
          recorded in the audit log, so only look up customers you are working on.
        </Hint>
      ) : (
        <Hint id="customers" title="Privacy first">
          Names, phone numbers and PANs are hidden for your role. Ask an admin if you need a customer's full
          details.
        </Hint>
      )}
      <Card flush>
        <form
          className="flex flex-wrap items-end gap-3 border-b border-slate-100 bg-slate-50/60 px-4 py-4 sm:px-5"
          onSubmit={(e) => {
            e.preventDefault();
            setSearch({ phone: phone.trim(), pan: pan.trim() });
            list.setPage(1);
          }}
        >
          <Field label="Phone" className="w-full sm:w-56">
            <Input
              icon={Phone}
              value={phone}
              onChange={(e) => setPhone(e.target.value)}
              placeholder="+91 98765 43210"
            />
          </Field>
          <Field label="PAN" className="w-full sm:w-48">
            <Input
              icon={IdCard}
              value={pan}
              onChange={(e) => setPan(e.target.value)}
              placeholder="ABCDE1234F"
              className="uppercase placeholder:normal-case"
            />
          </Field>
          <div className="flex gap-2">
            <Button type="submit" icon={Search}>
              Search
            </Button>
            <Button
              variant="secondary"
              icon={X}
              onClick={() => {
                setPhone("");
                setPan("");
                setSearch({});
              }}
            >
              Clear
            </Button>
          </div>
        </form>
        {list.error && (
          <div className="px-4 pt-4 sm:px-5">
            <ErrorBox error={list.error} />
          </div>
        )}
        <DataTable
          loading={list.isLoading}
          rows={list.rows}
          onRowClick={(c) => navigate(`/customers/${c.id}`)}
          empty={
            searching
              ? "No customer has that exact phone number or PAN. Check the digits and try again."
              : "No customers yet. They appear here after their first WhatsApp message."
          }
          emptyArt={searching ? "search" : "empty"}
          columns={[
            {
              key: "phone",
              title: "Phone",
              render: (c) => (
                <span className="flex items-center gap-2 font-medium text-slate-900">
                  {!c.pii_unmasked && <Lock className="h-3.5 w-3.5 text-slate-400" aria-hidden="true" />}
                  {c.phone}
                </span>
              ),
            },
            { key: "name", title: "Name" },
            { key: "pan", title: "PAN", render: (c) => <span className="mono">{c.pan}</span> },
            { key: "language", title: "Language", render: (c) => <Language code={c.language} /> },
            {
              key: "open_request",
              title: "Open request",
              render: (c) =>
                c.open_request ? (
                  <span className="mono font-semibold text-brand-800">{c.open_request}</span>
                ) : (
                  <span className="text-slate-400">—</span>
                ),
            },
            {
              key: "opted_out_at",
              title: "Reminders",
              render: (c) =>
                c.opted_out_at ? (
                  <Badge value="cancelled">Opted out</Badge>
                ) : (
                  <Badge value="active">On</Badge>
                ),
            },
            { key: "created_at", title: "First contact", render: (c) => dateTime(c.created_at) },
          ]}
        />
        <Pagination page={list.page} count={list.count} onPage={list.setPage} />
      </Card>
    </>
  );
}

const FIELDS = [
  ["phone", "Phone"],
  ["full_name", "Full name"],
  ["pan", "PAN"],
  ["dob", "Date of birth"],
  ["email", "Email"],
  ["pincode", "Pincode"],
];

// A photo/file the customer sent, inside their message. Loaded only when opened: every opening is audited.
function Attachment({ customerId, file }) {
  const [open, setOpen] = useState(false);
  const url = `/api/v1/customers/${customerId}/documents/${file.id}`;
  const what =
    file.kind === "pan_card" ? "PAN card" : file.content_type === "application/pdf" ? "PDF" : "photo";
  if (file.deleted)
    return <p className="mt-1 text-xs italic text-slate-500">{label(what)} deleted (retention over)</p>;
  if (file.content_type === "application/pdf")
    return (
      <a
        href={url}
        target="_blank"
        rel="noopener noreferrer"
        className="link mt-1 inline-flex items-center gap-1 text-xs"
      >
        <ExternalLink className="h-3.5 w-3.5" aria-hidden="true" /> Open {what}
      </a>
    );
  return open ? (
    <a href={url} target="_blank" rel="noopener noreferrer" className="mt-1.5 block">
      <img
        src={url}
        alt={`${what} sent by the customer`}
        className="max-h-72 rounded-lg ring-1 ring-slate-200"
      />
    </a>
  ) : (
    <button
      type="button"
      className="link mt-1 inline-flex items-center gap-1 text-xs"
      onClick={() => setOpen(true)}
    >
      <Eye className="h-3.5 w-3.5" aria-hidden="true" /> View {what}
    </button>
  );
}

function TimelineItem({ ev, customerId }) {
  if (ev.kind === "message") {
    const inbound = ev.direction === "in";
    return (
      <div className={`flex ${inbound ? "justify-start" : "justify-end"}`}>
        <div
          className={`max-w-[85%] rounded-2xl px-3.5 py-2 text-sm shadow-sm ${
            inbound
              ? "rounded-tl-sm bg-white text-slate-800 ring-1 ring-slate-200"
              : "rounded-tr-sm bg-emerald-50 text-emerald-950 ring-1 ring-emerald-200"
          }`}
        >
          <p className="mb-0.5 flex items-center gap-1.5 text-[11px] font-semibold">
            <span className={inbound ? "text-slate-500" : "text-emerald-700"}>
              {inbound ? "Customer" : "Us"}
            </span>
            {ev.template && (
              <span className="rounded bg-emerald-100 px-1 py-px font-medium text-emerald-800">
                template {ev.template}
              </span>
            )}
          </p>
          <p className="whitespace-pre-wrap break-words">{ev.text}</p>
          {ev.attachment && <Attachment customerId={customerId} file={ev.attachment} />}
          <p className="mt-1 text-right text-[10px] text-slate-500">{dateTime(ev.at)}</p>
        </div>
      </div>
    );
  }
  if (ev.kind === "report_request")
    return (
      <div className="flex flex-wrap items-center justify-center gap-2 rounded-xl bg-brand-50/70 px-3 py-2 text-sm ring-1 ring-inset ring-brand-100">
        <FileText className="h-4 w-4 text-brand-700" aria-hidden="true" />
        <span className="text-slate-700">Report request</span>
        <Link className="mono link" to={`/report-requests?public_ref=${ev.ref}`}>
          {ev.ref}
        </Link>
        <Badge value={ev.report_status} /> <Badge value={ev.delivery_status} />
        <span className="text-xs text-slate-500">{dateTime(ev.at)}</span>
      </div>
    );
  if (ev.kind === "note")
    return (
      <div className="flex items-start gap-2 rounded-xl bg-amber-50/70 px-3 py-2 text-sm ring-1 ring-inset ring-amber-100">
        <StickyNote className="mt-0.5 h-4 w-4 shrink-0 text-amber-700" aria-hidden="true" />
        <div className="min-w-0">
          <p className="text-slate-800">{ev.text}</p>
          <p className="text-xs text-slate-500">
            Note by {ev.author} · {dateTime(ev.at)}
          </p>
        </div>
      </div>
    );
  return null;
}

export function CustomerDetail() {
  const { id } = useParams();
  const { can } = useAuth();
  const customer = useQuery({ queryKey: ["customers", id], queryFn: () => get(`customers/${id}`) });
  const timeline = useQuery({
    queryKey: ["customers", id, "timeline"],
    queryFn: () => get(`customers/${id}/timeline`),
  });
  const action = useAction(["customers", "messages"]);
  const [revealOpen, setRevealOpen] = useState(false);
  const [chosen, setChosen] = useState(["phone"]);
  const [reason, setReason] = useState("");
  const [revealed, setRevealed] = useState(null);
  const [message, setMessage] = useState({ text: "", template_key: "" });
  const [sent, setSent] = useState(false);

  if (customer.isLoading) return <Spinner />;
  if (customer.error) return <ErrorBox error={customer.error} />;
  const c = customer.data;

  const send = async (e) => {
    e.preventDefault();
    setSent(false);
    // Template parameters (reference, price, payment link) are filled in by the server.
    const body = message.template_key ? { template_key: message.template_key } : { text: message.text };
    if (await action.run(() => post(`customers/${id}/messages`, body))) {
      setMessage({ text: "", template_key: "" });
      setSent(true);
    }
  };

  return (
    <>
      <PageHeader
        back={{ to: "/customers", text: "All customers" }}
        title={c.pii_unmasked && c.name ? c.name : c.phone}
        subtitle={`${c.pii_unmasked && c.name ? `${c.phone} · ` : ""}Customer since ${dateTime(c.created_at)}`}
        icon={UserRound}
        actions={
          can("customer.reveal_pii") &&
          !c.pii_unmasked && (
            <Button
              variant="secondary"
              icon={Eye}
              onClick={() => {
                setRevealed(null);
                setRevealOpen(true);
              }}
            >
              Reveal details…
            </Button>
          )
        }
      />
      <ErrorBox error={action.error} />
      <div className="grid gap-4 lg:grid-cols-3">
        <div className="space-y-4">
          <Card
            title="Details"
            icon={IdCard}
            description={c.pii_unmasked ? "Full details · your views are logged" : "Masked for privacy"}
          >
            <DetailList
              rows={[
                ["Phone", c.phone],
                ["Name", c.name],
                [
                  "PAN",
                  <span key="p" className="mono">
                    {c.pan}
                  </span>,
                ],
                ["Email", c.email || "—"],
                ...(c.pii_unmasked
                  ? [
                      ["Date of birth", c.dob || "—"],
                      ["Pincode", c.pincode || "—"],
                    ]
                  : []),
                ["Gender", label(c.gender)],
                ["Language", <Language key="l" code={c.language} />],
                [
                  "Reminders",
                  c.opted_out_at ? (
                    <span key="r" className="inline-flex items-center gap-1 text-red-700">
                      <BellOff className="h-3.5 w-3.5" aria-hidden="true" />
                      Opted out {dateTime(c.opted_out_at)}
                    </span>
                  ) : (
                    "On"
                  ),
                ],
              ]}
            />
            {revealed && (
              <div className="mt-4 rounded-xl bg-amber-50 p-3 text-sm ring-1 ring-inset ring-amber-200">
                <p className="mb-2 flex items-center gap-1.5 text-xs font-semibold text-amber-900">
                  <ShieldAlert className="h-4 w-4" aria-hidden="true" />
                  Revealed (logged in the audit trail)
                </p>
                <dl className="space-y-1">
                  {Object.entries(revealed).map(([k, v]) => (
                    <div key={k} className="flex justify-between gap-3">
                      <dt className="text-amber-800/80">{label(k)}</dt>
                      <dd className="font-semibold text-slate-900">{v || "—"}</dd>
                    </div>
                  ))}
                </dl>
              </div>
            )}
          </Card>
          {can("customer.reveal_pii") && <Documents customerId={id} />}
          {can("message.send") && (
            <Card title="Send WhatsApp message" icon={MessageCircle}>
              {sent && <Notice onClose={() => setSent(false)}>Message queued for sending.</Notice>}
              <form onSubmit={send} className="space-y-3">
                <Field label="Message type">
                  <Select
                    value={message.template_key}
                    onChange={(e) => setMessage({ ...message, template_key: e.target.value })}
                    options={[
                      ["", "Free text (only within 24 h of their last message)"],
                      ["payment_reminder", "Template: payment reminder (report ref, price and link added)"],
                    ]}
                  />
                </Field>
                {message.template_key ? (
                  <p className="rounded-xl bg-emerald-50 p-3 text-xs text-emerald-900 ring-1 ring-inset ring-emerald-200">
                    The approved WhatsApp template is sent. The report reference, price and payment link are
                    filled in automatically.
                  </p>
                ) : (
                  <Textarea
                    aria-label="Message"
                    value={message.text}
                    onChange={(e) => setMessage({ ...message, text: e.target.value })}
                    placeholder="Message…"
                  />
                )}
                <Button
                  type="submit"
                  variant="success"
                  icon={Send}
                  className="w-full"
                  loading={action.busy}
                  disabled={action.busy || (!message.template_key && !message.text.trim())}
                >
                  Send
                </Button>
              </form>
            </Card>
          )}
        </div>
        <Card
          title="Timeline"
          icon={History}
          description="Messages, report requests and notes"
          className="lg:col-span-2"
        >
          {timeline.isLoading ? (
            <Spinner />
          ) : (timeline.data || []).length === 0 ? (
            <Empty art="chat" text="No activity yet." />
          ) : (
            <ol className="space-y-3 rounded-xl bg-slate-50 p-3 sm:p-4">
              {timeline.data.map((ev, i) => (
                <li key={i}>
                  <TimelineItem ev={ev} customerId={id} />
                </li>
              ))}
            </ol>
          )}
        </Card>
      </div>
      <Modal
        open={revealOpen}
        title="Reveal personal details"
        icon={ShieldAlert}
        onClose={() => setRevealOpen(false)}
        footer={
          <>
            <Button variant="secondary" onClick={() => setRevealOpen(false)}>
              Back
            </Button>
            <Button
              icon={Eye}
              disabled={!chosen.length || !reason.trim() || action.busy}
              onClick={async () => {
                const data = await action.run(() =>
                  post(`customers/${id}/reveal`, { fields: chosen, reason }),
                );
                if (data) {
                  setRevealed(data);
                  setRevealOpen(false);
                  setReason("");
                }
              }}
            >
              Reveal
            </Button>
          </>
        }
      >
        <Notice tone="warning" className="mb-0">
          Only reveal what you need. Your name, the fields and your reason are saved in the audit log.
        </Notice>
        <fieldset>
          <legend className="mb-2 text-xs font-semibold uppercase tracking-wide text-slate-600">
            Fields to show
          </legend>
          <div className="grid grid-cols-2 gap-2 text-sm">
            {FIELDS.map(([key, text]) => (
              <label
                key={key}
                className={`flex cursor-pointer items-center gap-2 rounded-lg px-3 py-2 ring-1 ring-inset transition ${
                  chosen.includes(key) ? "bg-brand-50 ring-brand-300" : "ring-slate-200 hover:bg-slate-50"
                }`}
              >
                <input
                  type="checkbox"
                  checked={chosen.includes(key)}
                  onChange={(e) =>
                    setChosen(e.target.checked ? [...chosen, key] : chosen.filter((x) => x !== key))
                  }
                />
                {text}
              </label>
            ))}
          </div>
        </fieldset>
        <Field label="Reason (recorded in the audit log)">
          <Input
            value={reason}
            onChange={(e) => setReason(e.target.value)}
            placeholder="e.g. customer called about payment"
          />
        </Field>
      </Modal>
    </>
  );
}
