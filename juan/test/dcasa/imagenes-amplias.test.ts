/**
 * Baby Caleb, opción A del dueño: la nota que recibe el modelo según lo que el lector entendió (publicación nuestra, caja de otra marca,
 * foto de un bebé). El modelo nunca recibe la imagen ni texto libre de ella. Clientes inventados.
 */
import { describe, expect, it } from "vitest";
import type { LecturaImagen } from "../../src/motor/vision";
import { crearMundo } from "../helpers/mundo";

const BYTES = new Uint8Array([0xff, 0xd8, 0xff, 0xe0, 1, 2, 3, 4, 5, 6, 7, 8]);
const imagen = { adjuntos: [{ tipo: "imagen" as const, mime: "image/jpeg", nombre: "captura.jpg", bytes: BYTES }] };
const L: LecturaImagen = { tipo: "otra", codigos: [], categoria: null, talla: null, parece_pago: false, parece_identidad: false, producto_bc: null, marca_otra: null };

async function vista(lectura: LecturaImagen) {
  const m = crearMundo({ mirarImagen: async () => lectura });
  const g = m.guion([{ texto: "Listo." }]);
  await m.conversar("mira esto", imagen);
  return { m, visto: g.prompts()[0], planos: JSON.stringify(g.doGenerateCalls.map((c) => c.prompt)) };
}

describe("lectura amplia: la nota para el modelo", () => {
  it("publicación nuestra: se habla de ese producto y se pregunta el peso si falta la talla", async () => {
    const { visto, planos } = await vista({ ...L, tipo: "publicacion", categoria: "panal", producto_bc: "nateen_pants" });
    expect(visto).toContain("pañal Nateen Pants");
    expect(visto).toContain("buscar_productos");
    expect(visto).toContain("NO lo repitas ni lo confirmes");
    expect(visto).toContain("pregúntale el peso del bebé");
    expect(planos).not.toMatch(/base64|data:image/);
  });

  it("caja de otra marca con talla: se pregunta el peso y se recomienda NUESTRA talla; la talla de la caja no es la nuestra", async () => {
    const { visto } = await vista({ ...L, tipo: "producto", categoria: "panal", marca_otra: "pampers", talla: "xl" });
    expect(visto).toContain("otra marca (Pampers)");
    expect(visto).toContain("talla XL");
    expect(visto).toContain("pregúntale el peso del bebé");
    expect(visto).toContain("nuestra talla");
    expect(visto).toContain("No hables mal de esa marca");
    expect(visto).not.toContain("Busca ese código");
  });

  it("foto de un bebé: cariño, sin opinar de salud, y se pregunta el peso; no se avisa a una vendedora ni se trata como comprobante", async () => {
    const { m, visto } = await vista({ ...L, tipo: "bebe" });
    expect(visto).toContain("foto de un bebé");
    expect(visto).toContain("sin opinar de su salud");
    expect(visto).toContain("peso del bebé");
    expect(visto).not.toContain("NO lo ves y no puedes describirlo");
    expect(m.odoo.de("etiquetar_conversacion")).toHaveLength(0);
    const adj = m.odoo.mensajes.find((x) => x.autor === "cliente")!.adjuntos![0];
    expect(adj.clase).toBe("otra"); // Odoo no conoce «bebe»
    expect(adj.sensible).toBeUndefined();
  });

  it("comprobante: sigue como siempre (nota del comprobante, sensible), aunque traiga producto o marca", async () => {
    const { m, visto } = await vista({ ...L, tipo: "comprobante", parece_pago: true, producto_bc: "velvee", marca_otra: "huggies" });
    expect(visto).not.toContain("Huggies");
    expect(visto).not.toContain("Velvee");
    const adj = m.odoo.mensajes.find((x) => x.autor === "cliente")!.adjuntos![0];
    expect(adj).toMatchObject({ clase: "comprobante", sensible: true });
  });

  it("identidad: sigue como siempre (sensible y sin datos para el modelo)", async () => {
    const { m, visto } = await vista({ ...L, tipo: "identidad", parece_identidad: true });
    expect(visto).toContain("NO lo ves y no puedes describirlo");
    expect(m.odoo.mensajes.find((x) => x.autor === "cliente")!.adjuntos![0]).toMatchObject({ clase: "identidad", sensible: true });
  });
});
