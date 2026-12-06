import { useQuery } from "@tanstack/react-query";
import { useId, useState } from "react";
import { api, keys, type DealOption } from "../../api/client";
import { Button } from "../../design/Button";
import { Card } from "../../design/Card";
import { Refusal } from "../../design/Refusal";
import { formatDemoClock } from "../../format";
import { useAction } from "./useAction";

type Jump = "move_in" | "move_out";

/** Why a jump button is off, or null when it can be pressed (root 14.5; step 8 follow-up C: move-out
 * waits until move-in is confirmed). `wait` is the server's own (message, next step). */
export function jumpBlock(deal: DealOption | null, to: Jump, now: string, wait: readonly string[]): string | null {
  if (!deal) return null;
  const at = to === "move_in" ? deal.move_in : deal.move_out;
  if (at === now) return "The clock is at this time now.";
  if (at < now) return `Already past (${formatDemoClock(at)}).`;
  if (to === "move_out" && !deal.moved_in) return wait.filter(Boolean).join(" ");
  return null;
}

/**
 * The demo clock (root 14.5): the current time, **+1 day**, **+72 hours**, and **Jump to move-in** /
 * **Jump to move-out** for the deal picked in the Deal select (deals with an agreement that aren't
 * finished, most recently updated first; the first is the default). Every move runs the reminders and
 * expiries that fell due (R-TRUST-03), other deals' included.
 */
export function DemoClock({ actor, now }: { actor: number | null; now: string }) {
  const options = useQuery({ queryKey: keys.formOptions, queryFn: api.formOptions });
  const deals = useQuery({ queryKey: keys.clockDeals, queryFn: api.clockDeals });
  const [picked, setPicked] = useState<number | null>(null);
  const list = deals.data ?? [];
  const deal = list.find((d) => d.match_id === picked) ?? list[0] ?? null;
  const timeout = options.data?.landlord_timeout_hours ?? 72;
  const reminder = options.data?.landlord_reminder_hours ?? 48;
  const wait = options.data?.move_out_before_move_in ?? [];
  const advance = useAction((v: { days: number; hours: number }) => api.advanceClock(v.days, v.hours, actor));
  const jump = useAction((v: { matchId: number; to: Jump }) => api.jumpClock(v.matchId, v.to, actor));
  const selectId = useId();
  const busy = advance.busy || jump.busy;
  const refusal = advance.refusal ?? jump.refusal;

  const jumpButton = (to: Jump, label: string) => {
    const block = jumpBlock(deal, to, now, wait);
    const at = deal ? (to === "move_in" ? deal.move_in : deal.move_out) : null;
    const reasonId = `${selectId}-${to}`;
    return (
      <div className="clock__jump">
        <Button
          variant="secondary"
          disabled={!deal || block !== null || busy}
          busy={jump.busy && jump.vars?.to === to}
          aria-describedby={reasonId}
          onClick={() => deal && jump.run({ matchId: deal.match_id, to })}
        >
          {label}
        </Button>
        <span id={reasonId} className={block ? "clock__why" : "admin__caption"}>
          {block ?? (at ? formatDemoClock(at) : "")}
        </span>
      </div>
    );
  };

  return (
    <Card className="admin__card" aria-labelledby="clock-title">
      <h2 id="clock-title" className="admin__heading">
        Demo clock
      </h2>
      <p className="clock__now">
        Now: <strong>{formatDemoClock(now)}</strong>
      </p>
      <div className="admin__actions">
        <Button variant="secondary" disabled={busy} onClick={() => advance.run({ days: 1, hours: 0 })}>
          +1 day
        </Button>
        <Button variant="secondary" disabled={busy} onClick={() => advance.run({ days: 0, hours: timeout })}>
          +{timeout} hours
        </Button>
      </div>
      {list.length > 0 && deal ? (
        <label className="admin__field" htmlFor={selectId}>
          <span>Deal</span>
          <select id={selectId} value={deal.match_id} onChange={(e) => setPicked(Number(e.target.value))}>
            {list.map((d) => (
              <option key={d.match_id} value={d.match_id}>
                {d.label}
              </option>
            ))}
          </select>
        </label>
      ) : null}
      <div className="clock__jumps">
        {jumpButton("move_in", "Jump to move-in")}
        {jumpButton("move_out", "Jump to move-out")}
      </div>
      {refusal && <Refusal message={refusal.message} nextStep={refusal.next_step} onDismiss={() => (advance.refusal ? advance.dismiss() : jump.dismiss())} />}
      <p className="admin__caption">
        {deal
          ? `Move-in is the agreement's start date and move-out its end date, at ${deal.move_in.slice(11, 16)}. With several deals, the most recently updated one is picked first.`
          : "Jump to move-in and move-out need a deal with an agreement: one appears once a landlord approves a subletter."}{" "}
        Each move sends the reminders ({reminder} h) and expires the requests ({timeout} h) that fell due.
      </p>
    </Card>
  );
}
