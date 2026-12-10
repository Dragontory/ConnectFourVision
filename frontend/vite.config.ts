import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    strictPort: true,
    // The UI calls relative /api/... URLs; the dev server forwards them to the
    // FastAPI backend. 127.0.0.1 (not "localhost") avoids IPv6 lookups on Windows.
    proxy: { "/api": "http://127.0.0.1:8000" },
  },
});
