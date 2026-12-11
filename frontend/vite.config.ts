import { defineConfig, loadEnv } from "vite";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";

export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, ".", "");
  const backendTarget = env.VITE_BACKEND_PROXY_TARGET || "http://127.0.0.1:8000";

  const proxyConfig = {
    target: backendTarget,
    changeOrigin: true,
  };

  return {
    plugins: [react(), tailwindcss()],
    server: {
      host: true,
      port: 5173,
      allowedHosts: true,
      proxy: {
        "/auth": proxyConfig,
        "/events": proxyConfig,
        "/schedule": proxyConfig,
        "/push": proxyConfig,
        "/reminders": proxyConfig,
        "/facts": proxyConfig,
        "/remember": proxyConfig,
        "/chat": proxyConfig,
        // "/patient" is both an API path and a page of the app: a browser opening the
        // page asks for HTML and gets the app; the app's own fetch gets the API.
        "/patient": {
          ...proxyConfig,
          bypass: (req) =>
            req.headers.accept?.includes("text/html") ? "/index.html" : undefined,
        },
        "/people": proxyConfig,
        "/face-api": proxyConfig,
        "/face": proxyConfig,
      },
    },
  };
});
