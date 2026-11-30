import { useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import {
  ArrowRight,
  Ban,
  FileDown,
  FileText,
  Hash,
  Link2,
  PhoneCall,
  RotateCcw,
  Search,
  Send,
  TriangleAlert,
} from "lucide-react";
import { get, post } from "../api/client";
import { useAuth } from "../auth/AuthContext";
import { dateTime, label, rupees } from "../components/format";
import {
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
  ReportTypeBadge,
  Select,
  Spinner,
  Textarea,
  buttonClass,
} from "../components/ui";
import { useAction } from "../components/useAction";
import { useList } from "../components/useList";

const REPORT_STATUSES = [
  "draft",
  "consented",
  "otp_sent",
  "otp_verified",
  "fetching",
  "generated",
  "failed",
  "no_hit",
  "expired",
  "cancelled",
];

function PaymentBadge({ status }) {
  return (
    <Badge
      value={status === "awaiting_payment" ? "pending" : status}
      tone={status === "no_link" ? "slate" : undefined}
    >
      {label(status)}
    </Badge>
  );
}

export function ReportRequests() {
  const navigate = useNavigate();
  const list = useList("report-requests");
  const { filters, setFilter } = list;
  const columns = [
    {
      key: "public_ref",
      title: "Reference",
      render: (r) => <span className="mono font-semibold text-slate-900">{r.public_ref}</span>,
    },
    { key: "report_type", title: "Bureau", render: (r) => <ReportTypeBadge type={r.report_type} /> },
    { key: "customer_phone", title: "Customer" },
    { key: "report_status", title: "Report", render: (r) => <Badge value={r.report_status} /> },
    { key: "payment_status", title: "Payment", render: (r) => <PaymentBadge status={r.payment_status} /> },
    { key: "delivery_status", title: "Delivery", render: (r) => <Badge value={r.delivery_status} /> },
    { key: "price_paise", title: "Price", render: (r) => rupees(r.price_paise) },
    { key: "created_at", title: "Created", render: (r) => dateTime(r.created_at) },
  ];
  return (
    <>
      <PageHeader
        title="Report requests"
        subtitle="Every CIBIL and CRIF report a customer has asked for on WhatsApp."
        icon={FileText}
      />
      <Card flush>
        <Filters>
          <Field label="Reference">
            <Input
              icon={Search}
              placeholder="CR-…"
              value={filters.public_ref || ""}
              onChange={(e) => setFilter("public_ref", e.target.value.trim())}
            />
          </Field>
          <Field label="Report status">
            <Select
              value={filters.report_status || ""}
              onChange={(e) => setFilter("report_status", e.target.value)}
              options={[["", "Any"], ...REPORT_STATUSES.map((s) => [s, label(s)])]}
            />
          </Field>
          <Field label="Payment">
            <Select
              value={filters.unpaid || ""}
              onChange={(e) => setFilter("unpaid", e.target.value)}
              options={[
                ["", "Any"],
                ["true", "Generated, unpaid"],
                ["false", "Paid"],
              ]}
            />
          </Field>
          <Field label="Created from">
            <Input
              type="date"
              value={(filters.created_after || "").slice(0, 10)}
              onChange={(e) =>
                setFilter("created_after", e.target.value ? `${e.target.value}T00:00:00+05:30` : "")
              }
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
          onRowClick={(r) => navigate(`/report-requests/${r.id}`)}
          empty="No report requests found. Try clearing a filter."
          emptyArt="search"
        />
        <Pagination page={list.page} count={list.count} onPage={list.setPage} />
      </Card>
    </>
  );
}

export function ReportRequestDetail() {
  const { id } = useParams();
  const { can } = useAuth();
  const q = useQuery({ queryKey: ["report-requests", id], queryFn: () => get(`report-requests/${id}`) });
  const action = useAction(["report-requests", "follow-ups"]);
  const [cancelling, setCancelling] = useState(false);
  const [reason, setReason] = useState("");
  const [notice, setNotice] = useState("");

  if (q.isLoading) return <Spinner />;
  if (q.error) return <ErrorBox error={q.error} />;
  const r = q.data;
  const cancellable =
    ["draft", "consented", "otp_sent", "otp_verified", "generated"].includes(r.report_status) &&
    r.payment_status !== "paid";

  const rows = [
    [
      "Customer",
      <Link key="c" className="link" to={`/customers/${r.customer}`}>
        {r.customer_phone}
      </Link>,
    ],
    ["Bureau", <ReportTypeBadge key="t" type={r.report_type} />],
    ["Report", <Badge key="r" value={r.report_status} />],
    ["Payment", <PaymentBadge key="p" status={r.payment_status} />],
    ["Delivery", <Badge key="d" value={r.delivery_status} />],
    ["Price", rupees(r.price_paise)],
    ["Created", dateTime(r.created_at)],
    ["Generated", dateTime(r.generated_at)],
    ["Payable until", dateTime(r.expires_at)],
    ["Delivered", dateTime(r.delivered_at)],
    ["OTP attempts / resends", `${r.otp_attempts} / ${r.otp_resends}`],
    ["Provider", r.provider_name || "—"],
  ];

  return (
    <>
      <PageHeader
        back={{ to: "/report-requests", text: "All report requests" }}
        title={<span className="mono text-[0.95em]">{r.public_ref}</span>}
        subtitle={
          <span className="inline-flex flex-wrap items-center gap-2">
            <ReportTypeBadge type={r.report_type} />
            <Badge value={r.report_status} />
            <PaymentBadge status={r.payment_status} />
          </span>
        }
        icon={FileText}
        actions={
          <>
            {can("report.manage") && (
              <Button
                variant="secondary"
                icon={RotateCcw}
                disabled={action.busy}
                onClick={async () => {
                  const res = await action.run(() => post(`report-requests/${id}/retry`));
                  if (res) setNotice(`Queued: ${res.queued}`);
                }}
              >
                Retry stuck step
              </Button>
            )}
            {can("payment.resend_link") && r.report_status === "generated" && r.payment_status !== "paid" && (
              <Button
                variant="success"
                icon={Send}
                disabled={action.busy}
                onClick={async () => {
                  const l = await action.run(() => post(`report-requests/${id}/payment-links/resend`));
                  if (l) setNotice("Payment link sent.");
                }}
              >
                Resend payment link
              </Button>
            )}
            {can("report.download") && r.has_document && (
              <a
                className={buttonClass({ variant: "secondary" })}
                href={`/api/v1/report-requests/${id}/document`}
              >
                <FileDown className="h-4 w-4" aria-hidden="true" />
                Download PDF
              </a>
            )}
            {can("report.manage") && cancellable && (
              <Button variant="ghost-danger" icon={Ban} onClick={() => setCancelling(true)}>
                Cancel request
              </Button>
            )}
          </>
        }
      />
      <ErrorBox error={action.error} />
      {notice && <Notice onClose={() => setNotice("")}>{notice}</Notice>}
      {r.failure_code && (
        <Notice tone="danger">
          <span className="font-semibold">{label(r.failure_code)}</span>
          {r.failure_detail ? ` — ${r.failure_detail}` : ""}
        </Notice>
      )}
      <div className="grid gap-4 lg:grid-cols-3">
        <Card title="Details" icon={Hash}>
          <DetailList rows={rows} />
          {r.followup && (
            <Link
              to={`/follow-ups/${r.followup.id}`}
              className="mt-4 flex items-center gap-3 rounded-xl bg-brand-50 p-3 text-sm text-brand-900 ring-1 ring-inset ring-brand-100 transition hover:bg-brand-100"
            >
              <PhoneCall className="h-4 w-4 shrink-0 text-brand-700" aria-hidden="true" />
              <span className="min-w-0 flex-1">
                <span className="font-semibold">Follow-up: {label(r.followup.status)}</span>
                {r.followup.assigned_to && (
                  <span className="block truncate text-xs text-brand-700">{r.followup.assigned_to}</span>
                )}
              </span>
              <ArrowRight className="h-4 w-4 shrink-0" aria-hidden="true" />
            </Link>
          )}
        </Card>
        <Card title="Payment links" icon={Link2} className="lg:col-span-2" flush>
          <DataTable
            rows={r.payment_links}
            empty="No payment link yet. One is created when the report is ready."
            columns={[
              {
                key: "reference_id",
                title: "Reference",
                render: (l) => <span className="mono">{l.reference_id}</span>,
              },
              { key: "status", title: "Status", render: (l) => <Badge value={l.status} /> },
              { key: "amount_paise", title: "Amount", render: (l) => rupees(l.amount_paise) },
              { key: "sent_count", title: "Sent" },
              { key: "expires_at", title: "Expires", render: (l) => dateTime(l.expires_at) },
              { key: "paid_at", title: "Paid", render: (l) => dateTime(l.paid_at) },
            ]}
          />
        </Card>
      </div>
      <Modal
        open={cancelling}
        title="Cancel this request?"
        icon={TriangleAlert}
        danger
        onClose={() => setCancelling(false)}
        footer={
          <>
            <Button variant="secondary" onClick={() => setCancelling(false)}>
              Back
            </Button>
            <Button
              variant="danger"
              disabled={!reason.trim() || action.busy}
              loading={action.busy}
              onClick={async () => {
                if (await action.run(() => post(`report-requests/${id}/cancel`, { reason })))
                  setCancelling(false);
              }}
            >
              Cancel request
            </Button>
          </>
        }
      >
        <p className="text-sm text-slate-600">
          Open payment links are cancelled and the follow-up is closed.
        </p>
        <Field label="Reason (required)">
          <Textarea value={reason} onChange={(e) => setReason(e.target.value)} />
        </Field>
        <ErrorBox error={action.error} />
      </Modal>
    </>
  );
}
