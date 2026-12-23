import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

export default defineConfig({
  plugins: [react()],
  server: {
    host: "127.0.0.1",
    port: 5173,
    strictPort: true,
    proxy: {
      "/v1/workspaces": {
        target: `http://127.0.0.1:${process.env.MODORA_WEB_PORT || "8000"}`,
        changeOrigin: false,
      },
      "/v1/identity": {
        target: `http://127.0.0.1:${process.env.MODORA_WEB_PORT || "8000"}`,
        changeOrigin: false,
      },
    },
  },
  preview: { host: "127.0.0.1", port: 4173, strictPort: true },
});
