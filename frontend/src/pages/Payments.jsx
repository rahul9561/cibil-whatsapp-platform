import { useState } from "react";
import { useSearchParams } from "react-router-dom";
import { Check, CreditCard, Link2, Receipt, Undo2, X } from "lucide-react";
import { post } from "../api/client";
import { useAuth } from "../auth/AuthContext";
import { dateTime, rupees } from "../components/format";
import {
  Badge,
  Button,
  Card,
  DataTable,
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
  Tabs,
  Textarea,
} from "../components/ui";
import { useAction } from "../components/useAction";
import { useList } from "../components/useList";

const TABS = [
  { key: "payments", text: "Payments", icon: Receipt },
  { key: "refunds", text: "Refunds", icon: Undo2 },
  { key: "payment-links", text: "Payment links", icon: Link2 },
];

export function Payments() {
  const [params, setParams] = useSearchParams();
  const tab = params.get("tab") || "payments";
  return (
    <>
      <PageHeader
        title="Payments & refunds"
        subtitle="Razorpay payments for reports, refunds waiting for approval, and payment links sent."
        icon={CreditCard}
      />
      <Tabs tabs={TABS} value={tab} onChange={(key) => setParams({ tab: key })} />
      {tab === "payments" && <PaymentList />}
      {tab === "refunds" && <RefundList />}
      {tab === "payment-links" && <LinkList />}
    </>
  );
}

function StatusFilter({ list, options }) {
  return (
    <Filters cols={3}>
      <Field label="Status">
        <Select
          value={list.filters.status || ""}
          onChange={(e) => list.setFilter("status", e.target.value)}
          options={options}
        />
      </Field>
    </Filters>
  );
}

function ListError({ error }) {
  if (!error) return null;
  return (
    <div className="px-4 pt-4 sm:px-5">
      <ErrorBox error={error} />
    </div>
  );
}

function PaymentList() {
  const { can } = useAuth();
  const list = useList("payments");
  const action = useAction(["payments", "refunds"]);
  const [target, setTarget] = useState(null);
  const [amount, setAmount] = useState("");
  const [reason, setReason] = useState("");

  const openRefund = (p) => {
    setTarget(p);
    setAmount(String(p.refundable_paise / 100));
    setReason("");
    action.clearError();
  };
  const paise = Math.round(Number(amount) * 100);

  return (
    <Card flush>
      <StatusFilter
        list={list}
        options={[
          ["", "Any"],
          ["captured", "Captured"],
          ["partially_refunded", "Partially refunded"],
          ["refunded", "Refunded"],
          ["failed", "Failed"],
        ]}
      />
      <ListError error={list.error} />
      <DataTable
        loading={list.isLoading}
        rows={list.rows}
        empty="No payments yet."
        columns={[
          {
            key: "report_ref",
            title: "Report",
            render: (p) => <span className="mono font-semibold text-slate-900">{p.report_ref}</span>,
          },
          {
            key: "customer_phone",
            title: "Customer",
            render: (p) => <span className="whitespace-nowrap">{p.customer_phone}</span>,
          },
          {
            key: "razorpay_payment_id",
            title: "Payment id",
            render: (p) => (
              <span className="mono text-xs text-slate-500">{p.reference || p.razorpay_payment_id}</span>
            ),
          },
          {
            key: "amount_paise",
            title: "Amount",
            render: (p) => <span className="font-semibold text-slate-900">{rupees(p.amount_paise)}</span>,
          },
          {
            key: "amount_refunded_paise",
            title: "Refunded",
            render: (p) =>
              p.amount_refunded_paise ? (
                <span className="text-red-700">{rupees(p.amount_refunded_paise)}</span>
              ) : (
                <span className="text-slate-400">—</span>
              ),
          },
          {
            key: "method",
            title: "Method",
            render: (p) => <span className="uppercase">{p.method || "—"}</span>,
          },
          { key: "status", title: "Status", render: (p) => <Badge value={p.status} /> },
          { key: "captured_at", title: "Captured", render: (p) => dateTime(p.captured_at) },
          {
            key: "actions",
            title: "",
            render: (p) =>
              can("refund.request") &&
              p.refundable_paise > 0 && (
                <Button variant="ghost" size="sm" icon={Undo2} onClick={() => openRefund(p)}>
                  Request refund
                </Button>
              ),
          },
        ]}
      />
      <Pagination page={list.page} count={list.count} onPage={list.setPage} />
      <Modal
        open={!!target}
        title={`Refund ${target?.report_ref || ""}`}
        icon={Undo2}
        onClose={() => setTarget(null)}
        footer={
          <>
            <Button variant="secondary" onClick={() => setTarget(null)}>
              Back
            </Button>
            <Button
              disabled={action.busy || !reason.trim() || !(paise > 0)}
              loading={action.busy}
              onClick={async () => {
                if (
                  await action.run(() =>
                    post(`payments/${target.id}/refunds`, { amount_paise: paise, reason }),
                  )
                )
                  setTarget(null);
              }}
            >
              Request refund
            </Button>
          </>
        }
      >
        <Field
          label="Amount (₹)"
          hint={target ? `Up to ${rupees(target.refundable_paise)} (minus refunds already in progress).` : ""}
        >
          <Input
            type="number"
            min="0.01"
            step="0.01"
            value={amount}
            onChange={(e) => setAmount(e.target.value)}
          />
        </Field>
        <Field label="Reason (required)">
          <Textarea value={reason} onChange={(e) => setReason(e.target.value)} />
        </Field>
        <Notice tone="info" className="mb-0">
          A different person with approval rights must approve it before money moves.
        </Notice>
        <ErrorBox error={action.error} />
      </Modal>
    </Card>
  );
}

function RefundList() {
  const { can, session } = useAuth();
  const list = useList("refunds");
  const action = useAction(["refunds", "payments"]);
  const [decision, setDecision] = useState(null); // { refund, approve }
  const [note, setNote] = useState("");

  return (
    <>
      {can("refund.approve") && (
        <Hint id="refunds" title="Four-eyes rule">
          A refund needs two people: one asks for it, a different person approves it. You can't approve your
          own request.
        </Hint>
      )}
      <Card flush>
        <StatusFilter
          list={list}
          options={[
            ["", "Any"],
            ["requested", "Awaiting approval"],
            ["processing", "Processing"],
            ["processed", "Processed"],
            ["rejected", "Rejected"],
            ["failed", "Failed"],
          ]}
        />
        <ListError error={list.error || action.error} />
        <DataTable
          loading={list.isLoading}
          rows={list.rows}
          empty="No refunds."
          emptyArt="done"
          columns={[
            {
              key: "report_ref",
              title: "Report",
              render: (r) => <span className="mono font-semibold text-slate-900">{r.report_ref}</span>,
            },
            {
              key: "customer_phone",
              title: "Customer",
              render: (r) => <span className="whitespace-nowrap">{r.customer_phone}</span>,
            },
            {
              key: "razorpay_payment_id",
              title: "Payment",
              render: (r) => <span className="mono text-xs text-slate-500">{r.razorpay_payment_id}</span>,
            },
            {
              key: "amount_paise",
              title: "Amount",
              render: (r) => <span className="font-semibold text-slate-900">{rupees(r.amount_paise)}</span>,
            },
            {
              key: "reason",
              title: "Reason",
              render: (r) => (
                <span className="block max-w-xs truncate" title={r.reason}>
                  {r.reason}
                </span>
              ),
            },
            { key: "status", title: "Status", render: (r) => <Badge value={r.status} /> },
            { key: "requested_by", title: "Requested by" },
            { key: "approved_by", title: "Decided by", render: (r) => r.approved_by || "—" },
            { key: "created_at", title: "Requested", render: (r) => dateTime(r.created_at) },
            {
              key: "actions",
              title: "",
              render: (r) =>
                can("refund.approve") &&
                r.status === "requested" &&
                (r.requested_by === session.user.email ? (
                  <span className="text-xs italic text-slate-500">Needs another approver</span>
                ) : (
                  <span className="flex gap-1">
                    <Button
                      variant="success"
                      size="sm"
                      icon={Check}
                      onClick={() => {
                        setNote("");
                        setDecision({ refund: r, approve: true });
                      }}
                    >
                      Approve
                    </Button>
                    <Button
                      variant="ghost-danger"
                      size="sm"
                      icon={X}
                      onClick={() => {
                        setNote("");
                        setDecision({ refund: r, approve: false });
                      }}
                    >
                      Reject
                    </Button>
                  </span>
                )),
            },
          ]}
        />
        <Pagination page={list.page} count={list.count} onPage={list.setPage} />
        <Modal
          open={!!decision}
          title={decision?.approve ? "Approve refund" : "Reject refund"}
          icon={decision?.approve ? Check : X}
          danger={!decision?.approve}
          onClose={() => setDecision(null)}
          footer={
            <>
              <Button variant="secondary" onClick={() => setDecision(null)}>
                Back
              </Button>
              <Button
                variant={decision?.approve ? "success" : "danger"}
                disabled={action.busy}
                loading={action.busy}
                onClick={async () => {
                  const verb = decision.approve ? "approve" : "reject";
                  if (await action.run(() => post(`refunds/${decision.refund.id}/${verb}`, { note })))
                    setDecision(null);
                }}
              >
                {decision?.approve ? `Approve ${rupees(decision?.refund.amount_paise)}` : "Reject"}
              </Button>
            </>
          }
        >
          {decision?.approve && (
            <Notice tone="warning" className="mb-0">
              {decision.refund.razorpay_payment_id?.startsWith("manual_")
                ? "This was paid outside Razorpay: return the money yourself before approving."
                : "The refund is sent to Razorpay immediately after approval."}
            </Notice>
          )}
          <Field label="Note">
            <Textarea value={note} onChange={(e) => setNote(e.target.value)} />
          </Field>
        </Modal>
      </Card>
    </>
  );
}

function LinkList() {
  const list = useList("payment-links");
  return (
    <Card flush>
      <StatusFilter
        list={list}
        options={[
          ["", "Any"],
          ["active", "Active"],
          ["paid", "Paid"],
          ["expired", "Expired"],
          ["cancelled", "Cancelled"],
          ["failed", "Failed"],
        ]}
      />
      <ListError error={list.error} />
      <DataTable
        loading={list.isLoading}
        rows={list.rows}
        empty="No payment links."
        columns={[
          {
            key: "reference_id",
            title: "Reference",
            render: (l) => <span className="mono font-semibold text-slate-900">{l.reference_id}</span>,
          },
          {
            key: "customer_phone",
            title: "Customer",
            render: (l) => <span className="whitespace-nowrap">{l.customer_phone}</span>,
          },
          { key: "status", title: "Status", render: (l) => <Badge value={l.status} /> },
          { key: "amount_paise", title: "Amount", render: (l) => rupees(l.amount_paise) },
          { key: "sent_count", title: "Sent" },
          { key: "expires_at", title: "Expires", render: (l) => dateTime(l.expires_at) },
          { key: "paid_at", title: "Paid", render: (l) => dateTime(l.paid_at) },
        ]}
      />
      <Pagination page={list.page} count={list.count} onPage={list.setPage} />
    </Card>
  );
}
