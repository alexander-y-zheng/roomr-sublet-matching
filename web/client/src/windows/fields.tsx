import type { ReactNode } from "react";
import type { Schemas } from "../api/client";

type Choice = Schemas["Choice"];

/** The six habit questions' titles (the Streamlit QUESTION_TITLES, root section 7). */
export const QUESTION_TITLES: Record<string, string> = {
  bedtime: "Bedtime",
  cleanliness: "Tidiness",
  guests: "Guests",
  noise: "Noise at home",
  smoking: "Smoking",
  pets: "Pets",
};

export const FURNISHED_LABELS: Record<string, string> = { yes: "Furnished", no: "Unfurnished", any: "Either" };

interface SegmentedProps {
  /** The group's label (its legend). */
  label: string;
  name: string;
  choices: Choice[];
  value: string;
  onChange: (value: string) => void;
  /** `lg`: the audience form's period options, large enough to tap from the stage. */
  size?: "md" | "lg";
  /** Off while a choice is being saved (Demo Control's ranking mode: one switch at a time). */
  disabled?: boolean;
}

/** A segmented control: native radio buttons styled as pills, so arrow keys and screen readers work
 * as for any radio group, and the form offers only the fixed answers (root section 7, L3). */
export function Segmented({ label, name, choices, value, onChange, size = "md", disabled = false }: SegmentedProps) {
  return (
    <fieldset className={`seg seg--${size}`} disabled={disabled}>
      <legend className="seg__legend">{label}</legend>
      <div className="seg__options">
        {choices.map((c) => (
          <label key={c.value} className={c.value === value ? "seg__option seg__option--on" : "seg__option"}>
            <input type="radio" name={name} value={c.value} checked={c.value === value} onChange={() => onChange(c.value)} />
            <span>{c.label}</span>
          </label>
        ))}
      </div>
    </fieldset>
  );
}

/** The six fixed habit answers as segmented controls. */
export function HabitFields({
  prefix,
  questions,
  answers,
  onChange,
}: {
  prefix: string;
  questions: Record<string, Choice[]>;
  answers: Record<string, string>;
  onChange: (question: string, answer: string) => void;
}) {
  return (
    <div className="form__habits">
      {Object.entries(questions).map(([q, choices]) => (
        <Segmented
          key={q}
          label={QUESTION_TITLES[q] ?? q}
          name={`${prefix}-${q}`}
          choices={choices}
          value={answers[q] ?? ""}
          onChange={(a) => onChange(q, a)}
        />
      ))}
    </div>
  );
}

/** A labeled field (text, number, date or select) in the forms' style. */
export function Field({ label, children, hint }: { label: string; children: ReactNode; hint?: string }) {
  return (
    <label className="field">
      <span className="field__label">{label}</span>
      {children}
      {hint && <span className="field__hint">{hint}</span>}
    </label>
  );
}
