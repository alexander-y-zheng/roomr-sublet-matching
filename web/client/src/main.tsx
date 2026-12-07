import "@fontsource-variable/fraunces";
import "@fontsource-variable/inter";
import "./design/tokens.css";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { App } from "./App";
import { retryRead, retryReadDelay } from "./api/client";

const queryClient = new QueryClient({
  // A read the server holds back during a scenario load is retried until the load ends (retryRead).
  defaultOptions: { queries: { retry: retryRead, retryDelay: retryReadDelay, refetchOnWindowFocus: true } },
});

const root = document.getElementById("root");
if (!root) throw new Error("index.html has no #root element");

createRoot(root).render(
  <StrictMode>
    <QueryClientProvider client={queryClient}>
      <App />
    </QueryClientProvider>
  </StrictMode>,
);
