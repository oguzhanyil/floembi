import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

// Derlenen dosyalar FloemSapAktarim.exe'ye gömülür ve yerel sayfa sunucusundan (127.0.0.1) açılır.
// Geliştirmede: `npm run build -w @floem/aktarim`, ardından `python -m floem_bi.packages.aktarim`.
export default defineConfig({
  base: "./",
  plugins: [react()],
  build: { license: { fileName: "THIRD-PARTY-LICENSES.md" }, outDir: "dist", emptyOutDir: true, chunkSizeWarningLimit: 1000 },
});
