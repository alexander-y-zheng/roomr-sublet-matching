import { useQuery } from "@tanstack/react-query";
import { Sparkles } from "lucide-react";
import { useState, type FormEvent } from "react";
import { api, ApiError, keys, type ApiResult } from "../../api/client";
import { Button } from "../../design/Button";
import { Card } from "../../design/Card";
import { Refusal } from "../../design/Refusal";
import { Field } from "../fields";

interface Props {
  personaKey: string;
  /** The menu's label for this sign-up ("＋ Sign up: Maya"). */
  label: string | null;
  /** The account exists now: the window switches to it and shows its school check's result. */
  onSignedUp: (userId: number, check: ApiResult) => void;
}

/**
 * A cast sublessor's sign-up (MAIN, root 14.2): first name and school email, filled by **Fill demo
 * values**. **Sign up** creates the account, then runs the simulated school-email check (R-TRUST-02:
 * a student lists only after it passes), one service per call as the Streamlit form does.
 */
export function SignUpForm({ personaKey, label, onSignedUp }: Props) {
  const demo = useQuery({ queryKey: keys.demoValues, queryFn: api.demoValues });
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [busy, setBusy] = useState(false);
  const [refusal, setRefusal] = useState<ApiResult | null>(null);
  const who = label?.replace(/^＋\s*Sign up:\s*/, "") ?? personaKey;
  const fill = () => {
    const signup = demo.data?.signup[personaKey];
    if (!signup) return;
    setName(signup.name ?? "");
    setEmail(signup.email ?? "");
  };

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    setBusy(true);
    setRefusal(null);
    try {
      const made = await api.signUp({ role: "sublessor", display_name: name, email, persona_key: personaKey });
      const userId = made.data?.user_id;
      if (!made.ok || typeof userId !== "number") {
        setRefusal(made);
        return;
      }
      let check: ApiResult;
      try {
        check = await api.verify(userId, null);
      } catch (error) {
        check = {
          ok: false,
          message: error instanceof ApiError ? error.message : "Something went wrong on our side.",
          next_step: "Check your school email again below.",
        };
      }
      // The account exists, so the window moves to it whatever the check said (it signs up once).
      onSignedUp(userId, check);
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
    <Card className="form">
      <form onSubmit={(event) => void submit(event)} aria-labelledby="sls-signup-title">
        <div className="form__head">
          <h1 id="sls-signup-title" className="form__title">
            Sign up as a sublessor ({who})
          </h1>
          <Button type="button" variant="secondary" size="sm" icon={<Sparkles />} onClick={fill} disabled={!demo.data?.signup[personaKey]}>
            Fill demo values
          </Button>
        </div>
        <p className="form__lead">
          Leaving Boston for co-op? List your room. Every profile is synthetic; the school-email check is simulated.
        </p>
        <div className="form__grid">
          <Field label="First name">
            <input type="text" value={name} required maxLength={40} onChange={(event) => setName(event.target.value)} />
          </Field>
          <Field label="School email">
            <input type="text" inputMode="email" autoComplete="off" value={email} required onChange={(event) => setEmail(event.target.value)} />
          </Field>
        </div>
        <div className="form__actions">
          <Button type="submit" size="lg" busy={busy}>
            Sign up
          </Button>
        </div>
        {refusal && !refusal.ok && <Refusal message={refusal.message} nextStep={refusal.next_step} onDismiss={() => setRefusal(null)} />}
      </form>
    </Card>
  );
}
