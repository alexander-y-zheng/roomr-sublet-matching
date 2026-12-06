import { useId, useRef, type KeyboardEvent, type ReactNode } from "react";
import { setParams, useSearchParam } from "../session/url";
import "./Tabs.css";

export interface TabDef {
  key: string;
  label: string;
  /** A count shown next to the label (new likes, open matches). */
  count?: number;
}

interface Props {
  tabs: TabDef[];
  /** The URL parameter holding the open tab ("tab" by default): the open tab survives live
   * refreshes and reloads (web/CLAUDE.md 5.2; root step 9 kept each window's tab across redraws). */
  param?: string;
  label: string;
  children: (active: string) => ReactNode;
}

/** Keyed tabs. Only the open tab's panel is rendered; arrow keys, Home and End move between tabs. */
export function Tabs({ tabs, param = "tab", label, children }: Props) {
  const fromUrl = useSearchParam(param);
  const active = tabs.some((t) => t.key === fromUrl) ? (fromUrl as string) : (tabs[0]?.key ?? "");
  const base = useId();
  const refs = useRef<Record<string, HTMLButtonElement | null>>({});

  const select = (key: string, focus = false) => {
    setParams({ [param]: key === tabs[0]?.key ? null : key });
    if (focus) refs.current[key]?.focus();
  };

  const onKeyDown = (event: KeyboardEvent) => {
    const i = tabs.findIndex((t) => t.key === active);
    const go = { ArrowRight: i + 1, ArrowLeft: i - 1, Home: 0, End: tabs.length - 1 }[event.key];
    if (go === undefined) return;
    event.preventDefault();
    const next = tabs[(go + tabs.length) % tabs.length];
    if (next) select(next.key, true);
  };

  return (
    <div className="tabs">
      <div className="tabs__list" role="tablist" aria-label={label} onKeyDown={onKeyDown}>
        {tabs.map((tab) => {
          const selected = tab.key === active;
          return (
            <button
              key={tab.key}
              ref={(el) => {
                refs.current[tab.key] = el;
              }}
              type="button"
              role="tab"
              id={`${base}-tab-${tab.key}`}
              aria-selected={selected}
              aria-controls={`${base}-panel`}
              tabIndex={selected ? 0 : -1}
              className={selected ? "tabs__tab tabs__tab--on" : "tabs__tab"}
              onClick={() => select(tab.key)}
            >
              {tab.label}
              {tab.count ? (
                <>
                  {" "}
                  <span className="tabs__count">{tab.count}</span>
                </>
              ) : null}
            </button>
          );
        })}
      </div>
      <div className="tabs__panel" role="tabpanel" id={`${base}-panel`} aria-labelledby={`${base}-tab-${active}`}>
        {children(active)}
      </div>
    </div>
  );
}
