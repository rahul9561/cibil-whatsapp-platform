import { Link } from "react-router-dom";
import { ArrowDownLeft, ArrowRight, ArrowUpRight, MessageCircle } from "lucide-react";
import { dateTime, label } from "../components/format";
import {
  Badge,
  Card,
  DataTable,
  ErrorBox,
  Field,
  Filters,
  PageHeader,
  Pagination,
  Select,
} from "../components/ui";
import { useList } from "../components/useList";

function Direction({ value }) {
  const inbound = value === "in";
  const Icon = inbound ? ArrowDownLeft : ArrowUpRight;
  return (
    <span
      className={`inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-xs font-medium ${
        inbound ? "bg-slate-100 text-slate-700" : "bg-emerald-50 text-emerald-800"
      }`}
    >
      <Icon className="h-3.5 w-3.5" aria-hidden="true" />
      {inbound ? "In" : "Out"}
    </span>
  );
}

export function Messages() {
  const list = useList("messages");
  const { filters, setFilter } = list;
  return (
    <>
      <PageHeader
        title="WhatsApp messages"
        subtitle="Bodies are stored redacted; OTPs and personal answers are never kept."
        icon={MessageCircle}
      />
      <Card flush>
        <Filters cols={3}>
          <Field label="Direction">
            <Select
              value={filters.direction || ""}
              onChange={(e) => setFilter("direction", e.target.value)}
              options={[
                ["", "Both"],
                ["in", "From customers"],
                ["out", "From us"],
              ]}
            />
          </Field>
          <Field label="Status">
            <Select
              value={filters.status || ""}
              onChange={(e) => setFilter("status", e.target.value)}
              options={[
                ["", "Any"],
                ["queued", "Queued"],
                ["sent", "Sent"],
                ["delivered", "Delivered"],
                ["read", "Read"],
                ["failed", "Failed"],
                ["received", "Received"],
              ]}
            />
          </Field>
          <Field label="Type">
            <Select
              value={filters.type || ""}
              onChange={(e) => setFilter("type", e.target.value)}
              options={[
                ["", "Any"],
                ["text", "Text"],
                ["template", "Template"],
                ["interactive", "Buttons"],
                ["document", "Document"],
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
          rows={list.rows}
          empty="No messages match these filters."
          emptyArt="chat"
          columns={[
            { key: "created_at", title: "When", render: (m) => dateTime(m.created_at) },
            { key: "direction", title: "Direction", render: (m) => <Direction value={m.direction} /> },
            { key: "type", title: "Type", render: (m) => label(m.type) },
            {
              key: "body_redacted",
              title: "Message",
              render: (m) => (
                <span className="block max-w-md truncate" title={m.body_redacted}>
                  {m.template_name && (
                    <span className="mr-1.5 rounded bg-emerald-50 px-1.5 py-0.5 text-xs font-medium text-emerald-800">
                      {m.template_name}
                    </span>
                  )}
                  {m.body_redacted}
                </span>
              ),
            },
            { key: "status", title: "Status", render: (m) => <Badge value={m.status} /> },
            {
              key: "error_code",
              title: "Error",
              render: (m) =>
                m.error_code ? (
                  <span className="mono text-red-700">{m.error_code}</span>
                ) : (
                  <span className="text-slate-400">—</span>
                ),
            },
            {
              key: "customer",
              title: "",
              render: (m) =>
                m.customer && (
                  <Link className="link inline-flex items-center gap-1" to={`/customers/${m.customer}`}>
                    Customer
                    <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
                  </Link>
                ),
            },
          ]}
        />
        <Pagination page={list.page} count={list.count} onPage={list.setPage} />
      </Card>
    </>
  );
}
