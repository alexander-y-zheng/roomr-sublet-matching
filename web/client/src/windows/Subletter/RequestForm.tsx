import { useQuery } from "@tanstack/react-query";
import { Sparkles } from "lucide-react";
import { useState, type FormEvent } from "react";
import { api, ApiError, keys, type ApiResult, type FormOptions, type RequestBody, type SubletterRequest } from "../../api/client";
import { Button } from "../../design/Button";
import { Card } from "../../design/Card";
import { Refusal } from "../../design/Refusal";
import { Field, FURNISHED_LABELS, HabitFields, Segmented } from "../fields";

export interface RequestDraft {
  start_date: string;
  end_date: string;
  budget: number;
  work_area: string;
  needs_furnished: string;
  wants_private_bath: boolean;
  needs_step_free: boolean;
  answers: Record<string, string>;
}

export function requestDefaults(o: FormOptions, request?: SubletterRequest | null, answers?: Record<string, string>): RequestDraft {
  const period = o.periods[0];
  return {
    start_date: request?.start_date ?? period?.start ?? "",
    end_date: request?.end_date ?? period?.end ?? "",
    budget: request?.budget ?? 1300,
    work_area: request?.work_area ?? o.work_areas[0]?.value ?? "",
    needs_furnished: request?.needs_furnished ?? "any",
    wants_private_bath: request?.wants_private_bath ?? false,
    needs_step_free: request?.needs_step_free ?? false,
    answers: { ...o.default_answers, ...(request?.answers ?? {}), ...(answers ?? {}) },
  };
}

export function requestBody(d: RequestDraft): RequestBody {
  return {
    start_date: d.start_date,
    end_date: d.end_date,
    budget: Math.round(d.budget),
    work_area: d.work_area,
    needs_furnished: d.needs_furnished,
    wants_private_bath: d.wants_private_bath,
    needs_step_free: d.needs_step_free,
  };
}

/** The demo request of a cast persona (`DEMO_VALUES.request` and `.answers`), as a draft. */
export function demoRequest(base: RequestDraft, request: Record<string, unknown> | undefined, answers: Record<string, string> | undefined): RequestDraft {
  const r = request ?? {};
  return {
    ...base,
    ...(typeof r.start_date === "string" ? { start_date: r.start_date } : {}),
    ...(typeof r.end_date === "string" ? { end_date: r.end_date } : {}),
    ...(typeof r.budget === "number" ? { budget: r.budget } : {}),
    ...(typeof r.work_area === "string" ? { work_area: r.work_area } : {}),
    ...(typeof r.needs_furnished === "string" ? { needs_furnished: r.needs_furnished } : {}),
    ...(typeof r.wants_private_bath === "boolean" ? { wants_private_bath: r.wants_private_bath } : {}),
    ...(typeof r.needs_step_free === "boolean" ? { needs_step_free: r.needs_step_free } : {}),
    answers: { ...base.answers, ...(answers ?? {}) },
  };
}

/** The regular request form's fields (dates, budget, work area, needs, the six habits). Unlike the
 * live audience form, it keeps the step-free need (decision B). */
export function RequestFields({ o, draft, onChange, prefix }: { o: FormOptions; draft: RequestDraft; onChange: (d: RequestDraft) => void; prefix: string }) {
  const set = (patch: Partial<RequestDraft>) => onChange({ ...draft, ...patch });
  return (
    <>
      <div className="form__grid">
        <Field label="Start date">
          <input type="date" value={draft.start_date} required onChange={(event) => set({ start_date: event.target.value })} />
        </Field>
        <Field label="End date">
          <input type="date" value={draft.end_date} required onChange={(event) => set({ end_date: event.target.value })} />
        </Field>
        <Field label="Max monthly budget ($)">
          <input
            type="number"
            min={100}
            max={10000}
            step={o.budget.step}
            value={draft.budget}
            required
            onChange={(event) => set({ budget: Number(event.target.value) })}
          />
        </Field>
        <Field label="Work area">
          <select value={draft.work_area} onChange={(event) => set({ work_area: event.target.value })}>
            {o.work_areas.map((w) => (
              <option key={w.value} value={w.value}>
                {w.label}
              </option>
            ))}
          </select>
        </Field>
      </div>
      <Segmented
        label="Furnished"
        name={`${prefix}-furnished`}
        choices={o.needs_furnished.map((f) => ({ value: f, label: FURNISHED_LABELS[f] ?? f }))}
        value={draft.needs_furnished}
        onChange={(needs_furnished) => set({ needs_furnished })}
      />
      <label className="check">
        <input type="checkbox" checked={draft.wants_private_bath} onChange={(event) => set({ wants_private_bath: event.target.checked })} />
        <span>Private bathroom preferred</span>
      </label>
      <label className="check">
        <input type="checkbox" checked={draft.needs_step_free} onChange={(event) => set({ needs_step_free: event.target.checked })} />
        <span>Step-free entry or elevator needed</span>
      </label>
      <HabitFields prefix={prefix} questions={o.subletter_questions} answers={draft.answers} onChange={(q, a) => set({ answers: { ...draft.answers, [q]: a } })} />
    </>
  );
}

function failure(error: unknown): ApiResult {
  return {
    ok: false,
    message: error instanceof ApiError ? error.message : "Something went wrong on our side.",
    next_step: error instanceof ApiError && error.nextStep ? error.nextStep : "Try again, or reload the window.",
  };
}

/** Save the six answers, then the request (two services, one each). Resolves with the first
 * refusal, or the request's result. */
export async function saveRequest(userId: number, draft: RequestDraft): Promise<ApiResult> {
  try {
    const saved = await api.saveAnswers(userId, draft.answers);
    if (!saved.ok) return saved;
    return await api.createRequest(userId, requestBody(draft));
  } catch (error) {
    return failure(error);
  }
}

/**
 * A subletter with no request yet tells us their dates, budget, work area and habits (root 14.3;
 * the Streamlit "Tell us your dates, budget, work area and habits to see rooms."). **Save my
 * request**; a cast persona's **Fill demo values** fills it.
 */
export function RequestForm({ userId, personaKey, onSaved }: { userId: number; personaKey: string | null; onSaved: () => void }) {
  const options = useQuery({ queryKey: keys.formOptions, queryFn: api.formOptions });
  const demo = useQuery({ queryKey: keys.demoValues, queryFn: api.demoValues });
  const answers = useQuery({ queryKey: ["answers", userId], queryFn: () => api.answers(userId) });
  const [draft, setDraft] = useState<RequestDraft | null>(null);
  const [busy, setBusy] = useState(false);
  const [refusal, setRefusal] = useState<ApiResult | null>(null);
  const o = options.data;
  if (o && answers.isFetched && draft === null) setDraft(requestDefaults(o, null, answers.data));
  if (!o || !draft) return <Card aria-busy="true">Loading…</Card>;
  const demoReq = personaKey ? demo.data?.request[personaKey] : undefined;
  const submit = async (event: FormEvent) => {
    event.preventDefault();
    setBusy(true);
    setRefusal(null);
    const result = await saveRequest(userId, draft);
    setBusy(false);
    if (result.ok) onSaved();
    else setRefusal(result);
  };
  return (
    <Card className="form">
      <form onSubmit={(event) => void submit(event)} aria-labelledby="request-title">
        <div className="form__head">
          <h2 id="request-title" className="form__title">
            Your request
          </h2>
          {demoReq && personaKey && (
            <Button type="button" variant="secondary" size="sm" icon={<Sparkles />} onClick={() => setDraft(demoRequest(draft, demoReq, demo.data?.answers[personaKey]))}>
              Fill demo values
            </Button>
          )}
        </div>
        <p className="form__lead">Tell us your dates, budget, work area and habits to see rooms.</p>
        <RequestFields o={o} draft={draft} onChange={setDraft} prefix={`rq-${userId}`} />
        <div className="form__actions">
          <Button type="submit" size="lg" busy={busy}>
            Save my request
          </Button>
        </div>
        {refusal && !refusal.ok && <Refusal message={refusal.message} nextStep={refusal.next_step} onDismiss={() => setRefusal(null)} />}
      </form>
    </Card>
  );
}
