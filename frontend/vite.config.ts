import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// API_TARGET: куда проксировать /api при `npm run dev` (по умолчанию локальный бэкенд).
const target = process.env.API_TARGET || "http://127.0.0.1:8000";

export default defineConfig({
  plugins: [react()],
  server: { host: true, port: 5173, proxy: { "/api": { target, changeOrigin: true } } },
  build: { outDir: "dist", sourcemap: false },
});
