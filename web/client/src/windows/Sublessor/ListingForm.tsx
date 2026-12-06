import { keepPreviousData, useQuery, useQueryClient } from "@tanstack/react-query";
import { FileText, Lightbulb, Sparkles } from "lucide-react";
import { useState, type FormEvent } from "react";
import { api, ApiError, keys, type ApiResult, type DemoValues, type FormOptions, type LandlordOption, type ListingBody } from "../../api/client";
import { Badge } from "../../design/Badge";
import { Button } from "../../design/Button";
import { Card } from "../../design/Card";
import { Refusal } from "../../design/Refusal";
import { useToast } from "../../design/Toast";
import { ROOM_TYPES } from "../../features/swipe/RoomCard";
import { Field, Segmented } from "../fields";

/** The room facts a sublessor can state (the Streamlit form's FACTS). A fact left unticked reads
 * "not listed" on cards, never "no" (root 6.1). */
export const FACTS = [
  ["furnished", "Furnished"],
  ["laundry_in_unit", "In-unit laundry"],
  ["private_bath", "Private bathroom"],
  ["step_free", "Step-free entry"],
  ["elevator", "Elevator"],
] as const;
type Fact = (typeof FACTS)[number][0];

const HOUSEHOLD_TITLES: Record<string, string> = {
  bedtime: "Bedtime",
  cleanliness: "Tidiness",
  guests: "Guests",
  noise: "Noise at home",
  smoking_ok: "Smoking at home",
  pets_ok: "Pets at home",
};

/** Upload types the lease field accepts (the ownership upload's, web 3.1). Only the name is kept. */
const LEASE_TYPES = "application/pdf,image/png,image/jpeg,image/svg+xml";

export interface ListingDraft {
  neighborhood: string;
  zip_code: string;
  room_type: string;
  beds: string;
  rent: string;
  start_date: string;
  end_date: string;
  lease_end: string;
  lease_file_name: string;
  listing_text: string;
  roommates: string;
  landlord_id: string;
  facts: Record<Fact, boolean>;
  household: Record<string, string>;
}

/** The first Aug 31 on or after a sublet's end: most Boston leases run Sep 1 to Aug 31 (the cast's
 * `lease_end_for`). */
export function leaseEndFor(end: string): string {
  const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(end);
  if (!match) return "";
  const year = Number(match[1]);
  return `${end <= `${year}-08-31` ? year : year + 1}-08-31`;
}

export function listingDefaults(o: FormOptions, landlords: LandlordOption[]): ListingDraft {
  const period = o.periods[0];
  const household: Record<string, string> = {};
  for (const [q, choices] of Object.entries(o.household_questions)) {
    household[q] = o.default_answers[q] ?? choices[0]?.value ?? "";
  }
  return {
    neighborhood: "",
    zip_code: "",
    room_type: o.room_types[0] ?? "private_room",
    beds: "2",
    rent: "1200",
    start_date: period?.start ?? "",
    end_date: period?.end ?? "",
    lease_end: leaseEndFor(period?.end ?? ""),
    lease_file_name: "",
    listing_text: "",
    roommates: "",
    landlord_id: String(landlords[0]?.landlord_id ?? ""),
    facts: { furnished: false, laundry_in_unit: false, private_bath: false, step_free: false, elevator: false },
    household,
  };
}

const str = (v: unknown, fallback: string) => (typeof v === "string" ? v : typeof v === "number" ? String(v) : fallback);

/** A cast sublessor's **Fill demo values** (`DEMO_VALUES.listing`, its landlord, the sample lease). */
export function demoListing(base: ListingDraft, persona: string, demo: DemoValues, landlords: LandlordOption[]): ListingDraft {
  const d = demo.listing[persona];
  if (!d) return base;
  const household = (d.household ?? {}) as Record<string, unknown>;
  const landlordKey = demo.listing_landlord[persona];
  const landlord = landlords.find((l) => l.persona_key === landlordKey);
  const facts = { ...base.facts };
  for (const [f] of FACTS) facts[f] = d[f] === true;
  return {
    ...base,
    neighborhood: str(d.neighborhood, base.neighborhood),
    zip_code: str(d.zip_code, base.zip_code),
    room_type: str(d.room_type, base.room_type),
    beds: str(d.beds, base.beds),
    rent: str(d.rent, base.rent),
    start_date: str(d.start_date, base.start_date),
    end_date: str(d.end_date, base.end_date),
    lease_end: str(d.lease_end, base.lease_end),
    lease_file_name: str(d.lease_file_name, demo.lease_file_name),
    listing_text: str(d.listing_text, ""),
    roommates: Array.isArray(d.roommate_names) ? (d.roommate_names as unknown[]).map(String).join(", ") : base.roommates,
    landlord_id: landlord ? String(landlord.landlord_id) : base.landlord_id,
    facts,
    household: Object.fromEntries(Object.entries(base.household).map(([q, a]) => [q, q in household ? String(household[q]) : a])),
  };
}

export function listingBody(d: ListingDraft): ListingBody {
  const beds = Number.parseInt(d.beds, 10);
  return {
    landlord_id: d.landlord_id ? Number(d.landlord_id) : null,
    neighborhood: d.neighborhood.trim(),
    rent: Math.round(Number(d.rent) || 0),
    start_date: d.start_date,
    end_date: d.end_date,
    household: {
      bedtime: d.household.bedtime ?? null,
      cleanliness: d.household.cleanliness ?? null,
      guests: d.household.guests ?? null,
      noise: d.household.noise ?? null,
      smoking_ok: d.household.smoking_ok === "true",
      pets_ok: d.household.pets_ok === "true",
    },
    roommate_names: d.roommates
      .split(",")
      .map((n) => n.trim())
      .filter(Boolean),
    room_type: d.room_type,
    zip_code: d.zip_code.trim() || null,
    beds: Number.isFinite(beds) && beds > 0 ? beds : null,
    ...d.facts,
    listing_text: d.listing_text.trim() || null,
    lease_end: d.lease_end || null,
    lease_file_name: d.lease_file_name.trim() || null,
  };
}

interface Props {
  userId: number;
  personaKey: string | null;
  /** The listing exists now (live, pending, blocked or under review): the window shows its card. */
  onCreated: (listingId: number) => void;
  onCancel?: () => void;
}

/**
 * Create a listing (web/CLAUDE.md 6.3, root 14.2): the room's facts, dates, the rent with the
 * suggested price from comparable rooms (R-PRICE-01: advice only, the sublessor sets the rent), the
 * lease on file and the lease end (R-TRUST-05: the sublet can't run past the lease), the household's
 * answers and roommates' first names, and the landlord. **Submit listing** runs the red-flag check
 * and then the landlord check (R-FLAG-01, R-TRUST-01) in one service call; a refusal says what to fix.
 */
export function ListingForm({ userId, personaKey, onCreated, onCancel }: Props) {
  const queryClient = useQueryClient();
  const { push } = useToast();
  const options = useQuery({ queryKey: keys.formOptions, queryFn: api.formOptions });
  const demo = useQuery({ queryKey: keys.demoValues, queryFn: api.demoValues });
  const landlords = useQuery({ queryKey: keys.landlords, queryFn: api.landlords });
  const [draft, setDraft] = useState<ListingDraft | null>(null);
  const [busy, setBusy] = useState(false);
  const [refusal, setRefusal] = useState<ApiResult | null>(null);
  const o = options.data;
  const lords = landlords.data;
  if (o && lords && draft === null) setDraft(listingDefaults(o, lords));
  const hood = draft?.neighborhood.trim() ?? "";
  const zip = draft?.zip_code.trim() ?? "";
  const roomType = draft?.room_type ?? "private_room";
  const price = useQuery({
    queryKey: keys.priceSuggestion(roomType, hood, zip),
    queryFn: () => api.priceSuggestion(roomType, hood, zip),
    enabled: hood.length > 0 || zip.length === 5,
    placeholderData: keepPreviousData,
  });
  if (options.isError || landlords.isError) return <Refusal message="Couldn't load the listing form's choices." nextStep="Reload the window." />;
  if (!o || !lords || !draft) return <Card aria-busy="true">Loading…</Card>;
  if (lords.length === 0) {
    return <Refusal message="No landlord accounts exist yet." nextStep="Load a scenario in the Demo Control window." />;
  }

  const set = (patch: Partial<ListingDraft>) => setDraft({ ...draft, ...patch });
  const canFill = Boolean(personaKey && demo.data?.listing[personaKey]);
  const fill = () => {
    if (personaKey && demo.data) setDraft(demoListing(draft, personaKey, demo.data, lords));
  };
  const suggestion = hood.length > 0 || zip.length === 5 ? price.data?.text : null;

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    setBusy(true);
    setRefusal(null);
    try {
      const result = await api.createListing(userId, listingBody(draft));
      const listingId = result.data?.listing_id;
      void queryClient.invalidateQueries({ queryKey: keys.listingsOf(userId) });
      void queryClient.invalidateQueries({ queryKey: keys.personas("sublessor") }); // "Acting as" names the room
      if (typeof listingId === "number") {
        // The listing exists, whatever its status (a flagged one waits for staff, a blocked one for
        // its landlord's verification): its status card says what happens next. Submit stays busy
        // until the window swaps the form for that card, so a second click can't list it twice.
        push({ title: result.message, body: result.next_step || undefined, tone: result.ok ? "sage" : "amber", kind: "result" });
        onCreated(listingId);
        return;
      }
      setRefusal(result);
      setBusy(false);
    } catch (error) {
      setRefusal({
        ok: false,
        message: error instanceof ApiError ? error.message : "Something went wrong on our side.",
        next_step: error instanceof ApiError && error.nextStep ? error.nextStep : "Try again, or reload the window.",
      });
      setBusy(false);
    }
  };

  const id = (name: string) => `ls-${userId}-${name}`;
  return (
    <Card className="form">
      <form onSubmit={(event) => void submit(event)} aria-labelledby={id("title")}>
        <div className="form__head">
          <h2 id={id("title")} className="form__title">
            List your room
          </h2>
          <Button type="button" variant="secondary" size="sm" icon={<Sparkles />} onClick={fill} disabled={!canFill}>
            Fill demo values
          </Button>
        </div>
        <p className="form__lead">Subletters see your room once your landlord approves it. Every listing is synthetic.</p>

        <h3 className="form__section">Your room</h3>
        <div className="form__grid">
          <Field label="Neighborhood">
            <input type="text" value={draft.neighborhood} required maxLength={60} onChange={(e) => set({ neighborhood: e.target.value })} />
          </Field>
          <Field label="ZIP code">
            <input type="text" inputMode="numeric" value={draft.zip_code} maxLength={5} onChange={(e) => set({ zip_code: e.target.value })} />
          </Field>
          <Field label="Room type">
            <select value={draft.room_type} onChange={(e) => set({ room_type: e.target.value })}>
              {o.room_types.map((r) => (
                <option key={r} value={r}>
                  {ROOM_TYPES[r] ?? r}
                </option>
              ))}
            </select>
          </Field>
          <Field label="Bedrooms in the apartment">
            <input type="number" min={1} max={10} step={1} value={draft.beds} onChange={(e) => set({ beds: e.target.value })} />
          </Field>
          <Field label="Monthly rent ($)">
            <input type="number" min={0} max={10000} step={25} value={draft.rent} required onChange={(e) => set({ rent: e.target.value })} />
          </Field>
          <Field label="Available from">
            <input type="date" value={draft.start_date} required onChange={(e) => set({ start_date: e.target.value })} />
          </Field>
          <Field label="Available until">
            <input type="date" value={draft.end_date} required onChange={(e) => set({ end_date: e.target.value })} />
          </Field>
        </div>
        {suggestion && (
          <p className="form__suggest" role="status">
            <Lightbulb aria-hidden="true" />
            <span>
              <strong>Suggested price (advice only, you set the rent):</strong> {suggestion}
            </span>
          </p>
        )}
        <fieldset className="form__checks">
          <legend className="seg__legend">Room facts (leave a box empty if you&apos;re not sure)</legend>
          {FACTS.map(([f, label]) => (
            <label key={f} className="check">
              <input type="checkbox" checked={draft.facts[f]} onChange={(e) => set({ facts: { ...draft.facts, [f]: e.target.checked } })} />
              {label}
            </label>
          ))}
        </fieldset>
        <Field label="Anything else? (optional, shown to subletters)">
          <textarea
            value={draft.listing_text}
            maxLength={o.listing_text_max_chars}
            rows={2}
            onChange={(e) => set({ listing_text: e.target.value })}
          />
        </Field>

        <h3 className="form__section">Your lease</h3>
        <p className="form__note">Your landlord confirms you&apos;re the current tenant when they approve the listing (simulated).</p>
        <div className="form__grid">
          <Field label="Your lease ends" hint="Your sublet must end by then.">
            <input type="date" value={draft.lease_end} required onChange={(e) => set({ lease_end: e.target.value })} />
          </Field>
          <Field label="Lease on file" hint="PDF or image. Simulated: only the file's name is kept.">
            <input
              className="form__upload"
              type="file"
              accept={LEASE_TYPES}
              onChange={(e) => {
                const file = e.target.files?.[0];
                if (file) set({ lease_file_name: file.name });
              }}
            />
          </Field>
        </div>
        {draft.lease_file_name && (
          <p className="form__file">
            <FileText aria-hidden="true" /> Lease on file: <strong>{draft.lease_file_name}</strong>{" "}
            {draft.lease_file_name === demo.data?.lease_file_name && <Badge tone="neutral">Synthetic sample</Badge>}
          </p>
        )}

        <h3 className="form__section">Your household (the roommates who stay)</h3>
        <div className="form__habits">
          {Object.entries(o.household_questions).map(([q, choices]) => (
            <Segmented
              key={q}
              label={HOUSEHOLD_TITLES[q] ?? q}
              name={id(`hh-${q}`)}
              choices={choices}
              value={draft.household[q] ?? ""}
              onChange={(a) => set({ household: { ...draft.household, [q]: a } })}
            />
          ))}
        </div>
        <div className="form__grid">
          <Field label="Roommates' first names (comma-separated)">
            <input type="text" value={draft.roommates} maxLength={200} onChange={(e) => set({ roommates: e.target.value })} />
          </Field>
          <Field label="Landlord">
            <select value={draft.landlord_id} onChange={(e) => set({ landlord_id: e.target.value })}>
              {lords.map((l) => (
                <option key={l.landlord_id} value={l.landlord_id}>
                  {l.company} ({l.verified ? "verified" : "not verified"})
                </option>
              ))}
            </select>
          </Field>
        </div>
        <div className="form__actions">
          <Button type="submit" size="lg" busy={busy}>
            Submit listing
          </Button>
          {onCancel && (
            <Button type="button" variant="ghost" onClick={onCancel}>
              Cancel
            </Button>
          )}
        </div>
        {refusal && !refusal.ok && <Refusal message={refusal.message} nextStep={refusal.next_step} onDismiss={() => setRefusal(null)} />}
      </form>
    </Card>
  );
}
