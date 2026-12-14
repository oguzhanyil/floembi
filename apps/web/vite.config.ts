import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

// Geliştirmede /api istekleri yerel floembi.app sunucusuna (python -m floem_bi.server) gider.
export default defineConfig({
  plugins: [react()],
  // Windows'ta paylaşılan paketler (packages/*) bağlantı üzerinden çözülünce React iki ayrı modül olarak
  // paketlenebiliyor; üretim derlemesi "Cannot read properties of null (reading 'useState')" ile boş açılıyordu.
  resolve: { dedupe: ["react", "react-dom"] },
  server: { port: 5299, proxy: { "/api": "http://127.0.0.1:8800" } },
  build: { license: { fileName: "THIRD-PARTY-LICENSES.md" }, outDir: "dist", emptyOutDir: true, chunkSizeWarningLimit: 2000 },
});
