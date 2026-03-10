import { ChakraProvider, ColorModeScript } from "@chakra-ui/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import React from "react";
import ReactDOM from "react-dom/client";
import { Toaster } from "react-hot-toast";
import { I18nextProvider } from "react-i18next";
import { RouterProvider } from "react-router";
import i18n from "@/i18n/config";
import { router } from "@/router";
import { darkThemeClass, semanticTokens } from "@/styles/themes.css";
import theme from "@/theme";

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
    <ColorModeScript initialColorMode="dark" />
    <ChakraProvider theme={theme}>
      <QueryClientProvider client={queryClient}>
        <I18nextProvider i18n={i18n}>
          <div className={darkThemeClass}>
            <RouterProvider router={router} />
            <Toaster
              position="top-right"
              toastOptions={{
                duration: 5000,
                error: {
                  duration: 7000,
                  style: {
                    background: semanticTokens.color.bg.toast.danger,
                    color: semanticTokens.color.text.danger,
                    border: `1px solid ${semanticTokens.color.border.toastDanger}`,
                  },
                },
                success: {
                  style: {
                    background: semanticTokens.color.bg.toast.success,
                    color: semanticTokens.color.text.success,
                    border: `1px solid ${semanticTokens.color.border.toastSuccess}`,
                  },
                },
                style: {
                  maxWidth: "480px",
                  fontSize: "14px",
                  background: semanticTokens.color.bg.toast.default,
                  color: semanticTokens.color.text.primary,
                  border: `1px solid ${semanticTokens.color.border.subtle}`,
                },
              }}
            />
          </div>
        </I18nextProvider>
      </QueryClientProvider>
    </ChakraProvider>
  </React.StrictMode>,
);
