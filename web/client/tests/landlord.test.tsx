import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MotionConfig } from "framer-motion";
import type { ReactNode } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { LandlordAccount, Listing, OwnershipDocument, QueueItem, Unit } from "../src/api/client";
import { ToastProvider } from "../src/design/Toast";
import { AccountPanel } from "../src/windows/Landlord/AccountPanel";
import { nextAttempt, OwnershipForm } from "../src/windows/Landlord/OwnershipForm";
import { dueText, itemTitle, Queue, queueChain } from "../src/windows/Landlord/Queue";
import { Units } from "../src/windows/Landlord/Units";
import { fakeApi } from "./fakeApi";

afterEach(() => {
  vi.restoreAllMocks();
  window.history.replaceState(null, "", "/");
});

function wrap(ui: ReactNode) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <MotionConfig reducedMotion="always">
        <ToastProvider>{ui}</ToastProvider>
      </MotionConfig>
    </QueryClientProvider>,
  );
}

const ok = (message: string, data: Record<string, unknown> = {}) => ({ ok: true, message, next_step: "", data });
const CAPTION = "In production: deed or management agreement, matched against city property records (assessing and registry of deeds). Simulated here, offline.";
const REASONS = ["Lease doesn't allow subletting", "Unit not available", "Subletter doesn't meet requirements", "Not a current tenant of this unit", "Other"];

const OPTIONS = {
  ownership_doc_kinds: [
    { value: "deed", label: "Deed" },
    { value: "management_agreement", label: "Management agreement" },
  ],
  ownership_upload_types: ["application/pdf", "image/png", "image/jpeg", "image/svg+xml"],
  landlord_reject_reasons: REASONS,
};

const DEED = { kind: "deed", owner_name: "Beacon Row Realty", parcel_id: "RP-02130-031", file_name: "deed_SAMPLE.svg" };
const AGREEMENT = { kind: "management_agreement", owner_name: "Elmwood Court Holdings LLC", parcel_id: "RP-02130-031", file_name: "management_agreement_SAMPLE.svg" };
const DEMO = {
  ownership: { beacon_row: [DEED, AGREEMENT] },
  samples: { "deed_SAMPLE.svg": "/samples/deed_SAMPLE.svg", "management_agreement_SAMPLE.svg": "/samples/management_agreement_SAMPLE.svg" },
};

function doc(over: Partial<OwnershipDocument> = {}): OwnershipDocument {
  return {
    id: 1,
    kind: "deed",
    kind_label: "Deed",
    file_name: "northline_deed_SAMPLE.pdf",
    owner_name: "Northline Properties LLC",
    parcel_id: "RP-02120-014",
    record_owner: "Northline Properties LLC",
    status: "pass",
    reason: "Ownership verified: the deed names Northline Properties LLC, the owner of parcel RP-02120-014 in city records.",
    next_step: "",
    uploaded_at: "2026-12-08T09:00:00",
    ...over,
  } as OwnershipDocument;
}

function account(over: Partial<LandlordAccount> = {}): LandlordAccount {
  return {
    landlord_id: 1,
    company: "Northline Properties",
    verified: true,
    reason: "Account verified: you can approve listings and subletters.",
    next_step: "",
    badge: "Ownership verified · deed + city record (simulated)",
    verified_via: "deed",
    verified_at: "2026-12-08T09:00:00",
    document: doc(),
    caption: CAPTION,
    blocked_listings: 0,
    trust: {
      caption: "Simulated checks.",
      passed: true,
      steps: [{ key: "owner", label: "Owner verified (deed + city record)", status: "pass", detail: "Northline Properties: deed matched." }],
    },
    ...over,
  } as LandlordAccount;
}

const CHAIN = {
  caption: "Simulated checks.",
  passed: false,
  steps: [
    { key: "owner" as const, label: "Owner verified (deed + city record)", status: "pass" as const, detail: "" },
    { key: "tenant" as const, label: "Tenant confirmed by owner", status: "pending" as const, detail: "Waiting for the landlord." },
    { key: "student" as const, label: "Student verified", status: "pass" as const, detail: "" },
  ],
};

function listing(over: Partial<Listing> = {}): Listing {
  return {
    id: 221,
    sublessor_id: 9,
    neighborhood: "Allston",
    rent: 1050,
    start_date: "2027-01-04",
    end_date: "2027-06-26",
    dates_adjusted: false,
    status: "pending_landlord",
    headline: "Waiting for Northline Properties to approve your listing.",
    next_step: "",
    can_resend: false,
    landlord_company: "Northline Properties",
    landlord_verified: true,
    badge: "Synthetic",
    facts: ["Furnished"],
    description: "Private room in a 3-bedroom apartment in Allston.",
    listing_text: null,
    roommates: ["Kai", "Lena"],
    household: { bedtime: "after 1", noise: "lively" },
    price_text: null,
    is_live: false,
    lease_on_file: true,
    lease_end: "2027-08-31",
    tenant_confirmed_at: null,
    trust: CHAIN,
    photos: [],
    ...over,
  } as Listing;
}

function item(over: Partial<QueueItem> = {}): QueueItem {
  return {
    approval_id: 7,
    kind: "listing",
    requested_at: "2026-12-08T09:00:00",
    remind_at: "2026-12-10T09:00:00",
    expire_at: "2026-12-11T09:00:00",
    reminded: false,
    listing: listing(),
    sublessor_name: "Ava",
    sublessor_school: "Northeastern University",
    sublessor_verified: true,
    match_id: null,
    subletter_name: null,
    subletter_school: null,
    subletter_verified: false,
    their_start: null,
    their_end: null,
    sublet_start: null,
    sublet_end: null,
    covered_pct: null,
    answers: null,
    roommates_approved: [],
    matched_at: null,
    tenant_confirmation: "Approving confirms Ava is your current tenant.",
    subletter_trust: null,
    ...over,
  } as QueueItem;
}

const SUBLETTER_ITEM = item({
  approval_id: 8,
  kind: "subletter",
  match_id: 3,
  listing: listing({ neighborhood: "Mission Hill", rent: 1150, status: "live" }),
  sublessor_name: "Maya",
  subletter_name: "Leo",
  subletter_school: "Drexel University",
  subletter_verified: true,
  their_start: "2027-01-03",
  their_end: "2027-06-30",
  sublet_start: "2027-01-03",
  sublet_end: "2027-06-30",
  covered_pct: 100,
  answers: { bedtime: "11 to 1", cleanliness: "very tidy", guests: "sometimes", noise: "quiet", smoking: "no", pets: "none" },
  roommates_approved: ["Priya", "Sam"],
  matched_at: "2026-12-08T09:00:00",
  tenant_confirmation: null,
  subletter_trust: { caption: "", passed: true, steps: [{ key: "student", label: "Student verified", status: "pass", detail: "Leo: school email confirmed." }] },
});

describe("Verify ownership: Fill demo values order (F12)", () => {
  it("F12 Fill demo values fills the deed first, then the management agreement after the deed failed", () => {
    expect(nextAttempt([DEED, AGREEMENT], null)).toBe(DEED);
    expect(nextAttempt([DEED, AGREEMENT], doc({ kind: "deed", owner_name: DEED.owner_name, parcel_id: DEED.parcel_id, status: "fail" }))).toBe(AGREEMENT);
    expect(nextAttempt([DEED, AGREEMENT], doc({ kind: "management_agreement", owner_name: AGREEMENT.owner_name, parcel_id: AGREEMENT.parcel_id }))).toBe(AGREEMENT);
    expect(nextAttempt([DEED, AGREEMENT], doc({ owner_name: "Someone else" }))).toBe(DEED);
    expect(nextAttempt([], null)).toBeNull();
  });
});

describe("AccountPanel (L1b, F6, R-TRUST-04)", () => {
  it("L1b a verified account shows its badge, the Simulated check badge and the evidence behind it", async () => {
    fakeApi({ "/api/form-options": OPTIONS, "/api/demo-values": DEMO });
    wrap(<AccountPanel account={account()} userId={1} personaKey="northline" />);
    expect(screen.getByText("Ownership verified · deed + city record (simulated)")).toBeInTheDocument();
    expect(screen.getByText("Simulated check")).toBeInTheDocument();
    expect(screen.getByText("Synthetic")).toBeInTheDocument();
    await userEvent.click(screen.getByText("How this account was verified"));
    expect(screen.getByText("Deed · northline_deed_SAMPLE.pdf")).toBeVisible();
    expect(screen.getByText("RP-02120-014")).toBeVisible();
    expect(screen.getAllByText("Northline Properties LLC")).toHaveLength(2);
    expect(screen.getByText(CAPTION)).toBeVisible();
    expect(screen.queryByRole("button", { name: "Submit for verification" })).not.toBeInTheDocument();
  });

  it("F6 an unverified account says why with the next step, counts its blocked listings and offers the form", () => {
    fakeApi({ "/api/form-options": OPTIONS, "/api/demo-values": DEMO });
    const reason = "The document names Quick Keys Holdings LLC, but city records list Larkmoor Realty Trust LLC as the owner of parcel RP-02134-022.";
    wrap(
      <AccountPanel
        account={account({
          company: "Quick Keys Management",
          verified: false,
          badge: "Ownership not verified",
          verified_via: null,
          verified_at: null,
          blocked_listings: 1,
          reason,
          next_step: "Upload a management agreement signed by Larkmoor Realty Trust LLC, or contact support.",
          document: doc({ status: "fail", owner_name: "Quick Keys Holdings LLC", record_owner: "Larkmoor Realty Trust LLC", reason, next_step: "Upload a management agreement signed by Larkmoor Realty Trust LLC, or contact support." }),
          trust: { caption: "", passed: false, steps: [{ key: "owner", label: "Owner verified (deed + city record)", status: "fail", detail: reason }] },
        })}
        userId={3}
        personaKey="quick_keys"
      />,
    );
    const result = screen.getByRole("status", { name: "Ownership check result" });
    expect(within(result).getByText("Simulated check failed")).toBeInTheDocument();
    expect(within(result).getByText(reason)).toBeInTheDocument();
    expect(within(result).getByText(/^Next: Upload a management agreement/)).toBeInTheDocument();
    expect(screen.getAllByText(reason)).toHaveLength(1); // the chain doesn't repeat it
    expect(screen.getByText(/1 listing is blocked until you verify/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Submit for verification" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Fill demo values" })).not.toBeInTheDocument(); // no attempt for Quick Keys
  });

  it("RT_OWN_03 a document waiting for staff review shows amber and hides the form (a second one is refused)", () => {
    fakeApi({ "/api/form-options": OPTIONS, "/api/demo-values": DEMO });
    wrap(
      <AccountPanel
        account={account({
          verified: false,
          badge: "Ownership not verified",
          document: doc({ status: "pending", record_owner: null, reason: "We couldn't find parcel RP-9 in city records.", next_step: "Staff will review it within one business day." }),
        })}
        userId={4}
        personaKey="beacon_row"
      />,
    );
    expect(screen.getByText("Waiting for staff review")).toBeInTheDocument();
    expect(screen.getByText("Not in city records")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Submit for verification" })).not.toBeInTheDocument();
  });
});

describe("OwnershipForm (F12)", () => {
  it("F12 Fill demo values attaches the sample deed and Submit sends one multipart POST with the typed fields and the file", async () => {
    let sent: FormData | null = null;
    const svg = '<svg xmlns="http://www.w3.org/2000/svg"><text>SYNTHETIC SAMPLE · NOT A LEGAL DOCUMENT</text></svg>';
    const calls = fakeApi({
      "/api/form-options": OPTIONS,
      "/api/demo-values": DEMO,
      "/api/landlords/4/ownership": (_url: string, init?: RequestInit) => {
        sent = init?.body as FormData;
        return { ok: false, message: "The document names Beacon Row Realty, but ...", next_step: "Upload a management agreement ...", data: { check: "fail", document_id: 9 } };
      },
    });
    const fetchSpy = calls.getMockImplementation();
    calls.mockImplementation(async (input, init) => {
      const url = typeof input === "string" ? input : input instanceof URL ? input.href : input.url;
      if (url.endsWith("/samples/deed_SAMPLE.svg")) return new Response(svg, { headers: { "Content-Type": "image/svg+xml" } });
      return fetchSpy ? fetchSpy(input, init) : new Response("{}");
    });
    wrap(<OwnershipForm userId={4} personaKey="beacon_row" latest={null} />);
    await userEvent.click(await screen.findByRole("button", { name: "Fill demo values" }));
    expect(await screen.findByText("deed_SAMPLE.svg")).toBeInTheDocument();
    expect(screen.getByText("Synthetic sample")).toBeInTheDocument();
    expect(screen.getByLabelText("Owner name (as on the document)")).toHaveValue("Beacon Row Realty");
    expect(screen.getByLabelText(/^Parcel ID/)).toHaveValue("RP-02130-031");
    expect(screen.getByRole("radio", { name: "Deed" })).toBeChecked();
    await userEvent.click(screen.getByRole("button", { name: "Submit for verification" }));
    await waitFor(() => expect(sent).not.toBeNull());
    const form = sent as unknown as FormData;
    expect(form.get("kind")).toBe("deed");
    expect(form.get("owner_name")).toBe("Beacon Row Realty");
    expect(form.get("parcel_id")).toBe("RP-02130-031");
    expect((form.get("file") as File).name).toBe("deed_SAMPLE.svg");
    // A recorded check result shows on the account panel, not as a refusal here.
    await waitFor(() => expect(screen.getByRole("button", { name: "Submit for verification" })).not.toBeDisabled());
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
    expect(screen.getByLabelText("Owner name (as on the document)")).toHaveValue(""); // starts over for the next attempt
  });

  it("R-UX-01 a refusal that records nothing (a blank field) shows here with its next step", async () => {
    fakeApi({
      "/api/form-options": OPTIONS,
      "/api/demo-values": DEMO,
      "/api/landlords/4/ownership": {
        ok: false,
        message: "Type the owner name and the parcel ID exactly as they appear on the document.",
        next_step: "Fill in both fields and submit again.",
        data: {},
      },
    });
    wrap(<OwnershipForm userId={4} personaKey="beacon_row" latest={null} />);
    await userEvent.click(screen.getByRole("button", { name: "Submit for verification" }));
    const alert = await screen.findByRole("alert");
    expect(within(alert).getByText("Type the owner name and the parcel ID exactly as they appear on the document.")).toBeInTheDocument();
    expect(within(alert).getByText("Fill in both fields and submit again.")).toBeInTheDocument();
  });
});

describe("Queue (L1, L12, F8)", () => {
  it("L1 a listing item shows the tenant confirmation, the lease, the three-step chain, the due times and every reject reason", () => {
    fakeApi({});
    wrap(<Queue items={[item({ listing: listing({ listing_text: "Lease requires owner consent; not confirmed" }) })]} landlordUserId={1} reasons={REASONS} verified />);
    const card = screen.getByRole("article", { name: "Listing: Allston · $1,050/month" });
    expect(within(card).getByText("Approving confirms Ava is your current tenant.")).toBeInTheDocument();
    expect(within(card).getByText(/^Lease on file · lease ends Aug 31, 2027/)).toBeInTheDocument();
    expect(within(card).getByText("From the sublessor: “Lease requires owner consent; not confirmed”")).toBeInTheDocument();
    expect(within(card).getByRole("button", { name: /Chain of trust/ })).toHaveAccessibleName(/Owner verified.*Tenant confirmed by owner.*Student verified/);
    expect(within(card).getByText("Requested Tue, Dec 8, 9:00 AM · reminder Thu, Dec 10, 9:00 AM · expires Fri, Dec 11, 9:00 AM")).toBeInTheDocument();
    const options = within(within(card).getByLabelText("Reason to reject")).getAllByRole("option").map((o) => o.textContent);
    expect(options).toEqual(["Pick a reason to reject", ...REASONS]);
    expect(within(card).getAllByText("Synthetic")).toHaveLength(2); // the listing and its sublessor (R-DATA-02)
  });

  it("L1 Approve sends one decision and then holds the buttons", async () => {
    const bodies: unknown[] = [];
    fakeApi({
      "/api/landlord-approvals/7/listing": (_u: string, init?: RequestInit) => {
        bodies.push(JSON.parse(String(init?.body)));
        return ok("Approved: the listing is live.");
      },
    });
    wrap(<Queue items={[item()]} landlordUserId={1} reasons={REASONS} verified />);
    await userEvent.click(screen.getByRole("button", { name: "Approve" }));
    await waitFor(() => expect(bodies).toEqual([{ landlord_user_id: 1, approve: true, reason: null }]));
    await screen.findByText("Approved: the listing is live.");
    // Decided: no second decision while the refetch is on its way.
    expect(screen.getByRole("button", { name: "Approve" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "Reject" })).toBeDisabled();
  });

  it("L1 Reject sends the reason picked", async () => {
    const bodies: unknown[] = [];
    fakeApi({
      "/api/landlord-approvals/7/listing": (_u: string, init?: RequestInit) => {
        bodies.push(JSON.parse(String(init?.body)));
        return ok("Rejected: Lease doesn't allow subletting.");
      },
    });
    wrap(<Queue items={[item()]} landlordUserId={1} reasons={REASONS} verified />);
    await userEvent.selectOptions(screen.getByLabelText("Reason to reject"), "Lease doesn't allow subletting");
    await userEvent.click(screen.getByRole("button", { name: "Reject" }));
    await waitFor(() => expect(bodies).toHaveLength(1));
    expect(bodies[0]).toEqual({ landlord_user_id: 1, approve: false, reason: "Lease doesn't allow subletting" });
  });

  it("L12 R-PRIV-01 a subletter item shows name, school, dates, coverage, six answers and the roommates; no email, budget, work area, commute or note", () => {
    fakeApi({});
    wrap(<Queue items={[SUBLETTER_ITEM]} landlordUserId={1} reasons={REASONS} verified />);
    const card = screen.getByRole("article", { name: "Subletter for unit: Leo for Maya's room in Mission Hill · $1,150/month" });
    expect(within(card).getByText("Drexel University")).toBeInTheDocument();
    expect(within(card).getByText("School email verified")).toBeInTheDocument();
    expect(within(card).getByText(/Their dates: Jan 3 to Jun 30, 2027 · the sublet would run Jan 3 to Jun 30, 2027 \(100% of their dates\)/)).toBeInTheDocument();
    expect(within(within(card).getByRole("list", { name: "Their answers" })).getAllByRole("listitem")).toHaveLength(6);
    expect(within(card).getByText(/roommates who approved: Priya, Sam/)).toBeInTheDocument();
    expect(within(card).getByRole("button", { name: /Chain of trust/ })).toHaveAccessibleName(/Owner verified.*Tenant confirmed.*Student verified: passed/);
    expect(card.textContent).not.toMatch(/@|budget|work area|commute/i);
    expect(within(card).queryByText(/Illustrative photo/)).not.toBeInTheDocument(); // people never get photos
  });

  it("F8 a refused approval shows the refusal with its next step inside the item, which stays", async () => {
    fakeApi({
      "/api/landlord-approvals/8/subletter": {
        ok: false,
        message: "This subletter already has an active sublet.",
        next_step: "Reject this request with a reason; their other sublet is already approved.",
        data: {},
      },
    });
    wrap(<Queue items={[SUBLETTER_ITEM]} landlordUserId={1} reasons={REASONS} verified />);
    await userEvent.click(screen.getByRole("button", { name: "Approve" }));
    const alert = await screen.findByRole("alert");
    expect(within(alert).getByText("This subletter already has an active sublet.")).toBeInTheDocument();
    expect(within(alert).getByText("Reject this request with a reason; their other sublet is already approved.")).toBeInTheDocument();
    expect(screen.getByRole("article", { name: /^Subletter for unit: Leo/ })).toBeInTheDocument();
  });

  it("shows an empty state that says where requests come from", () => {
    fakeApi({});
    const { rerender } = wrap(<Queue items={[]} landlordUserId={1} reasons={REASONS} verified />);
    expect(screen.getByText("No requests waiting")).toBeInTheDocument();
    expect(screen.getByText(/appear here within about 2 seconds/)).toBeInTheDocument();
    rerender(
      <QueryClientProvider client={new QueryClient()}>
        <Queue items={[]} landlordUserId={1} reasons={REASONS} verified={false} />
      </QueryClientProvider>,
    );
    expect(screen.getByText(/once ownership is verified/)).toBeInTheDocument();
  });

  it("composes the chain and the labels from the item", () => {
    expect(queueChain(item()).steps.map((s) => s.key)).toEqual(["owner", "tenant", "student"]);
    const chain = queueChain(SUBLETTER_ITEM);
    expect(chain.steps.map((s) => s.detail)).toEqual(["", "Waiting for the landlord.", "Leo: school email confirmed."]);
    expect(dueText(item({ reminded: true }))).toContain("reminder Thu, Dec 10, 9:00 AM (sent)");
    expect(itemTitle(item()).kind).toBe("Listing");
    expect(itemTitle(SUBLETTER_ITEM).kind).toBe("Subletter for unit");
  });
});

describe("Units", () => {
  const unit = (id: number, over: Partial<Unit> = {}): Unit =>
    ({ listing_id: id, neighborhood: `Place ${id}`, rent: 1000 + id, status: "live", status_text: "Live", sublessor_name: "Ava", deal: null, background: false, photos: [], ...over }) as Unit;

  it("lists units with a deal or request, and folds the background units away until opened", async () => {
    wrap(
      <Units
        units={[
          unit(1, { status: "on_hold", status_text: "On hold for an approved subletter", deal: "Leo · Landlord approved: ready to sign" }),
          unit(2),
          unit(3, { background: true, neighborhood: "Brighton" }),
          unit(4, { background: true, neighborhood: "Fenway" }),
        ]}
      />,
    );
    expect(screen.getByRole("heading", { name: "Your units (4)" })).toBeInTheDocument();
    expect(screen.getByText("Deal: Leo · Landlord approved: ready to sign")).toBeInTheDocument();
    expect(screen.getByText("No deal yet")).toBeInTheDocument();
    expect(screen.getByText("All synthetic")).toBeInTheDocument();
    expect(screen.queryByText("Brighton")).not.toBeInTheDocument();
    await userEvent.click(screen.getByText(/Background units \(2 rooms\)/));
    expect(await screen.findByText("Brighton")).toBeInTheDocument();
  });
});
