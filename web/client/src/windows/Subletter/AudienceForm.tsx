import { useQuery } from "@tanstack/react-query";
import { Sparkles } from "lucide-react";
import { useState, type FormEvent } from "react";
import { api, ApiError, keys, type ApiResult, type FormOptions } from "../../api/client";
import { Button } from "../../design/Button";
import { Card } from "../../design/Card";
import { Refusal } from "../../design/Refusal";
import { formatMoney } from "../../format";
import { Field, FURNISHED_LABELS, HabitFields, Segmented } from "../fields";

interface Draft {
  name: string;
  email: string;
  period: string;
  budget: number;
  workArea: string;
  answers: Record<string, string>;
  furnished: string;
  bath: boolean;
}

const START_BUDGET = 1300; // the Streamlit form's default, the middle of the default-answer grid (root 16.3)

function defaults(o: FormOptions): Draft {
  const budget = Math.min(o.budget.max, Math.max(o.budget.min, START_BUDGET));
  return {
    name: o.audience_names[0] ?? "",
    email: o.audience_default_email,
    period: o.periods[0]?.key ?? "",
    budget,
    workArea: o.work_areas[0]?.value ?? "",
    answers: { ...o.default_answers },
    furnished: "any",
    bath: false,
  };
}

interface Props {
  /** The profile was created (its school check may have failed: the window then shows the retry). */
  onCreated: (userId: number, check: ApiResult) => void;
}

/**
 * **New audience profile** (web/CLAUDE.md 6.2, root section 7, L2–L3): every answer comes from a
 * fixed list, so the form works for anything the audience calls out. A name picked from the list
 * (never typed), the school email (prefilled, with **Use a non-school email (shows the failed
 * check)**), the period as three large options, the budget slider with a big live number, the work
 * area, the six habits, furnished and private bath. No step-free need on the live form (decision B).
 * **Create profile** runs the simulated school-email check.
 */
export function AudienceForm({ onCreated }: Props) {
  const options = useQuery({ queryKey: keys.formOptions, queryFn: api.formOptions });
  const demo = useQuery({ queryKey: keys.demoValues, queryFn: api.demoValues });
  const [draft, setDraft] = useState<Draft | null>(null);
  const [busy, setBusy] = useState(false);
  const [refusal, setRefusal] = useState<ApiResult | null>(null);
  const o = options.data;
  if (o && draft === null) setDraft(defaults(o)); // the first draft, once the choices are known

  if (options.isError) return <Refusal message="Couldn't load the form's choices." nextStep="Reload the window." />;
  if (!o || !draft) return <Card aria-busy="true">Loading…</Card>;

  const set = (patch: Partial<Draft>) => setDraft((d) => (d ? { ...d, ...patch } : d));
  const fill = () => {
    const a = demo.data?.audience as
      | {
          display_name: string;
          email: string;
          period_key: string;
          budget: number;
          work_area: string;
          answers: Record<string, string>;
          needs_furnished: string;
          wants_private_bath: boolean;
        }
      | undefined;
    if (!a) return;
    setDraft({
      name: a.display_name,
      email: a.email,
      period: a.period_key,
      budget: a.budget,
      workArea: a.work_area,
      answers: { ...a.answers },
      furnished: a.needs_furnished,
      bath: a.wants_private_bath,
    });
  };

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    setBusy(true);
    setRefusal(null);
    try {
      const result = await api.createAudience({
        display_name: draft.name,
        email: draft.email,
        period_key: draft.period,
        budget: draft.budget,
        work_area: draft.workArea,
        answers: draft.answers,
        needs_furnished: draft.furnished,
        wants_private_bath: draft.bath,
      });
      const userId = result.data?.user_id;
      if (typeof userId === "number") onCreated(userId, result);
      else setRefusal(result);
    } catch (error) {
      setRefusal({
        ok: false,
        message: error instanceof ApiError ? error.message : "Something went wrong on our side.",
        next_step: error instanceof ApiError && error.nextStep ? error.nextStep : "Try again, or reload the window.",
      });
    } finally {
      setBusy(false);
    }
  };

  const nameChoices = o.audience_names.map((n) => ({ value: n, label: n }));
  const periodChoices = o.periods.map((p) => ({ value: p.key, label: p.label }));
  const furnishedChoices = o.needs_furnished.map((f) => ({ value: f, label: FURNISHED_LABELS[f] ?? f }));
  return (
    <Card className="form">
      <form onSubmit={(event) => void submit(event)} aria-labelledby="audience-title">
        <div className="form__head">
          <h1 id="audience-title" className="form__title">
            New audience profile
          </h1>
          <Button type="button" variant="secondary" size="sm" icon={<Sparkles />} onClick={fill} disabled={!demo.data}>
            Fill demo values
          </Button>
        </div>
        <p className="form__lead">Everything here is synthetic. Your answers build a new subletter profile on the spot.</p>

        <Segmented label="First name" name="aud-name" choices={nameChoices} value={draft.name} onChange={(name) => set({ name })} />

        <div className="form__row">
          <Field label="School email">
            <input type="text" inputMode="email" autoComplete="off" value={draft.email} onChange={(event) => set({ email: event.target.value })} />
          </Field>
          <Button type="button" variant="secondary" size="sm" onClick={() => set({ email: demo.data?.audience_bad_email ?? "" })} disabled={!demo.data}>
            Use a non-school email (shows the failed check)
          </Button>
        </div>

        <Segmented label="Co-op period" name="aud-period" size="lg" choices={periodChoices} value={draft.period} onChange={(period) => set({ period })} />

        <label className="budget">
          <span className="field__label">Max monthly budget</span>
          <span className="budget__value" aria-hidden="true">
            {formatMoney(draft.budget)}
          </span>
          <input
            type="range"
            min={o.budget.min}
            max={o.budget.max}
            step={o.budget.step}
            value={draft.budget}
            aria-valuetext={`${formatMoney(draft.budget)} a month`}
            onChange={(event) => set({ budget: Number(event.target.value) })}
          />
          <span className="budget__ends" aria-hidden="true">
            <span>{formatMoney(o.budget.min)}</span>
            <span>{formatMoney(o.budget.max)}</span>
          </span>
        </label>

        <Field label="Work area">
          <select value={draft.workArea} onChange={(event) => set({ workArea: event.target.value })}>
            {o.work_areas.map((w) => (
              <option key={w.value} value={w.value}>
                {w.label}
              </option>
            ))}
          </select>
        </Field>

        <HabitFields
          prefix="aud"
          questions={o.subletter_questions}
          answers={draft.answers}
          onChange={(q, a) => set({ answers: { ...draft.answers, [q]: a } })}
        />

        <Segmented label="Furnished" name="aud-furnished" choices={furnishedChoices} value={draft.furnished} onChange={(furnished) => set({ furnished })} />
        <label className="check">
          <input type="checkbox" checked={draft.bath} onChange={(event) => set({ bath: event.target.checked })} />
          <span>Private bathroom preferred</span>
        </label>

        <div className="form__actions">
          <Button type="submit" size="lg" busy={busy}>
            Create profile
          </Button>
        </div>
        {refusal && !refusal.ok && <Refusal message={refusal.message} nextStep={refusal.next_step} onDismiss={() => setRefusal(null)} />}
      </form>
    </Card>
  );
}
