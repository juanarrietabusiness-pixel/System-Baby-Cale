// El examen de Caleb (docs/EXAMEN_CALEB.md): no es una prueba de `npm test`. Lo corre scripts/examen_caleb.sh, con un Odoo de
// verdad al lado y la IA de verdad, y tarda minutos.
import { defineConfig } from "vitest/config";
import { fileURLToPath } from "node:url";

export default defineConfig({
  resolve: {
    alias: {
      "cloudflare:workers": fileURLToPath(new URL("./test/helpers/cloudflare-workers.ts", import.meta.url)),
    },
  },
  test: {
    include: ["examen/**/*.examen.ts"],
    setupFiles: ["examen/reloj.ts"],
    environment: "node",
    testTimeout: 6 * 3600_000,
    hookTimeout: 600_000,
    fileParallelism: false,
  },
});
