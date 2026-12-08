import { describe, expect, it } from "vitest";
import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { mockApi, page, renderApp, respond, session } from "./helpers";

describe("sign-in", () => {
  it("goes login -> 2FA -> dashboard", async () => {
    let me = respond(403, { detail: "Authentication required." });
    const api = mockApi({
      "GET auth/me": () => me,
      "POST auth/login": () => session({ verified: false }),
      "POST auth/2fa/verify": () => (me = session()),
    });
    renderApp("/");
    const user = userEvent.setup();
    await user.type(await screen.findByLabelText("Email"), "me@example.com");
    await user.type(screen.getByLabelText("Password"), "a-long-password");
    await user.click(screen.getByRole("button", { name: "Sign in" }));
    await user.type(await screen.findByLabelText(/6-digit code/), "123456");
    await user.click(screen.getByRole("button", { name: "Continue" }));
    expect(await screen.findByRole("heading", { name: "Dashboard" })).toBeInTheDocument();
    expect(api.calls.find((c) => c.path === "auth/2fa/verify").body).toEqual({ token: "123456" });
  });

  it("shows QR enrolment when 2FA is required but not set up", async () => {
    mockApi({
      "GET auth/me": session({ verified: false, enrolled: false }),
      "POST auth/2fa/setup": { otpauth_url: "otpauth://totp/CIBIL:me?secret=ABC" },
    });
    renderApp("/");
    await userEvent.setup().click(await screen.findByRole("button", { name: "Start setup" }));
    expect(await screen.findByText(/Scan this code/)).toBeInTheDocument();
  });

  it("shows the server's error on a bad password", async () => {
    mockApi({
      "GET auth/me": respond(403, {}),
      "POST auth/login": respond(400, { detail: "Invalid email or password." }),
    });
    renderApp("/login");
    const user = userEvent.setup();
    await user.type(await screen.findByLabelText("Email"), "x@example.com");
    await user.type(screen.getByLabelText("Password"), "wrong");
    await user.click(screen.getByRole("button", { name: "Sign in" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Invalid email or password.");
  });

  it("shows an error instead of crashing when the API sends a web page", async () => {
    mockApi({
      "GET auth/me": respond(403, {}),
      "POST auth/login": { detail: "<!doctype html>" },
    });
    renderApp("/login");
    const user = userEvent.setup();
    await user.type(await screen.findByLabelText("Email"), "x@example.com");
    await user.type(screen.getByLabelText("Password"), "a-long-password");
    await user.click(screen.getByRole("button", { name: "Sign in" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(/Unexpected sign-in response/);
  });
});

describe("role-aware navigation", () => {
  it("agents see their tools but not admin pages", async () => {
    mockApi({
      "GET auth/me": session({
        role: "agent",
        caps: [
          "dashboard.view",
          "customer.view",
          "report.view",
          "payment.view",
          "followup.view",
          "followup.manage",
        ],
      }),
    });
    renderApp("/");
    const nav = await screen.findByRole("navigation", { name: "Main" });
    expect(within(nav).getByText("Follow-ups")).toBeInTheDocument();
    for (const hidden of ["Staff", "Audit log", "Revenue", "Settings"]) {
      expect(within(nav).queryByText(hidden)).not.toBeInTheDocument();
    }
  });

  it("blocks direct navigation to a page the role can't use", async () => {
    mockApi({ "GET auth/me": session({ role: "agent", caps: ["dashboard.view"] }) });
    renderApp("/staff");
    expect(await screen.findByText(/don't have access/)).toBeInTheDocument();
  });
});

describe("follow-up list", () => {
  it("filters by open, closed, all and status", async () => {
    const api = mockApi({ "GET auth/me": session(), "GET follow-ups": page([]) });
    renderApp("/follow-ups");
    const user = userEvent.setup();
    const lastQuery = () => {
      const { url } = api.calls.filter((c) => c.path === "follow-ups").at(-1);
      return Object.fromEntries(new URL(url, "http://x").searchParams);
    };
    const show = await screen.findByLabelText("Show");
    expect(lastQuery()).toEqual({ open: "true" });
    await user.selectOptions(show, "All");
    await waitFor(() => expect(lastQuery()).toEqual({}));
    expect(show).toHaveDisplayValue("All");
    await user.selectOptions(show, "Closed");
    await waitFor(() => expect(lastQuery()).toEqual({ open: "false" }));
    await user.selectOptions(show, "Open");
    await waitFor(() => expect(lastQuery()).toEqual({ open: "true" }));
    await user.selectOptions(screen.getByLabelText("Status"), "Closed — paid");
    await waitFor(() => expect(lastQuery()).toEqual({ status: "closed_paid" }));
    expect(show).toHaveDisplayValue("All");
  });
});

describe("follow-up detail", () => {
  it("adds a note", async () => {
    const notes = [];
    const api = mockApi({
      "GET auth/me": session(),
      "GET follow-ups/f1": {
        id: "f1",
        report_request: "r1",
        report_ref: "CR-ABC",
        customer_phone: "+91 98******10",
        amount_paise: 9900,
        status: "open",
        priority: 2,
        escalation_level: 0,
        assigned_to: null,
        closed_at: null,
      },
      "GET follow-ups/f1/notes": () => notes,
      "GET follow-ups/f1/reminders": [],
      "GET follow-ups/assignees": [{ id: "u1", email: "agent@example.com", role: "agent" }],
      "POST follow-ups/f1/notes": ({ body }) => {
        const note = { id: "n1", author: "me@example.com", created_at: new Date().toISOString(), ...body };
        notes.push(note);
        return note;
      },
    });
    renderApp("/follow-ups/f1");
    const user = userEvent.setup();
    await user.type(await screen.findByPlaceholderText(/What happened/), "Called, will pay tonight");
    await user.click(screen.getByRole("button", { name: "Add note" }));
    expect(await screen.findByText("Called, will pay tonight")).toBeInTheDocument();
    expect(api.calls.find((c) => c.method === "POST").body).toMatchObject({
      body: "Called, will pay tonight",
      channel: "call",
    });
  });
});

describe("payment outside Razorpay", () => {
  const request = {
    id: "r1",
    public_ref: "CR-ABC",
    customer: "c1",
    customer_phone: "+91 98******10",
    report_type: "cibil",
    report_status: "awaiting_payment",
    payment_status: "awaiting_payment",
    delivery_status: "not_delivered",
    price_paise: 9900,
    otp_attempts: 0,
    otp_resends: 0,
    payment_links: [],
  };

  it("lets an admin mark the request as paid, with a reference", async () => {
    const api = mockApi({
      "GET auth/me": session(),
      "GET report-requests/r1": request,
      "POST report-requests/r1/manual-payment": { id: "l1", status: "paid" },
    });
    renderApp("/report-requests/r1");
    const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: "Mark as paid" }));
    const dialog = await screen.findByRole("dialog");
    const confirm = within(dialog).getByRole("button", { name: "Mark as paid" });
    expect(confirm).toBeDisabled();
    await user.type(within(dialog).getByLabelText("UTR / transaction number"), "412345678901");
    await user.click(confirm);
    expect(await screen.findByText(/Payment recorded/)).toBeInTheDocument();
    expect(api.calls.find((c) => c.method === "POST").body).toEqual({
      method: "upi",
      reference: "412345678901",
    });
  });

  it("moves on from payment to delivery without a manual refresh", async () => {
    let current = request;
    mockApi({
      "GET auth/me": session(),
      "GET report-requests/r1": () => current,
      "POST report-requests/r1/manual-payment": () => {
        current = { ...request, payment_status: "paid" };
        return { id: "l1", status: "paid" };
      },
    });
    renderApp("/report-requests/r1");
    const user = userEvent.setup();
    expect((await screen.findAllByText("Not generated yet")).length).toBeGreaterThan(0);
    await user.click(screen.getByRole("button", { name: "Mark as paid" }));
    const dialog = await screen.findByRole("dialog");
    await user.type(within(dialog).getByLabelText("UTR / transaction number"), "412345678901");
    await user.click(within(dialog).getByRole("button", { name: "Mark as paid" }));
    expect((await screen.findAllByText("Preparing report")).length).toBeGreaterThan(0);
    expect(screen.queryByText("Awaiting payment")).not.toBeInTheDocument();
    current = { ...current, report_status: "generated", delivery_status: "sent" };
    await waitFor(() => expect(screen.getAllByText("Generated").length).toBeGreaterThan(1), {
      timeout: 8000,
    });
    expect(screen.getByText("Sent", { selector: "dd *" })).toBeInTheDocument();
  }, 20000);

  it("is hidden from staff without the permission", async () => {
    mockApi({
      "GET auth/me": session({ role: "agent", caps: ["report.view", "payment.resend_link"] }),
      "GET report-requests/r1": request,
    });
    renderApp("/report-requests/r1");
    expect(await screen.findByRole("button", { name: "Resend payment link" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Mark as paid" })).not.toBeInTheDocument();
  });
});

describe("refunds", () => {
  it("never offers approval on your own refund request", async () => {
    mockApi({
      "GET auth/me": session({ email: "me@example.com" }),
      "GET refunds": page([
        {
          id: "a",
          razorpay_payment_id: "pay_1",
          report_ref: "CR-TEST0001",
          customer_phone: "+91 98******10",
          amount_paise: 100,
          reason: "mine",
          status: "requested",
          requested_by: "me@example.com",
        },
        {
          id: "b",
          razorpay_payment_id: "pay_2",
          amount_paise: 200,
          reason: "theirs",
          status: "requested",
          requested_by: "other@example.com",
        },
      ]),
    });
    renderApp("/payments?tab=refunds");
    expect(await screen.findByText("Needs another approver")).toBeInTheDocument();
    expect(screen.getAllByRole("button", { name: "Approve" })).toHaveLength(1);
    expect(screen.getByText("+91 98******10")).toBeInTheDocument();
    expect(screen.getByText("CR-TEST0001")).toBeInTheDocument();
  });
});

describe("customers", () => {
  it("shows full details without a reveal step when the API sends them unmasked", async () => {
    mockApi({
      "GET auth/me": session(),
      "GET customers/c1": {
        id: "c1",
        phone: "919876543210",
        name: "Rahul Sharma",
        pan: "ABCDE1234F",
        email: "rahul@example.com",
        dob: "1990-01-31",
        pincode: "110001",
        gender: "",
        created_at: null,
        pii_unmasked: true,
      },
      "GET customers/c1/timeline": [],
      "GET customers/c1/documents": [
        {
          id: "d1",
          kind: "pan_card",
          content_type: "image/jpeg",
          size_bytes: 204800,
          details_read: true,
          report_ref: "CR-TEST0001",
          created_at: null,
          purge_after: null,
          purged_at: null,
        },
      ],
    });
    renderApp("/customers/c1");
    expect(await screen.findByRole("heading", { name: "Rahul Sharma" })).toBeInTheDocument();
    const open = await screen.findByRole("link", { name: "Open" });
    expect(open).toHaveAttribute("href", "/api/v1/customers/c1/documents/d1");
    expect(screen.getByText("PAN card · Photo")).toBeInTheDocument();
    expect(screen.getByText("ABCDE1234F")).toBeInTheDocument();
    expect(screen.getByText("110001")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Reveal details…" })).not.toBeInTheDocument();
  });

  it("requires a reason before revealing PII", async () => {
    const api = mockApi({
      "GET auth/me": session(),
      "GET customers/c1": {
        id: "c1",
        phone: "+91 98******10",
        name: "R*** S***",
        pan: "AB******4F",
        email: "",
        gender: "",
        created_at: null,
      },
      "GET customers/c1/timeline": [],
      "GET customers/c1/documents": [],
      "POST customers/c1/reveal": { phone: "919876543210" },
    });
    renderApp("/customers/c1");
    const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: "Reveal details…" }));
    const dialog = screen.getByRole("dialog");
    const reveal = within(dialog).getByRole("button", { name: "Reveal" });
    expect(reveal).toBeDisabled();
    await user.type(within(dialog).getByPlaceholderText(/customer called/), "customer called about payment");
    await user.click(reveal);
    expect(await screen.findByText("919876543210")).toBeInTheDocument();
    await waitFor(() =>
      expect(api.calls.find((c) => c.path === "customers/c1/reveal").body).toEqual({
        fields: ["phone"],
        reason: "customer called about payment",
      }),
    );
  });
});

describe("follow-up search by number", () => {
  it("sends the number to the API, never puts it in the URL, and looks at closed ones too", async () => {
    const api = mockApi({ "GET auth/me": session(), "GET follow-ups": page([]) });
    renderApp("/follow-ups");
    const user = userEvent.setup();
    const lastQuery = () => {
      const { url } = api.calls.filter((c) => c.path === "follow-ups").at(-1);
      return Object.fromEntries(new URL(url, "http://x").searchParams);
    };
    await user.type(await screen.findByLabelText("Customer number"), "98765 43210");
    await user.click(screen.getByRole("button", { name: "Search" }));
    await waitFor(() => expect(lastQuery()).toEqual({ page: "1", phone: "98765 43210" }));
    expect(window.location.search).not.toContain("98765");
    expect(await screen.findByText(/No follow-up for that exact number/)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Clear" }));
    await waitFor(() => expect(lastQuery()).toEqual({ page: "1", open: "true" }));
  });
});
