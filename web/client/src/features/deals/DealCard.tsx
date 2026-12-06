import { useQuery, useQueryClient } from "@tanstack/react-query";
import { FileSignature, Home, Wallet } from "lucide-react";
import { useState } from "react";
import { api, ApiError, keys, type ApiResult, type Match } from "../../api/client";
import { Badge, StatusBadge, SyntheticBadge } from "../../design/Badge";
import { Button } from "../../design/Button";
import { PhotoGallery } from "../../design/PhotoGallery";
import { Refusal } from "../../design/Refusal";
import { Timeline } from "../../design/Timeline";
import { TrustChain } from "../../design/TrustChain";
import { useToast } from "../../design/Toast";
import { formatDateRange, formatMoney } from "../../format";
import "./DealCard.css";

export const PAYMENT_KINDS: Record<string, string> = { first_month: "First month", deposit: "Deposit", fee: "Platform fee" };
export const PAYMENT_STATUS: Record<string, string> = {
  held: "Held",
  released_to_sublessor: "Released to the sublessor",
  returned_to_subletter: "Returned to the subletter",
  charged: "Charged to the sublessor",
};
const DECISIONS: Record<string, string> = { pending: "waiting", approved: "approved", rejected: "said no", expired: "no answer" };

type Step = "sign" | "pay" | "move-in";

interface Props {
  match: Match;
  userId: number;
  reminderHours: number;
  timeoutHours: number;
}

/**
 * One match from the subletter's side (web/CLAUDE.md 6.2): the room's photos, the status and its
 * Timeline, the roommates' and landlord's answers, the agreement with **Sign**, **Pay first month +
 * deposit (simulated)** ("Held"), **Confirm move-in**, and the outcome question. The fictional
 * address shows only once both have signed (R-PRIV-01). A cancelled deal shows why, for example
 * "This room is available again" after a landlord timeout (F3).
 */
export function DealCard({ match: m, userId, reminderHours, timeoutHours }: Props) {
  const queryClient = useQueryClient();
  const { push } = useToast();
  const [busy, setBusy] = useState<string | null>(null);
  const [refusal, setRefusal] = useState<ApiResult | null>(null);
  // The room's chain of trust (web 3.2): the owner and tenant steps, as on the deck's room card.
  const room = useQuery({ queryKey: keys.listing(m.listing_id), queryFn: () => api.listing(m.listing_id) });
  const chain = room.data ? { ...room.data.trust, steps: room.data.trust.steps.filter((s) => s.key !== "student") } : null;

  const run = async (name: string, call: () => Promise<ApiResult>) => {
    setBusy(name);
    setRefusal(null);
    try {
      const result = await call();
      if (result.ok) push({ title: result.message, body: result.next_step || undefined, tone: "sage", kind: "result" });
      else setRefusal(result);
    } catch (error) {
      setRefusal({
        ok: false,
        message: error instanceof ApiError ? error.message : "Something went wrong on our side.",
        next_step: error instanceof ApiError && error.nextStep ? error.nextStep : "Try again, or reload the window.",
      });
    } finally {
      setBusy(null);
      void queryClient.invalidateQueries({ queryKey: keys.matches(userId) });
      void queryClient.invalidateQueries({ queryKey: keys.deck(userId) });
    }
  };
  const step = (name: Step) => () => void run(name, () => api.dealStep(m.id, name, userId));

  const a = m.agreement;
  const cancelled = m.status === "cancelled";
  return (
    <article className="deal" aria-label={`Deal with ${m.other_name}, ${m.neighborhood}`}>
      <PhotoGallery photos={m.photos} neighborhood={m.neighborhood} />
      <div className="deal__body">
        <div className="deal__head">
          <div>
            <h3 className="deal__title">
              {m.other_name}
              {m.other_school ? <span className="deal__school"> · {m.other_school}</span> : null}
            </h3>
            <p className="deal__room">
              {m.neighborhood} · {formatMoney(m.rent)}/month
            </p>
          </div>
          <StatusBadge status={m.status} label={m.status_label} />
        </div>
        <div className="deal__badges">
          <SyntheticBadge />
          {room.data && <Badge tone="neutral">{room.data.badge}</Badge>}
        </div>
        {chain && <TrustChain chain={chain} />}
        <Timeline steps={m.steps} cancelText={cancelled ? (m.cancel_text ?? "This match was cancelled.") : null} />
        {!cancelled && m.roommates.length > 0 && (
          <div className="deal__approvals">
            <p className="deal__label">Roommates (simulated)</p>
            <ul>
              {m.roommates.map((r) => (
                <li key={r.id}>
                  <StatusBadge status={r.decision} label={`${r.name}: ${DECISIONS[r.decision] ?? r.decision}`} />
                </li>
              ))}
            </ul>
          </div>
        )}
        {m.status === "landlord_pending" && (
          <p className="deal__wait" role="status">
            Waiting for {m.landlord_company ?? "the landlord"} to approve you for this room (a reminder after {reminderHours} h; the
            request expires after {timeoutHours} h).
          </p>
        )}
        {a && (
          <section className="deal__agreement" aria-label="Agreement">
            <h4 className="deal__subtitle">
              <FileSignature aria-hidden="true" /> Agreement
            </h4>
            <dl className="deal__facts">
              <div>
                <dt>Rent</dt>
                <dd>{formatMoney(a.rent)}/month</dd>
              </div>
              <div>
                <dt>Deposit</dt>
                <dd>{formatMoney(a.deposit)}</dd>
              </div>
              <div>
                <dt>Dates</dt>
                <dd>{formatDateRange(a.start_date, a.end_date)}</dd>
              </div>
              <div>
                <dt>Signed</dt>
                <dd>
                  Sublessor: {a.signed_by_sublessor ? "yes" : "not yet"} · You: {a.signed_by_subletter ? "yes" : "not yet"}
                </dd>
              </div>
              {a.address && (
                <div>
                  <dt>Address (fictional)</dt>
                  <dd>{a.address}</dd>
                </div>
              )}
            </dl>
            {m.status === "landlord_approved" && !a.signed_by_subletter && (
              <Button icon={<FileSignature />} busy={busy === "sign"} onClick={step("sign")}>
                Sign
              </Button>
            )}
            {m.status === "signed" && (
              <Button icon={<Wallet />} busy={busy === "pay"} onClick={step("pay")}>
                Pay first month + deposit (simulated)
              </Button>
            )}
            {m.payments.length > 0 && (
              <ul className="deal__payments" aria-label="Payments (simulated)">
                {m.payments.map((p) => (
                  <li key={p.kind}>
                    <span>
                      {PAYMENT_KINDS[p.kind] ?? p.kind} {formatMoney(p.amount)}
                    </span>
                    <StatusBadge status={p.status} label={PAYMENT_STATUS[p.status] ?? p.status} />
                    <Badge tone="neutral">Simulated</Badge>
                  </li>
                ))}
              </ul>
            )}
            {m.status === "paid" && (
              <Button icon={<Home />} busy={busy === "move-in"} onClick={step("move-in")}>
                Confirm move-in
              </Button>
            )}
          </section>
        )}
        {(m.status === "moved_in" || m.status === "completed") && !m.outcome_answered && (
          <div className="deal__outcome" role="group" aria-label="Did it work out?">
            <p className="deal__label">Did it work out?</p>
            <div className="deal__buttons">
              <Button busy={busy === "yes"} onClick={() => void run("yes", () => api.outcome(m.id, userId, true))}>
                Yes
              </Button>
              <Button variant="secondary" busy={busy === "no"} onClick={() => void run("no", () => api.outcome(m.id, userId, false))}>
                No
              </Button>
            </div>
          </div>
        )}
        {refusal && !refusal.ok && <Refusal message={refusal.message} nextStep={refusal.next_step} onDismiss={() => setRefusal(null)} />}
      </div>
    </article>
  );
}
