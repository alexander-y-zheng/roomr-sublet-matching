import { describe, expect, it } from "vitest";
import { formatDemoClock } from "../src/format";
import { roleFromSearch } from "../src/role";

describe("roleFromSearch", () => {
  it("reads each of the four roles", () => {
    expect(roleFromSearch("?role=subletter")).toBe("subletter");
    expect(roleFromSearch("?role=sublessor&as=user:4")).toBe("sublessor");
    expect(roleFromSearch("?role=landlord")).toBe("landlord");
    expect(roleFromSearch("?role=admin")).toBe("admin");
  });

  it("ignores a missing or unknown role", () => {
    expect(roleFromSearch("")).toBeNull();
    expect(roleFromSearch("?role=staff")).toBeNull();
    expect(roleFromSearch("?role=")).toBeNull();
  });
});

describe("formatDemoClock", () => {
  it("formats the naive Boston time without shifting it", () => {
    expect(formatDemoClock("2026-12-08T09:00:00")).toBe("Tue, Dec 8, 9:00 AM");
    expect(formatDemoClock("2026-12-11T21:30:00")).toBe("Fri, Dec 11, 9:30 PM");
  });

  it("returns anything unexpected unchanged", () => {
    expect(formatDemoClock("soon")).toBe("soon");
  });
});
