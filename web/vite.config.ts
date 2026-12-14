import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: {
    port: 5173,
    // FastAPI (uvicorn on :8000); same origin for the browser, so the session cookie is sent.
    proxy: { "/api": "http://127.0.0.1:8000" },
  },
});
