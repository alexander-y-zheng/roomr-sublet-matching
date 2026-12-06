import { useQuery, useQueryClient } from "@tanstack/react-query";
import { BellRing, Globe, SearchX } from "lucide-react";
import { useState, type FormEvent } from "react";
import { api, ApiError, keys, type ApiResult, type ListingDeck, type SubletterRequest } from "../../api/client";
import { Button } from "../../design/Button";
import { EmptyState } from "../../design/EmptyState";
import { Refusal } from "../../design/Refusal";
import { useToast } from "../../design/Toast";
import { formatMoney } from "../../format";
import { Field } from "../fields";

export const WAITLISTED = "You're on the waitlist: we'll alert you here when a new room fits.";

interface Props {
  userId: number;
  deck: ListingDeck;
  request: SubletterRequest | null;
  onAroundBoston: () => void;
}

function failure(error: unknown): ApiResult {
  return {
    ok: false,
    message: error instanceof ApiError ? error.message : "Something went wrong on our side.",
    next_step: error instanceof ApiError && error.nextStep ? error.nextStep : "Try again, or reload the window.",
  };
}

/**
 * No card to show (web/CLAUDE.md 6.2 and 3.3; F10, R-UX-01): what happened ("No rooms match yet."),
 * what the subletter can do (widen the budget or pick another work area, **Join waitlist**), and how
 * many rooms elsewhere fit (Around Boston). The same panel ends a deck that has been swiped through.
 * A waitlist alert arrives as a toast and in the bell when a room that fits goes live.
 */
export function NoMatch({ userId, deck, request, onAroundBoston }: Props) {
  const queryClient = useQueryClient();
  const { push } = useToast();
  const options = useQuery({ queryKey: keys.formOptions, queryFn: api.formOptions });
  const around = useQuery({ queryKey: keys.aroundBoston(userId), queryFn: () => api.aroundBoston(userId) });
  const [budget, setBudget] = useState<number | null>(null);
  const [area, setArea] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [refusal, setRefusal] = useState<ApiResult | null>(null);

  const refresh = () => {
    for (const key of [keys.deck(userId), keys.request(userId), keys.aroundBoston(userId)]) void queryClient.invalidateQueries({ queryKey: key });
  };
  const run = async (name: string, call: () => Promise<ApiResult>) => {
    setBusy(name);
    setRefusal(null);
    try {
      const result = await call();
      if (result.ok) push({ title: result.message, body: result.next_step || undefined, tone: "sage", kind: "result" });
      else setRefusal(result);
    } catch (error) {
      setRefusal(failure(error));
    } finally {
      setBusy(null);
      refresh();
    }
  };

  const widen = (event: FormEvent) => {
    event.preventDefault();
    if (!request) return;
    void run("widen", () =>
      api.createRequest(userId, {
        start_date: request.start_date,
        end_date: request.end_date,
        budget: Math.round(budget ?? request.budget),
        work_area: area ?? request.work_area,
        needs_furnished: request.needs_furnished,
        wants_private_bath: request.wants_private_bath,
        needs_step_free: request.needs_step_free,
      }),
    );
  };

  const steps = deck.next_steps;
  // Rooms elsewhere help when nothing fits, not when the deck is paused for an active sublet.
  const elsewhere = steps.length > 0 && around.data && around.data.has_request ? around.data.deck_end_text : null;
  return (
    <div className="nomatch">
      <EmptyState
        title={deck.empty_message ?? "No rooms match yet."}
        icon={<SearchX />}
        actions={
          elsewhere ? (
            <Button variant="secondary" icon={<Globe />} onClick={onAroundBoston}>
              See Around Boston
            </Button>
          ) : undefined
        }
      >
        {steps.length > 0 && <p>You can: {steps.join(" · ")}</p>}
        {elsewhere && <p className="nomatch__elsewhere">{elsewhere}</p>}
      </EmptyState>
      {steps.length > 0 && request && options.data && (
        <form className="nomatch__widen" onSubmit={widen} aria-labelledby="widen-title">
          <h3 id="widen-title" className="nomatch__title">
            Widen your search
          </h3>
          <p className="nomatch__now">
            Now: up to {formatMoney(request.budget)}/month, working at {request.work_area_name}.
          </p>
          <div className="form__grid">
            <Field label="Max monthly budget ($)">
              <input
                type="number"
                min={100}
                max={10000}
                step={options.data.budget.step}
                value={budget ?? request.budget}
                onChange={(event) => setBudget(Number(event.target.value))}
              />
            </Field>
            <Field label="Work area">
              <select value={area ?? request.work_area} onChange={(event) => setArea(event.target.value)}>
                {options.data.work_areas.map((w) => (
                  <option key={w.value} value={w.value}>
                    {w.label}
                  </option>
                ))}
              </select>
            </Field>
          </div>
          <Button type="submit" variant="secondary" busy={busy === "widen"}>
            Update my search
          </Button>
        </form>
      )}
      {steps.length > 0 &&
        request &&
        (request.waitlisted ? (
          <p className="nomatch__waitlisted" role="status">
            <BellRing aria-hidden="true" /> {WAITLISTED}
          </p>
        ) : (
          <Button size="lg" icon={<BellRing />} busy={busy === "waitlist"} onClick={() => void run("waitlist", () => api.joinWaitlist(userId))}>
            Join waitlist
          </Button>
        ))}
      {refusal && !refusal.ok && <Refusal message={refusal.message} nextStep={refusal.next_step} onDismiss={() => setRefusal(null)} />}
    </div>
  );
}
