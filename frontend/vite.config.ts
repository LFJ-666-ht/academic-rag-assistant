import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

export default defineConfig({
  plugins: [react()],
  build: {
    target: "es2022",
    cssCodeSplit: true,
    reportCompressedSize: false,
    rollupOptions: {
      output: {
        // Long-lived vendor chunks: bumping application code no longer
        // invalidates react / pdf.js / icon caches in the browser.
        manualChunks(id: string) {
          if (!id.includes("node_modules")) return undefined;
          // pdf.js stays inside the lazily imported viewer chunk on purpose:
          // extracting it makes the entry preload ~420 kB before first paint.
          if (id.includes("pdfjs-dist")) return undefined;
          if (id.includes("lucide-react")) return "icons";
          if (id.includes("react-dom") || /[\\/]react[\\/]/.test(id)) return "react";
          return undefined;
        },
      },
    },
  },
  server: {
    // Keep browser requests on the frontend origin during local development.
    proxy: { "/api": { target: "http://127.0.0.1:8000", changeOrigin: true } },
  },
  preview: {
    proxy: { "/api": { target: "http://127.0.0.1:8000", changeOrigin: true } },
  },
});