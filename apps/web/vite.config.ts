import { defineConfig } from "vite";
import manifest from "./package.json" with { type: "json" };

export default defineConfig({
  build: {
    lib: { entry: "src/mount.tsx", formats: ["es"], fileName: "web" },
    rollupOptions: {
      external: (id) =>
        Object.keys(manifest.dependencies).some(
          (dependency) => id === dependency || id.startsWith(`${dependency}/`),
        ),
    },
  },
});
