import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it } from "vitest";
import { SessionProvider, useSession } from "../src/session/SessionProvider";
import { fakeApi, personas } from "./fakeApi";

function Probe() {
  const session = useSession();
  return (
    <>
      <p>acting as {session?.persona ?? "nobody"}</p>
      <button type="button" onClick={() => session?.setPersona("user:9")}>
        Pin the new persona
      </button>
    </>
  );
}

afterEach(() => window.history.replaceState(null, "", "/"));

describe("S4 SessionProvider", () => {
  it("a persona pinned before the menu lists it (just signed up) is kept once the menu refetches (review round 4)", async () => {
    let current = personas();
    let reads = 0;
    fakeApi({
      "/api/personas/*": () => {
        reads += 1;
        return current;
      },
    });
    window.history.replaceState(null, "", "/?role=landlord");
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={client}>
        <SessionProvider role="landlord">
          <Probe />
        </SessionProvider>
      </QueryClientProvider>,
    );
    expect(await screen.findByText("acting as user:1")).toBeInTheDocument();
    // A sign-up just created user 9; the menu read so far doesn't list it, the next one will.
    current = personas({ options: [...personas().options, { value: "user:9", label: "Leo · Drexel University", group: "cast" }] });
    await userEvent.click(screen.getByRole("button", { name: "Pin the new persona" }));
    expect(screen.getByText("acting as user:9")).toBeInTheDocument(); // kept while the menu refetches
    await waitFor(() => expect(reads).toBeGreaterThanOrEqual(2)); // pinning refetched the menu
    await waitFor(() => expect(screen.getByText("acting as user:9")).toBeInTheDocument());
    expect(new URLSearchParams(window.location.search).get("as")).toBe("user:9");
  });

  it("a pinned persona a newer menu still doesn't list is dropped", async () => {
    let reads = 0;
    fakeApi({
      "/api/personas/*": () => {
        reads += 1;
        return personas();
      },
    });
    window.history.replaceState(null, "", "/?role=landlord");
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={client}>
        <SessionProvider role="landlord">
          <Probe />
        </SessionProvider>
      </QueryClientProvider>,
    );
    expect(await screen.findByText("acting as user:1")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Pin the new persona" }));
    await waitFor(() => expect(reads).toBeGreaterThanOrEqual(2));
    await waitFor(() => expect(screen.getByText("acting as user:1")).toBeInTheDocument());
    await waitFor(() => expect(new URLSearchParams(window.location.search).get("as")).toBeNull());
  });
});
