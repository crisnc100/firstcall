import { defineConfig } from "vite";

export default defineConfig({
  build: {
    outDir: "dist",
    emptyOutDir: true,
    rollupOptions: {
      input: { front: "index.html", app: "app.html", results: "results.html" },
    },
  },
});
