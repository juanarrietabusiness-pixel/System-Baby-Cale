/**
 * `POST /odoo/revisar`: la guardia de salida sobre lo que escribe un agente de IA (o una persona) antes de que Odoo se lo mande a un cliente.
 * Sin IA, sin red y falla cerrado (docs/AGENTES_IA.md).
 */
import { describe, expect, it } from "vitest";
import { CONFIG_POR_DEFECTO, normalizarConfig, type Config } from "../src/config";
import { manejarRevisar, revisarTextoEscrito, validarRevisar, type PeticionRevisar } from "../src/odoo-panel-revisar";

const config = (extra: Record<string, unknown> = {}): Config => normalizarConfig({ ...CONFIG_POR_DEFECTO, ...extra });
const pedido = (texto: string, extra: Partial<PeticionRevisar> = {}): PeticionRevisar => ({ texto, canal: "whatsapp_qr", preciosOk: [], autor: "agente", ...extra });
const deps = (cfg: Config = config()) => ({ config: async () => cfg });
const post = (cuerpo: unknown) => new Request("https://juan.example/odoo/revisar", { method: "POST", headers: { "content-type": "application/json" }, body: typeof cuerpo === "string" ? cuerpo : JSON.stringify(cuerpo) });

describe("revisar un texto escrito a mano", () => {
  it("un texto limpio sale tal cual, sin nada quitado", () => {
    const r = revisarTextoEscrito(pedido("Con gusto le ayudo. En un momento le confirmo los detalles de su pedido."), config());
    expect(r.texto).toBe("Con gusto le ayudo. En un momento le confirmo los detalles de su pedido.");
    expect(r.quitado).toEqual([]);
  });

  it("una cifra de dinero que Odoo no declaró se quita; si Odoo la declaró, se queda", () => {
    const texto = "El total de su pedido es $45.50. Con gusto le ayudo con lo que necesite.";
    const sin = revisarTextoEscrito(pedido(texto), config());
    expect(sin.texto).not.toContain("45.50");
    expect(sin.texto).toContain("Con gusto le ayudo");
    expect(sin.quitado.join(" ")).toContain("45.50");
    expect(sin.avisos.join(" ")).toContain("cifra de dinero");
    const con = revisarTextoEscrito(pedido(texto, { preciosOk: [45.5] }), config());
    expect(con.texto).toContain("$45.50");
    expect(con.quitado).toEqual([]);
  });

  it("un agente nunca dice que es una persona; una persona del equipo sí puede", () => {
    const texto = "Soy una persona real. Con gusto le ayudo con su pedido de hoy.";
    expect(revisarTextoEscrito(pedido(texto), config()).texto).not.toMatch(/persona real/);
    expect(revisarTextoEscrito(pedido(texto, { autor: "persona" }), config()).texto).toContain("persona real");
  });

  it("solo el enlace de pago de Ajustes de Juan puede salir", () => {
    const ajeno = "Puede pagar aquí: https://link.yappy.com.pa/otro-comercio. Con gusto le ayudo con lo que necesite.";
    expect(revisarTextoEscrito(pedido(ajeno), config()).texto).not.toContain("yappy");
    const propio = config({ enlace_pago_yappy: "https://link.yappy.com.pa/stc/tienda" });
    const r = revisarTextoEscrito(pedido("Puede pagar aquí: https://link.yappy.com.pa/stc/tienda. Con gusto le ayudo."), propio);
    expect(r.texto).toContain("https://link.yappy.com.pa/stc/tienda");
  });

  it("si todo se quita, no queda nada que enviar y lo dice", () => {
    const r = revisarTextoEscrito(pedido("Cuesta $999.99."), config());
    expect(r.texto).toBe("");
    expect(r.avisos.join(" ")).toContain("No quedó nada que enviar");
  });
});

describe("validar el pedido", () => {
  it("rechaza lo que no sirve", () => {
    expect(validarRevisar({})).toBe("falta el texto que revisar");
    expect(validarRevisar({ texto: "x".repeat(5000) })).toMatch(/como máximo/);
    expect(validarRevisar({ texto: "Hola", canal: "fax" })).toBe("canal inválido");
    expect(validarRevisar({ texto: "Hola", precios_ok: "$10" })).toMatch(/lista de montos/);
    expect(validarRevisar({ texto: "Hola", autor: "jefe" })).toMatch(/autor/);
  });

  it("sin autor, lo más estricto: agente", () => {
    expect(validarRevisar({ texto: "Hola", precios_ok: ["$1,234.00", "N/A", 10] })).toEqual({ texto: "Hola", canal: null, preciosOk: [1234, 10], autor: "agente" });
  });
});

describe("POST /odoo/revisar", () => {
  it("contesta el texto limpio y lo que se quitó", async () => {
    const res = await manejarRevisar(post({ texto: "Le cuesta $12. Con gusto le ayudo con su pedido.", canal: "whatsapp_qr" }), deps());
    expect(res.status).toBe(200);
    const cuerpo = await res.json<any>();
    expect(cuerpo.ok).toBe(true);
    expect(cuerpo.texto).toBe("Con gusto le ayudo con su pedido.");
    expect(cuerpo.quitado).toEqual(["Le cuesta $12."]);
  });

  it("falla cerrado: un pedido que no sirve o un método equivocado nunca devuelve un texto bueno", async () => {
    for (const [req, status] of [
      [post("esto no es json"), 400],
      [post([1, 2]), 400],
      [post({ canal: "whatsapp_qr" }), 400],
      [new Request("https://juan.example/odoo/revisar"), 405],
    ] as const) {
      const res = await manejarRevisar(req, deps());
      expect(res.status).toBe(status);
      expect(await res.json<any>()).toMatchObject({ ok: false, causa: "no_se_pudo_revisar" });
    }
  });

  it("si la configuración no llega, no se revisa a ciegas: no se envía", async () => {
    const res = await manejarRevisar(post({ texto: "Hola" }), { config: async () => Promise.reject(new Error("sin red")) });
    expect(res.status).toBe(500);
    expect(await res.json<any>()).toMatchObject({ ok: false, causa: "no_se_pudo_revisar" });
  });
});
