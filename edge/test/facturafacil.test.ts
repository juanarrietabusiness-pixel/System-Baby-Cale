import { describe, expect, it } from "vitest";

import { SECRETOS_PARA_ARRANCAR, VARIABLES_DEL_CONTENEDOR, secretosFaltantes, variablesDelContenedor } from "../src/handler";

// Valores inventados para la prueba (no son de nadie).
const FACTURAFACIL = {
  FACTURAFACIL_COMPANY: "EMPRESA-DE-PRUEBA-NO-ES-REAL",
  FACTURAFACIL_API_KEY: "CLAVE-DE-PRUEBA-NO-ES-REAL",
  FACTURAFACIL_BRANCH: "SUCURSAL-DE-PRUEBA",
  FACTURAFACIL_URL: "https://qa-api.facturafacil.com.pa",
};
const SECRETOS = {
  ADMIN_PASSWORD: "clave-admin",
  R2_ENDPOINT: "https://cuenta.r2.cloudflarestorage.com",
  R2_BUCKET: "dcasa-respaldos",
  R2_ACCESS_KEY_ID: "id",
  R2_SECRET_ACCESS_KEY: "secreto",
  PGBACKREST_CIPHER_PASS: "cifrado",
};
const NOMBRES = Object.keys(FACTURAFACIL);

describe("credenciales de Factura Fácil (docs/FACTURA_ELECTRONICA.md)", () => {
  it("viajan al contenedor cuando existen; vacías o ausentes no se pasan", () => {
    for (const nombre of NOMBRES) expect(VARIABLES_DEL_CONTENEDOR).toContain(nombre);
    expect(variablesDelContenedor({ ...SECRETOS, ...FACTURAFACIL })).toMatchObject(FACTURAFACIL);
    for (const nombre of NOMBRES) {
      expect(variablesDelContenedor({ ...SECRETOS, ...FACTURAFACIL, [nombre]: "" })).not.toHaveProperty(nombre);
      expect(variablesDelContenedor(SECRETOS)).not.toHaveProperty(nombre);
    }
  });

  it("son opcionales: sin ellas el contenedor arranca igual", () => {
    for (const nombre of NOMBRES) expect(SECRETOS_PARA_ARRANCAR).not.toContain(nombre);
    expect(secretosFaltantes(SECRETOS)).toEqual([]);
  });
});
