import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// The dev server talks to the API on 8000; in production Vercel serves this
// build and VITE_API_BASE points at the API host (see .env.example).
export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: {
      "/api": { target: process.env.JUDGE_API || "http://127.0.0.1:8000", changeOrigin: true },
    },
  },
  build: { outDir: "dist", sourcemap: false },
});
