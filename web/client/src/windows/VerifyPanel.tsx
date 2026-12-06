import { useQueryClient } from "@tanstack/react-query";
import { MailCheck, TriangleAlert } from "lucide-react";
import { useState, type FormEvent } from "react";
import { api, ApiError, keys, type ApiResult, type User } from "../api/client";
import { Badge } from "../design/Badge";
import { Button } from "../design/Button";
import { Card } from "../design/Card";
import { Refusal } from "../design/Refusal";
import { useToast } from "../design/Toast";
import { plural } from "../format";
import { Field } from "./fields";

export const MAX_TRIES = 3; // config.MAX_VERIFY_TRIES

/** "Simulated check failed: use a school email. 2 tries left." (web/CLAUDE.md 6.2, L2, F1). */
export function failedCheckText(triesLeft: number): string {
  return `Simulated check failed: use a school email. ${plural(triesLeft, "try", "tries")} left.`;
}

interface Props {
  user: User;
  /** What the retry box starts with: the audience profile's school address, else the account's own
   * (F1: Alex's example.com address stays, so two clicks lock him). */
  retryEmail: string;
  /** The last check's result in this window (its reason and next step, R-UX-01). */
  last: ApiResult | null;
  onChecked: (result: ApiResult) => void;
}

/**
 * The simulated school-email check (R-TRUST-02) for a student who hasn't passed it: a red badge with
 * the tries left, the check's reason and next step, and **Check my school email**. Three failures
 * lock the account. A pass shows a green badge on the persona card and the window opens the deck.
 */
export function VerifyPanel({ user, retryEmail, last, onChecked }: Props) {
  const queryClient = useQueryClient();
  const { push } = useToast();
  const [email, setEmail] = useState(retryEmail || user.email);
  const [busy, setBusy] = useState(false);

  if (user.locked) {
    return (
      <Card className="verify">
        <Refusal
          message={last && !last.ok ? last.message : `This account is locked after ${MAX_TRIES} failed school-email checks.`}
          nextStep={last && !last.ok && last.next_step ? last.next_step : "Ask staff to unlock it, or start a new profile."}
        />
      </Card>
    );
  }

  const check = async (event: FormEvent) => {
    event.preventDefault();
    setBusy(true);
    try {
      const result = await api.verify(user.id, email);
      onChecked(result);
      if (result.ok) push({ title: result.message, tone: "sage", kind: "result" });
    } catch (error) {
      onChecked({
        ok: false,
        message: error instanceof ApiError ? error.message : "Something went wrong on our side.",
        next_step: error instanceof ApiError && error.nextStep ? error.nextStep : "Try again, or reload the window.",
      });
    } finally {
      setBusy(false);
      void queryClient.invalidateQueries({ queryKey: keys.user(user.id) });
      void queryClient.invalidateQueries({ queryKey: keys.personas(user.role === "sublessor" ? "sublessor" : "subletter") });
    }
  };

  const failed = user.status === "failed" || (last !== null && !last.ok);
  // The check's own count is newer than the cached account until it refetches.
  const triesLeft = typeof last?.data?.tries_left === "number" ? last.data.tries_left : user.tries_left;
  return (
    <Card className="verify">
      <form onSubmit={(event) => void check(event)} aria-labelledby="verify-title">
        <h2 id="verify-title" className="verify__title">
          <MailCheck aria-hidden="true" /> Confirm your school email
        </h2>
        {failed ? (
          <Badge tone="brick" icon={<TriangleAlert />}>
            {failedCheckText(triesLeft)}
          </Badge>
        ) : (
          <p className="verify__lead">
            Only students get in. The check is simulated: your email must end in .edu ({plural(triesLeft, "try", "tries")} left).
          </p>
        )}
        {last && !last.ok && <Refusal message={last.message} nextStep={last.next_step} />}
        <div className="form__row">
          <Field label="School email">
            <input type="text" inputMode="email" autoComplete="off" value={email} onChange={(event) => setEmail(event.target.value)} />
          </Field>
          <Button type="submit" busy={busy}>
            Check my school email
          </Button>
        </div>
      </form>
    </Card>
  );
}
