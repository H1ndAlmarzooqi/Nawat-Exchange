import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// in development the API runs on :8000; in Docker, Caddy serves both on one origin
export default defineConfig({
  plugins: [react()],
  server: { proxy: { "/v1": "http://localhost:8000" } },
});
