import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import { vanillaExtractPlugin } from "@vanilla-extract/vite-plugin";
import path from "path";
import type { ProxyOptions } from "vite";

const apiTarget = process.env.VITE_DEV_API_TARGET ?? "http://127.0.0.1:8080";
const authTarget = process.env.VITE_DEV_AUTH_TARGET ?? "http://127.0.0.1:8081";

function createDebugProxy(target: string, prefix: string): ProxyOptions {
  return {
    target,
    changeOrigin: true,
    secure: false,
    rewrite: (requestPath) => {
      if (prefix === "/api") {
        return requestPath.replace(/^\/api/, "");
      }

      return requestPath;
    },
    configure: (proxy) => {
      proxy.on("proxyReq", (_proxyReq, req) => {
        console.log(`[vite-proxy] ${req.method ?? "GET"} ${req.url ?? prefix} -> ${target}`);
      });

      proxy.on("error", (error, req) => {
        console.error(
          `[vite-proxy] ${req.method ?? "GET"} ${req.url ?? prefix} failed -> ${target}: ${error.message}`,
        );
      });
    },
  };
}

export default defineConfig({
  plugins: [react(), vanillaExtractPlugin()],
  resolve: {
    alias: {
      "@": path.resolve(__dirname, "./src"),
    },
  },
  server: {
    port: 3999,
    strictPort: true,
    proxy: {
      "/api": createDebugProxy(apiTarget, "/api"),
      "/auth": createDebugProxy(authTarget, "/auth"),
    },
  },
});
