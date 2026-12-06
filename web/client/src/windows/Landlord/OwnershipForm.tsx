import { useQuery, useQueryClient } from "@tanstack/react-query";
import { FileText, ShieldCheck, Sparkles } from "lucide-react";
import { useRef, useState, type FormEvent } from "react";
import { api, ApiError, keys, type ApiResult, type DemoValues, type OwnershipDocument } from "../../api/client";
import { Badge } from "../../design/Badge";
import { Button } from "../../design/Button";
import { Refusal } from "../../design/Refusal";
import { useToast } from "../../design/Toast";
import { plural } from "../../format";
import { Field, Segmented } from "../fields";

export interface OwnershipDraft {
  kind: string;
  owner_name: string;
  parcel_id: string;
  file: File | null;
  /** The attached file is the synthetic sample Fill demo values fetched. */
  sample: boolean;
}

export const EMPTY_DRAFT: OwnershipDraft = { kind: "deed", owner_name: "", parcel_id: "", file: null, sample: false };

type Attempt = Record<string, string>;

/**
 * Which of a landlord's demo attempts **Fill demo values** puts in next (F12: the deed that fails,
 * then the management agreement that passes, `seed.cast.DEMO_VALUES.ownership`): the one after the
 * attempt the latest document came from, else the first. It reads the account's own latest document,
 * so a reload keeps the order.
 */
export function nextAttempt(attempts: Attempt[], latest: OwnershipDocument | null): Attempt | null {
  if (attempts.length === 0) return null;
  const at = latest
    ? attempts.findIndex((a) => a.kind === latest.kind && a.owner_name === latest.owner_name && a.parcel_id === latest.parcel_id)
    : -1;
  return attempts[Math.min(at + 1, attempts.length - 1)] ?? null;
}

/** The sample document an attempt names, fetched from the built client (`/samples/...`) as a File,
 * so the upload is the same as a driver picking it by hand (web/CLAUDE.md 3.1). */
async function sampleFile(demo: DemoValues, fileName: string): Promise<File | null> {
  const src = demo.samples[fileName];
  if (!src) return null;
  const response = await fetch(src);
  if (!response.ok) return null;
  const blob = await response.blob();
  return new File([blob], fileName, { type: blob.type || "image/svg+xml" });
}

function sizeText(bytes: number): string {
  return bytes >= 1024 * 1024 ? `${(bytes / (1024 * 1024)).toFixed(1)} MB` : `${Math.max(1, Math.round(bytes / 1024))} KB`;
}

interface Props {
  userId: number;
  personaKey: string | null;
  latest: OwnershipDocument | null;
}

/**
 * **Verify ownership** (R-TRUST-04, web/CLAUDE.md 3.1 and 6.4): the document kind, the owner name and
 * parcel ID as they appear on the document, and the file (a PDF or image, at most 5 MB), sent as one
 * multipart POST. The server stores the file only to say "Document on file" and never serves it back;
 * the simulated check compares the typed fields with the fictional property records. **Fill demo
 * values** fills the next demo attempt and attaches its watermarked sample. A check's result shows on
 * the account panel (its latest document); a refusal that records nothing shows here.
 */
export function OwnershipForm({ userId, personaKey, latest }: Props) {
  const queryClient = useQueryClient();
  const { push } = useToast();
  const options = useQuery({ queryKey: keys.formOptions, queryFn: api.formOptions });
  const demo = useQuery({ queryKey: keys.demoValues, queryFn: api.demoValues });
  const [draft, setDraft] = useState<OwnershipDraft>(EMPTY_DRAFT);
  const [busy, setBusy] = useState(false);
  const [filling, setFilling] = useState(false);
  const [refusal, setRefusal] = useState<ApiResult | null>(null);
  const set = (patch: Partial<OwnershipDraft>) => setDraft((d) => ({ ...d, ...patch }));
  const input = useRef<HTMLInputElement>(null);

  /** Show the attached sample in the file input too, so it never says "No file chosen" beside it. */
  const showInInput = (file: File | null) => {
    if (!input.current) return;
    try {
      const transfer = new DataTransfer();
      if (file) transfer.items.add(file);
      input.current.files = transfer.files;
    } catch {
      // no DataTransfer (an old browser or a test DOM): the "Attached" line still names the file
    }
  };

  const attempts = (personaKey && demo.data?.ownership[personaKey]) || [];
  const attempt = nextAttempt(attempts, latest);
  const attemptNo = attempt ? attempts.indexOf(attempt) + 1 : 0;

  const fill = async () => {
    if (!attempt || !demo.data) return;
    setFilling(true);
    setRefusal(null);
    try {
      const file = await sampleFile(demo.data, attempt.file_name ?? "");
      setDraft({ kind: attempt.kind ?? "deed", owner_name: attempt.owner_name ?? "", parcel_id: attempt.parcel_id ?? "", file, sample: file !== null });
      showInInput(file);
      if (file === null) setRefusal({ ok: false, message: "Couldn't load the sample document.", next_step: "Attach a file by hand, or reload the window." });
    } catch {
      setRefusal({ ok: false, message: "Couldn't load the sample document.", next_step: "Attach a file by hand, or reload the window." });
    } finally {
      setFilling(false);
    }
  };

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    setBusy(true);
    setRefusal(null);
    const form = new FormData();
    form.set("kind", draft.kind);
    form.set("owner_name", draft.owner_name);
    form.set("parcel_id", draft.parcel_id);
    if (draft.file) form.set("file", draft.file, draft.file.name);
    try {
      const result = await api.submitOwnership(userId, form);
      if (result.ok) {
        // Short at 640 px: the account panel shows the full reason (S7 review round 1).
        const moved = typeof result.data?.moved_listings === "number" ? result.data.moved_listings : 0;
        push({ title: "Ownership verified.", body: moved > 0 ? `${plural(moved, "listing")} moved to your approval queue.` : undefined, tone: "sage", kind: "result" });
      }
      // A check's own failure or pending review is recorded: the account panel shows it, and the form
      // starts over for the next attempt. Anything else (a blank field, a bad file) recorded nothing,
      // so it shows here and the draft stays.
      else if (result.data && "check" in result.data) {
        setDraft(EMPTY_DRAFT);
        showInInput(null);
      } else setRefusal(result);
    } catch (error) {
      setRefusal({
        ok: false,
        message: error instanceof ApiError ? error.message : "Something went wrong on our side.",
        next_step: error instanceof ApiError && error.nextStep ? error.nextStep : "Try again, or reload the window.",
      });
    } finally {
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: keys.landlordAccount(userId) }),
        queryClient.invalidateQueries({ queryKey: keys.landlordQueue(userId) }),
        queryClient.invalidateQueries({ queryKey: keys.landlordUnits(userId) }),
      ]);
      setBusy(false);
    }
  };

  const kinds = options.data?.ownership_doc_kinds ?? [
    { value: "deed", label: "Deed" },
    { value: "management_agreement", label: "Management agreement" },
  ];
  const accept = (options.data?.ownership_upload_types ?? ["application/pdf", "image/png", "image/jpeg", "image/svg+xml"]).join(",");
  return (
    <form className="ownership-form" onSubmit={(event) => void submit(event)} aria-labelledby="own-title">
      <div className="form__head">
        <h3 id="own-title" className="landlord__subheading">
          <ShieldCheck aria-hidden="true" /> Verify ownership
        </h3>
        {attempt && (
          <Button variant="secondary" size="sm" icon={<Sparkles />} busy={filling} disabled={busy} onClick={() => void fill()}>
            Fill demo values
          </Button>
        )}
      </div>
      {attempt && attempts.length > 1 && (
        <p className="ownership-form__attempt">
          Demo attempt {attemptNo} of {attempts.length}: the {attempt.kind === "management_agreement" ? "management agreement" : "deed"}
        </p>
      )}
      <p className="landlord__muted">
        Upload your deed, or a management agreement signed by the record owner, and type the owner name and parcel ID exactly as
        they appear on it. We match them against city property records.
      </p>
      <Segmented label="Document" name={`own-kind-${userId}`} choices={kinds} value={draft.kind} onChange={(kind) => set({ kind })} />
      <div className="form__grid">
        <Field label="Owner name (as on the document)">
          <input type="text" autoComplete="off" maxLength={100} value={draft.owner_name} onChange={(event) => set({ owner_name: event.target.value })} />
        </Field>
        <Field label="Parcel ID" hint="For example RP-02130-031">
          <input type="text" autoComplete="off" maxLength={40} value={draft.parcel_id} onChange={(event) => set({ parcel_id: event.target.value })} />
        </Field>
      </div>
      <Field label="Document file" hint="A PDF or image, at most 5 MB. Only its name is shown; it's never shown to anyone else.">
        <input
          ref={input}
          type="file"
          accept={accept}
          onChange={(event) => {
            const file = event.target.files?.[0] ?? null;
            set({ file, sample: false });
          }}
        />
      </Field>
      {draft.file && (
        <p className="ownership-form__file">
          <FileText aria-hidden="true" /> Attached: <strong>{draft.file.name}</strong> ({sizeText(draft.file.size)}){" "}
          {draft.sample && <Badge tone="neutral">Synthetic sample</Badge>}
        </p>
      )}
      {refusal && !refusal.ok && <Refusal message={refusal.message} nextStep={refusal.next_step} onDismiss={() => setRefusal(null)} />}
      <div className="form__actions">
        <Button type="submit" busy={busy} disabled={filling} icon={<ShieldCheck />}>
          Submit for verification
        </Button>
      </div>
    </form>
  );
}
