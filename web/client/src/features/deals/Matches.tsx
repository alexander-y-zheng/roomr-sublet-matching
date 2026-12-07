import { useQuery } from "@tanstack/react-query";
import { MessagesSquare } from "lucide-react";
import { api, keys } from "../../api/client";
import { StatusBadge, SyntheticBadge } from "../../design/Badge";
import { EmptyState } from "../../design/EmptyState";
import { NewRow, NewRows } from "../../design/NewRow";
import { Refusal } from "../../design/Refusal";
import { Chat } from "../chat/Chat";
import { DealCard } from "./DealCard";
import { setParams, useSearchParam } from "../../session/url";

export const MATCH_PARAM = "match"; // the open match, kept in the URL so a reload keeps it

interface Props {
  userId: number;
  personaKey: string | null;
}

/**
 * Matches (web/CLAUDE.md 6.2): every match, newest first, the open one's deal card (timeline,
 * agreement, sign, pay, move-in, outcome) and its chat. The open match lives in the URL (`match`),
 * so **Open chat** on the match overlay and a reload land on it.
 */
export function Matches({ userId, personaKey }: Props) {
  const matches = useQuery({ queryKey: keys.matches(userId), queryFn: () => api.matches(userId) });
  const options = useQuery({ queryKey: keys.formOptions, queryFn: api.formOptions });
  const demo = useQuery({ queryKey: keys.demoValues, queryFn: api.demoValues });
  const picked = Number(useSearchParam(MATCH_PARAM));
  if (matches.isError) return <Refusal message="Couldn't load your matches." nextStep="Reload the window." />;
  const list = matches.data;
  if (!list) return <p aria-busy="true">Loading…</p>;
  if (list.length === 0) {
    return (
      <EmptyState title="No matches yet" icon={<MessagesSquare />}>
        When you both say yes, the match and its chat open here. Keep swiping!
      </EmptyState>
    );
  }
  const open = list.find((m) => m.id === picked) ?? list.find((m) => m.status !== "cancelled") ?? list[0];
  if (!open) return null;
  const o = options.data;
  return (
    <div className="matches">
      {list.length > 1 && (
        <ul className="matches__list" aria-label="Your matches">
          <NewRows>
            {list.map((m) => (
              <NewRow key={m.id}>
                <button
                  type="button"
                  className={m.id === open.id ? "matches__pick matches__pick--on" : "matches__pick"}
                  aria-pressed={m.id === open.id}
                  onClick={() => setParams({ [MATCH_PARAM]: String(m.id) })}
                >
                  <span className="matches__who">
                    {m.other_name} · {m.neighborhood}
                  </span>
                  <span className="matches__badges">
                    <SyntheticBadge />
                    <StatusBadge status={m.status} label={m.status_label} />
                  </span>
                </button>
              </NewRow>
            ))}
          </NewRows>
        </ul>
      )}
      <div className="matches__open">
        <DealCard
          key={open.id}
          match={open}
          userId={userId}
          reminderHours={o?.landlord_reminder_hours ?? 48}
          timeoutHours={o?.landlord_timeout_hours ?? 72}
        />
        <Chat
          key={`chat-${open.id}`}
          matchId={open.id}
          viewerId={userId}
          otherName={open.other_name}
          demoText={personaKey ? demo.data?.chat[personaKey] : undefined}
          maxChars={o?.message_max_chars ?? 500}
          closed={open.status === "cancelled"}
        />
      </div>
    </div>
  );
}
