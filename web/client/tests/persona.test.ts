import { describe, expect, it } from "vitest";
import { generationTag, markerKey, resolvePersona, userIdOf } from "../src/session/persona";
import { personas } from "./fakeApi";

const G1 = markerKey(["g1", "user:1", null]);

describe("S4 persona following (web 4.2, root 14.1)", () => {
  it("with no pin, follows the server's default (the suggestion)", () => {
    expect(resolvePersona(personas(), null, null)).toEqual({ value: "user:1", keepPin: false, pinMarker: null });
  });

  it("a pin read from the URL on load is kept, with the current marker as its baseline (a reload keeps it)", () => {
    expect(resolvePersona(personas(), "user:2", null)).toEqual({ value: "user:2", keepPin: true, pinMarker: G1 });
  });

  it("a scenario load (new generation) drops the pin, since a reset reuses ids", () => {
    const after = personas({ marker: ["g2", "user:1", null], suggested: null, default: "user:2" });
    expect(resolvePersona(after, "user:2", G1)).toEqual({ value: "user:2", keepPin: false, pinMarker: null });
  });

  it("a new suggestion that is one of the options moves the window to it", () => {
    const after = personas({ marker: ["g1", "user:2", null], suggested: "user:2", default: "user:2" });
    expect(resolvePersona(after, "user:1", G1)).toMatchObject({ value: "user:2", keepPin: false });
  });

  it("a contrast pick (same suggestion, new pick id) moves the sublessor and landlord windows back to A's people", () => {
    const after = personas({ marker: ["g1", "user:1", 49] });
    expect(resolvePersona(after, "user:2", G1)).toMatchObject({ value: "user:1", keepPin: false });
  });

  it("a marker change whose suggestion is not an option keeps the pin, rebased", () => {
    const after = personas({ marker: ["g1", "signup:maya", null], suggested: "signup:maya", default: "user:1" });
    expect(resolvePersona(after, "user:2", G1)).toEqual({ value: "user:2", keepPin: true, pinMarker: markerKey(after.marker) });
  });

  it("a pin from the URL made in another reset generation is dropped on load (review round 2)", () => {
    // `asg` holds the first 8 characters of the generation the pin was made in.
    expect(resolvePersona(personas(), "user:2", null, "g0")).toMatchObject({ value: "user:1", keepPin: false });
    expect(resolvePersona(personas(), "user:2", null, "g1")).toEqual({ value: "user:2", keepPin: true, pinMarker: G1 });
    expect(generationTag(["f6dc7042d29540298f22d97523ea8717", null, null])).toBe("f6dc7042");
  });

  it("a pin the options were read before is kept until a newer read (a persona just signed up, review round 4)", () => {
    expect(resolvePersona(personas(), "user:9", G1, null, false)).toEqual({ value: "user:9", keepPin: true, pinMarker: G1 });
    expect(resolvePersona(personas(), "user:9", G1, null, true)).toMatchObject({ value: "user:1", keepPin: false });
  });

  it("a pin that names no current option is dropped", () => {
    expect(resolvePersona(personas(), "user:99", G1)).toMatchObject({ value: "user:1", keepPin: false });
  });

  it("userIdOf reads user options only", () => {
    expect(userIdOf("user:12")).toBe(12);
    expect(userIdOf("signup:maya")).toBeNull();
    expect(userIdOf("new_audience")).toBeNull();
    expect(userIdOf(null)).toBeNull();
  });
});
