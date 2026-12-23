import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { createRoot } from "react-dom/client";
import { App } from "./App";
import { applyDocumentLocale } from "./i18n/document";
import { resolveLocale } from "./i18n/locale";

const initialLocale = resolveLocale();
applyDocumentLocale(initialLocale);

const queryClient = new QueryClient();
const root = document.getElementById("root");
if (!root) throw new Error("Missing root element");

createRoot(root).render(
  <QueryClientProvider client={queryClient}>
    <App initialLocale={initialLocale} />
  </QueryClientProvider>,
);
