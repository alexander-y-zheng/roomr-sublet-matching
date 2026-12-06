import { useQuery, useQueryClient } from "@tanstack/react-query";
import { motion } from "framer-motion";
import { SendHorizontal, ShieldAlert } from "lucide-react";
import { useEffect, useRef, useState, type FormEvent } from "react";
import { api, ApiError, keys, type ApiResult } from "../../api/client";
import { Avatar } from "../../design/Avatar";
import { Button } from "../../design/Button";
import { Refusal } from "../../design/Refusal";
import { useReduceMotion } from "../../design/motion";
import { formatDemoClock } from "../../format";
import "./Chat.css";

interface Props {
  matchId: number;
  viewerId: number;
  /** The other person's first name, for the heading. */
  otherName: string;
  /** Fill demo values for this persona's message (the cast's chat lines), if any. */
  demoText?: string;
  maxChars: number;
  /** A cancelled match: the chat is closed (the service refuses new messages). */
  closed?: boolean;
}

/**
 * The chat of one match (web/CLAUDE.md 6.2, R-MATCH-01: it exists only after a mutual like):
 * bubbles with the sender's initials and the demo-clock time. A message asking for an off-platform
 * payment shows the warning banner on the recipient's side (R-PAY-01, root 13.2). New messages from
 * the other window arrive through the live stream and animate in.
 */
export function Chat({ matchId, viewerId, otherName, demoText, maxChars, closed = false }: Props) {
  const queryClient = useQueryClient();
  const reduce = useReduceMotion();
  const messages = useQuery({ queryKey: keys.messages(matchId, viewerId), queryFn: () => api.messages(matchId, viewerId) });
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [refusal, setRefusal] = useState<ApiResult | null>(null);
  const list = useRef<HTMLOListElement>(null);
  const count = messages.data?.length ?? 0;
  useEffect(() => {
    const element = list.current;
    if (element) element.scrollTop = element.scrollHeight;
  }, [count]);

  const send = async (event: FormEvent) => {
    event.preventDefault();
    if (busy || !text.trim()) return;
    setBusy(true);
    setRefusal(null);
    try {
      const result = await api.sendMessage(matchId, viewerId, text);
      if (result.ok) setText("");
      else setRefusal(result);
      await queryClient.invalidateQueries({ queryKey: keys.messages(matchId, viewerId) });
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

  return (
    <section className="chat" aria-label={`Chat with ${otherName}`}>
      <h3 className="chat__title">Chat with {otherName}</h3>
      {messages.isError ? (
        <Refusal message="Couldn't load this chat." nextStep="Reload the window." />
      ) : count === 0 ? (
        <p className="chat__empty">No messages yet. Say hi!</p>
      ) : (
        <ol className="chat__list" ref={list} aria-label="Messages" aria-live="polite">
          {(messages.data ?? []).map((m) => (
            <motion.li
              key={m.id}
              className={m.mine ? "chat__msg chat__msg--mine" : "chat__msg"}
              initial={reduce ? { opacity: 0 } : { opacity: 0, y: 8 }}
              animate={{ opacity: 1, y: 0 }}
              transition={{ duration: 0.2 }}
            >
              <Avatar name={m.sender_name} size="sm" />
              <div className="chat__bubble-wrap">
                <p className="chat__meta">
                  <span className="chat__sender">{m.mine ? "You" : m.sender_name}</span> · {formatDemoClock(m.at)}
                </p>
                <p className="chat__bubble">{m.text}</p>
                {m.warning && (
                  <p className="chat__warning" role="alert">
                    <ShieldAlert aria-hidden="true" />
                    <span>{m.warning}</span>
                  </p>
                )}
              </div>
            </motion.li>
          ))}
        </ol>
      )}
      {closed ? (
        <p className="chat__closed">This match was cancelled, so the chat is closed.</p>
      ) : (
        <form className="chat__form" onSubmit={(event) => void send(event)}>
          <label className="visually-hidden" htmlFor={`chat-${matchId}`}>
            Message
          </label>
          <input
            id={`chat-${matchId}`}
            type="text"
            value={text}
            maxLength={maxChars}
            placeholder={`Message ${otherName}`}
            onChange={(event) => setText(event.target.value)}
          />
          <Button type="submit" icon={<SendHorizontal />} busy={busy} disabled={!text.trim()}>
            Send
          </Button>
          {demoText && (
            <Button type="button" variant="ghost" size="sm" onClick={() => setText(demoText)}>
              Fill demo values
            </Button>
          )}
        </form>
      )}
      {refusal && !refusal.ok && <Refusal message={refusal.message} nextStep={refusal.next_step} onDismiss={() => setRefusal(null)} />}
    </section>
  );
}
