import { Inbox } from "lucide-react";
import type { ReactNode } from "react";
import "./EmptyState.css";

interface Props {
  title: string;
  icon?: ReactNode;
  children?: ReactNode;
  /** Buttons or links: what the user can do from here. */
  actions?: ReactNode;
}

export function EmptyState({ title, icon, children, actions }: Props) {
  return (
    <div className="empty">
      <span className="empty__icon" aria-hidden="true">
        {icon ?? <Inbox />}
      </span>
      <h2 className="empty__title">{title}</h2>
      {children && <div className="empty__body">{children}</div>}
      {actions && <div className="empty__actions">{actions}</div>}
    </div>
  );
}
