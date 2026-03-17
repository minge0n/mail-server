import "@/globals.css";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import React from "react";
import ReactDOM from "react-dom/client";
import { Toaster } from "sonner";
import { I18nextProvider } from "react-i18next";
import { RouterProvider } from "react-router";
import i18n from "@/i18n/config";
import { router } from "@/router";
import { ThemeProvider } from "@/components/theme-provider";
import { TooltipProvider } from "@/components/ui/tooltip";

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      refetchOnWindowFocus: false,
      retry: 1,
    },
  },
});

ReactDOM.createRoot(document.getElementById("root")!).render(
  <React.StrictMode>
    <ThemeProvider defaultTheme="dark" storageKey="ui-theme">
      <QueryClientProvider client={queryClient}>
        <I18nextProvider i18n={i18n}>
          <TooltipProvider>
            <RouterProvider router={router} />
          </TooltipProvider>
          <Toaster
            position="top-right"
            richColors
            theme="system"
            toastOptions={{ duration: 5000 }}
          />
        </I18nextProvider>
      </QueryClientProvider>
    </ThemeProvider>
  </React.StrictMode>,
);
