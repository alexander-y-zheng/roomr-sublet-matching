import { useQuery } from "@tanstack/react-query";
import { Sparkles } from "lucide-react";
import { useState, type FormEvent } from "react";
import { api, ApiError, keys, type ApiResult } from "../../api/client";
import { Button } from "../../design/Button";
import { Card } from "../../design/Card";
import { Refusal } from "../../design/Refusal";
import { useToast } from "../../design/Toast";
import { Field } from "../fields";
import { demoRequest, requestDefaults, RequestFields, saveRequest, type RequestDraft } from "./RequestForm";

interface Props {
  personaKey: string;
  /** The menu's label for this sign-up ("＋ Sign up: Leo"). */
  label: string | null;
  /** The account exists now: the window switches to it and shows its school check's result. */
  onSignedUp: (userId: number, check: ApiResult) => void;
}

/**
 * A cast subletter's sign-up (MAIN, F1, root 14.1): first name, school email, the request and the six
 * answers in one form, filled by **Fill demo values**. **Sign up** creates the account, saves the
 * answers and the request, then runs the simulated school-email check (one service per call, as the
 * Streamlit form does).
 */
export function SignUpForm({ personaKey, label, onSignedUp }: Props) {
  const { push } = useToast();
  const options = useQuery({ queryKey: keys.formOptions, queryFn: api.formOptions });
  const demo = useQuery({ queryKey: keys.demoValues, queryFn: api.demoValues });
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [draft, setDraft] = useState<RequestDraft | null>(null);
  const [busy, setBusy] = useState(false);
  const [refusal, setRefusal] = useState<ApiResult | null>(null);
  const o = options.data;
  if (o && draft === null) setDraft(requestDefaults(o));
  if (options.isError) return <Refusal message="Couldn't load the form's choices." nextStep="Reload the window." />;
  if (!o || !draft) return <Card aria-busy="true">Loading…</Card>;

  const who = label?.replace(/^＋\s*Sign up:\s*/, "") ?? personaKey;
  const fill = () => {
    const d = demo.data;
    if (!d) return;
    const signup = d.signup[personaKey];
    if (signup) {
      setName(signup.name ?? "");
      setEmail(signup.email ?? "");
    }
    setDraft(demoRequest(draft, d.request[personaKey], d.answers[personaKey]));
  };

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    setBusy(true);
    setRefusal(null);
    try {
      const made = await api.signUp({ role: "subletter", display_name: name, email, persona_key: personaKey });
      const userId = made.data?.user_id;
      if (!made.ok || typeof userId !== "number") {
        setRefusal(made);
        return;
      }
      // The account exists now, so the school check runs either way. A refused request (say, an end
      // date before the start) is said here; the window then asks for the request again.
      const saved = await saveRequest(userId, draft);
      if (!saved.ok) push({ title: saved.message, body: saved.next_step || undefined, tone: "brick", kind: "result" });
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
      // The account exists, so the window moves to it whatever happened next (it signs up once).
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
      <form onSubmit={(event) => void submit(event)} aria-labelledby="signup-title">
        <div className="form__head">
          <h1 id="signup-title" className="form__title">
            Sign up as a subletter ({who})
          </h1>
          <Button type="button" variant="secondary" size="sm" icon={<Sparkles />} onClick={fill} disabled={!demo.data}>
            Fill demo values
          </Button>
        </div>
        <p className="form__lead">Every profile is synthetic. Only students can sign up: the school-email check is simulated.</p>
        <div className="form__grid">
          <Field label="First name">
            <input type="text" value={name} required maxLength={40} onChange={(event) => setName(event.target.value)} />
          </Field>
          <Field label="School email">
            <input type="text" inputMode="email" autoComplete="off" value={email} required onChange={(event) => setEmail(event.target.value)} />
          </Field>
        </div>
        <RequestFields o={o} draft={draft} onChange={setDraft} prefix={`su-${personaKey}`} />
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
