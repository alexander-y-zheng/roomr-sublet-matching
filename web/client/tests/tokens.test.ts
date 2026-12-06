import { describe, expect, it } from "vitest";
import tokensCss from "../src/design/tokens.css?raw";
import { AVATAR_FILLS } from "../src/design/Avatar";
import { ROOM_GRADIENTS } from "../src/design/RoomArt";

function tokens(): Record<string, string> {
  const out: Record<string, string> = {};
  for (const match of tokensCss.matchAll(/--([a-z0-9-]+):\s*(#[0-9a-fA-F]{6})\s*;/g)) out[match[1] as string] = match[2] as string;
  return out;
}

function luminance(hex: string): number {
  const [r, g, b] = [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16) / 255).map((v) => (v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4)) as [number, number, number];
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}

export function contrast(a: string, b: string): number {
  const [x, y] = [luminance(a), luminance(b)];
  return (Math.max(x, y) + 0.05) / (Math.min(x, y) + 0.05);
}

const t = tokens();
const v = (name: string): string => {
  const value = t[name];
  if (!value) throw new Error(`no token --${name}`);
  return value;
};

describe("S4 design tokens (web/CLAUDE.md 5.1)", () => {
  it("carries the spec's palette exactly", () => {
    expect(t).toMatchObject({
      bg: "#fbf6ef", surface: "#ffffff", "surface-2": "#f4ece2", ink: "#2b2320", "ink-muted": "#7a6a62", coral: "#e8735a",
      terracotta: "#c4553b", sage: "#5e9b6e", amber: "#e0a23a", brick: "#c8443a", sky: "#5b8db8",
    });
  });

  // Every text/background pair the components use passes WCAG AA (4.5:1 for normal text).
  const pairs: [string, string, string][] = [
    ["ink", "bg", "body text"],
    ["ink", "surface", "card text"],
    ["ink", "surface-2", "chips, tabs"],
    ["ink-muted", "surface", "secondary text on cards"],
    ["ink-muted", "bg", "footer"],
    ["on-coral", "coral", "primary button (coral): ink, since white fails"],
    ["ink", "coral-hover", "primary button hover"],
    ["on-brick", "brick", "danger button"],
    ["on-brick", "brick-ink", "danger button hover"],
    ["link", "bg", "links"],
    ["link", "surface", "links on cards"],
    ["sage-ink", "sage-tint", "reason chips, verified badges"],
    ["amber-ink", "amber-tint", "watch-out chips, pending badges"],
    ["brick-ink", "brick-tint", "flags, refusals"],
    ["sky-ink", "sky-tint", "learning, Simulated check"],
    ["sage-ink", "surface", "passed trust step label"],
    ["brick-ink", "surface", "failed trust step, top-bar error"],
    ["amber-ink", "surface", "current timeline step"],
    ["sky-ink", "surface", "toast icon"],
  ];
  for (const [fg, bg, use] of pairs) {
    it(`--${fg} on --${bg} passes AA (${use})`, () => {
      const on = fg === "on-coral" ? v("ink") : v(fg);
      expect(contrast(on, v(bg))).toBeGreaterThanOrEqual(4.5);
    });
  }

  // The focus ring (S9) is a non-text indicator: at least 3:1 against every ground it sits on.
  for (const bg of ["bg", "surface", "surface-2"]) {
    it(`--focus on --${bg} is at least 3:1 (focus ring)`, () => {
      expect(contrast(v("focus"), v(bg))).toBeGreaterThanOrEqual(3);
    });
  }

  it("white fails on coral, which is why the coral button text is ink", () => {
    expect(contrast("#ffffff", v("coral"))).toBeLessThan(4.5);
  });

  it("initials and RoomArt names in ink pass AA on every fill", () => {
    for (const fill of [...AVATAR_FILLS, ...ROOM_GRADIENTS.flat()]) expect(contrast(v("ink"), fill)).toBeGreaterThanOrEqual(4.5);
  });
});
