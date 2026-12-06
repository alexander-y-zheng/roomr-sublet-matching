import { AnimatePresence, motion } from "framer-motion";
import { ShieldCheck } from "lucide-react";
import { api, type StaffItem } from "../../api/client";
import { Badge, StatusBadge } from "../../design/Badge";
import { Button } from "../../design/Button";
import { Card } from "../../design/Card";
import { Chip } from "../../design/Chip";
import { EmptyState } from "../../design/EmptyState";
import { Refusal } from "../../design/Refusal";
import { useReduceMotion } from "../../design/motion";
import { useAction } from "./useAction";

type Decision = "clear" | "confirm-fraud" | "approve-ownership" | "reject-ownership";

/** One open item: its kind, reasons, context and the text that was flagged, with **Clear** /
 * **Confirm fraud**, or **Reject** / **Approve** for an ownership review (R-TRUST-04). */
function OpenItem({ item, actor }: { item: StaffItem; actor: number | null }) {
  const decide = useAction((d: Decision) => api.staffDecide(item.id, d, actor));
  const reduce = useReduceMotion();
  const ownership = item.decided_by === "approve_reject";
  const pending = (d: Decision) => decide.busy && decide.vars === d;
  return (
    <motion.li
      layout={reduce ? false : "position"}
      initial={reduce ? { opacity: 0 } : { opacity: 0, y: -12 }}
      animate={{ opacity: 1, y: 0 }}
      exit={{ opacity: 0 }}
      transition={{ duration: 0.25 }}
    >
      <Card as="article" className="staff__item" aria-label={`${item.kind_label} · item ${item.id}`}>
        <div className="staff__head">
          <h3 className="staff__kind">{item.kind_label}</h3>
          <span className="admin__caption">item {item.id}</span>
          <StatusBadge status={item.status} label={item.status_label} />
        </div>
        <ul className="staff__reasons" aria-label="Reasons">
          {item.reasons.map((r) => (
            <li key={r}>
              <Chip kind="flag">{r}</Chip>
            </li>
          ))}
        </ul>
        <p className="staff__context">{item.context}</p>
        {item.text && <blockquote className="staff__text">“{item.text}”</blockquote>}
        <div className="admin__actions">
          {ownership ? (
            <>
              <Button variant="secondary" disabled={decide.busy} busy={pending("reject-ownership")} onClick={() => decide.run("reject-ownership")}>
                Reject
              </Button>
              <Button disabled={decide.busy} busy={pending("approve-ownership")} onClick={() => decide.run("approve-ownership")}>
                Approve
              </Button>
            </>
          ) : (
            <>
              <Button variant="secondary" disabled={decide.busy} busy={pending("clear")} onClick={() => decide.run("clear")}>
                Clear
              </Button>
              <Button variant="danger" disabled={decide.busy} busy={pending("confirm-fraud")} onClick={() => decide.run("confirm-fraud")}>
                Confirm fraud
              </Button>
            </>
          )}
        </div>
        {decide.refusal && <Refusal message={decide.refusal.message} nextStep={decide.refusal.next_step} onDismiss={decide.dismiss} />}
      </Card>
    </motion.li>
  );
}

/**
 * Staff review (R-FLAG-01, root 13.2; R-TRUST-04): flagged listings, chat messages and like notes,
 * and ownership reviews. Open items first; new ones animate in when another window flags something.
 */
export function StaffReview({ items, actor }: { items: StaffItem[]; actor: number | null }) {
  const open = items.filter((i) => i.open);
  const done = items.filter((i) => !i.open);
  return (
    <section className="staff" aria-labelledby="staff-title">
      <div className="staff__title">
        <h2 id="staff-title" className="admin__heading">
          Staff review ({open.length} open)
        </h2>
        <Badge tone="neutral">All users and listings synthetic</Badge>
      </div>
      {open.length === 0 ? (
        <Card>
          <EmptyState title="Nothing to review" icon={<ShieldCheck />}>
            All clear. Flagged listings, chat messages, like notes and ownership reviews appear here within about 2
            seconds.
          </EmptyState>
        </Card>
      ) : (
        <ul className="staff__list" aria-label="Open items">
          <AnimatePresence initial={false}>
            {open.map((item) => (
              <OpenItem key={item.id} item={item} actor={actor} />
            ))}
          </AnimatePresence>
        </ul>
      )}
      {done.length > 0 && (
        <details className="staff__done">
          <summary>Resolved ({done.length})</summary>
          <ul aria-label="Resolved items">
            {done.map((item) => (
              <li key={item.id}>
                <StatusBadge status={item.status} label={item.status_label} /> {item.kind_label} · item {item.id} · {item.context}
              </li>
            ))}
          </ul>
        </details>
      )}
    </section>
  );
}
