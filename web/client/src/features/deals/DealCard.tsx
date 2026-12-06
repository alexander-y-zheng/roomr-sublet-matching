import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ClipboardCheck, FileSignature, Home, Send, Wallet } from "lucide-react";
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

type Step = "propose" | "sign" | "pay" | "move-in" | "room-checked";

/** The reason a roommate's simulated **Reject** records (the Streamlit backup's). */
export const ROOMMATE_DECLINED = "Roommate declined";

interface Props {
  match: Match;
  userId: number;
  reminderHours: number;
  timeoutHours: number;
}

/**
 * One match, from either side (web/CLAUDE.md 6.2-6.3): the room's photos, the status and its
 * Timeline, the roommates' and landlord's answers, the agreement, and this side's next action. The
 * sublessor has **Propose sublet** (R-ROOM-01; a held room refuses, F8), one simulated **Approve** /
 * **Reject** per roommate (a rejection cancels the match, F7), **Sign** and **Room checked** at
 * move-out; the subletter has **Sign**, **Pay first month + deposit (simulated)** ("Held") and
 * **Confirm move-in**. Both answer the outcome question. The fictional address shows only once both
 * have signed (R-PRIV-01). A cancelled deal shows why, for example "This room is available again"
 * after a landlord timeout (F3).
 */
export function DealCard({ match: m, userId, reminderHours, timeoutHours }: Props) {
  const queryClient = useQueryClient();
  const { push } = useToast();
  const [busy, setBusy] = useState<string | null>(null);
  const [refusal, setRefusal] = useState<ApiResult | null>(null);
  // The room's chain of trust (web 3.2): the owner and tenant steps, as on the deck's room card.
  const room = useQuery({ queryKey: keys.listing(m.listing_id), queryFn: () => api.listing(m.listing_id) });
  const sublessor = m.my_side === "sublessor";
  // The subletter sees the owner and tenant steps here, as on the deck's room card; the sublessor's
  // own room shows its whole chain on the status card.
  const chain =
    room.data && !sublessor ? { ...room.data.trust, steps: room.data.trust.steps.filter((s) => s.key !== "student") } : null;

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
      for (const key of [keys.matches(userId), keys.deck(userId), keys.listingsOf(userId), keys.listing(m.listing_id)])
        void queryClient.invalidateQueries({ queryKey: key });
    }
  };
  const step = (name: Step) => () => void run(name, () => api.dealStep(m.id, name, userId));

  const a = m.agreement;
  const cancelled = m.status === "cancelled";
  const mineSigned = a ? (sublessor ? a.signed_by_sublessor : a.signed_by_subletter) : false;
  return (
    <article className="deal" aria-label={`Deal with ${m.other_name}, ${m.neighborhood}`}>
      <PhotoGallery photos={m.photos} neighborhood={m.neighborhood} />
      <div className="deal__body">
        <div className="deal__head">
          <div>
            <h3 className="deal__title">
              {m.other_name}
              {m.other_school ? <span className="deal__school"> · {m.other_school}</span> : null} <SyntheticBadge />
            </h3>
            <p className="deal__room">
              {m.neighborhood} · {formatMoney(m.rent)}/month {room.data && <Badge tone="neutral">{room.data.badge}</Badge>}
            </p>
          </div>
          <StatusBadge status={m.status} label={m.status_label} />
        </div>
        {chain && <TrustChain chain={chain} />}
        <Timeline steps={m.steps} cancelText={cancelled ? (m.cancel_text ?? "This match was cancelled.") : null} />
        {sublessor && m.status === "matched" && (
          <div className="deal__next">
            <p className="deal__hint">Next: your roommates approve {m.other_name}, then your landlord does.</p>
            <Button icon={<Send />} busy={busy === "propose"} onClick={step("propose")}>
              Propose sublet
            </Button>
          </div>
        )}
        {!cancelled && m.roommates.length > 0 && (
          <div className="deal__approvals">
            <p className="deal__label">Roommates (simulated)</p>
            <ul>
              {m.roommates.map((r) => (
                <li key={r.id} className="deal__roommate">
                  <StatusBadge status={r.decision} label={`${r.name}: ${DECISIONS[r.decision] ?? r.decision}`} />
                  {sublessor && m.status === "proposed" && r.decision === "pending" && (
                    <span className="deal__decide">
                      <Button
                        size="sm"
                        aria-label={`Approve ${r.name}`}
                        busy={busy === `ok-${r.id}`}
                        disabled={busy !== null}
                        onClick={() => void run(`ok-${r.id}`, () => api.roommateDecide(r.id, true))}
                      >
                        Approve
                      </Button>
                      <Button
                        size="sm"
                        variant="danger"
                        aria-label={`Reject ${r.name}`}
                        busy={busy === `no-${r.id}`}
                        disabled={busy !== null}
                        onClick={() => void run(`no-${r.id}`, () => api.roommateDecide(r.id, false, ROOMMATE_DECLINED))}
                      >
                        Reject
                      </Button>
                    </span>
                  )}
                </li>
              ))}
            </ul>
          </div>
        )}
        {m.status === "landlord_pending" && (
          <p className="deal__wait" role="status">
            Waiting for {m.landlord_company ?? "the landlord"} to approve {sublessor ? `${m.other_name} for your room` : "you for this room"}{" "}
            (a reminder after {reminderHours} h; the request expires after {timeoutHours} h).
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
                  {sublessor
                    ? `You: ${a.signed_by_sublessor ? "yes" : "not yet"} · ${m.other_name}: ${a.signed_by_subletter ? "yes" : "not yet"}`
                    : `Sublessor: ${a.signed_by_sublessor ? "yes" : "not yet"} · You: ${a.signed_by_subletter ? "yes" : "not yet"}`}
                </dd>
              </div>
              {sublessor && (
                <div>
                  <dt>Your fee when confirmed</dt>
                  <dd>{formatMoney(a.fee)}</dd>
                </div>
              )}
              {a.address && (
                <div>
                  <dt>Address (fictional)</dt>
                  <dd>{a.address}</dd>
                </div>
              )}
            </dl>
            {m.status === "landlord_approved" && !mineSigned && (
              <Button icon={<FileSignature />} busy={busy === "sign"} onClick={step("sign")}>
                Sign
              </Button>
            )}
            {m.status === "signed" && !sublessor && (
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
            {m.status === "signed" && sublessor && (
              <p className="deal__hint">Waiting for {m.other_name} to pay the first month and deposit (simulated).</p>
            )}
            {m.status === "paid" && !sublessor && (
              <Button icon={<Home />} busy={busy === "move-in"} onClick={step("move-in")}>
                Confirm move-in
              </Button>
            )}
            {m.status === "paid" && sublessor && (
              <p className="deal__hint">The money is held on Roomr until {m.other_name} confirms move-in.</p>
            )}
            {m.status === "moved_in" && sublessor && (
              <div className="deal__next">
                <p className="deal__hint">At move-out, check the room: the deposit goes back to {m.other_name}.</p>
                <Button icon={<ClipboardCheck />} busy={busy === "room-checked"} onClick={step("room-checked")}>
                  Room checked
                </Button>
              </div>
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
