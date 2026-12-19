/**
 * Una talla agotada no se ofrece (el dueño, 2026-12-17): la RN de cierre y la L de Pants, en 0, salieron ofrecidas en seis conversaciones
 * (428, 439, 442, 443, 444 y 448) porque Caleb contestó con la tabla de pesos del conocimiento, sin consultar nada en ese turno, y la
 * guardia no tenía con qué compararlas. Ahora el turno pide `tallas_de_hoy` antes de responder (la guardia y la nota del peso saben qué
 * hay) y una talla agotada nombrada como opción se frena aunque no diga «tenemos».
 *
 * Productos, cajas, precios y rangos de PRUEBA (con el formato de las fichas); ninguna clienta real.
 */
import { describe, expect, it } from "vitest";
import { notaDelPeso, notaDeTallasAgotadas } from "../../src/dcasa/peso";
import { analizar, repararConElCatalogo, type ContextoRevision } from "../../src/dcasa/salvaguardas";
import { nombraTalla, type CatalogoDelTurno } from "../../src/dcasa/tallas";
import { CatalogoVisto, encimaDe, tallasAgotadas } from "../../src/motor/catalogo";
import { crearMundo, type Mundo } from "../helpers/mundo";
import { DEF_TALLAS_DE_HOY } from "../helpers/odooFalso";

const CIERRE = {
  codigo: "CIERRE-PRUEBA",
  nombre: "Pañales Cierre de Prueba",
  precio: 44,
  precio_texto: "desde $44.00",
  variantes: [
    { opcion: "RN", precio: 48, precio_texto: "$48.00", disponibilidad: "agotado", presentacion: "Pañal Cierre Talla RN — caja de 150 (4–10 lbs / 2–4.5 kg)" },
    { opcion: "S", precio: 48, precio_texto: "$48.00", disponibilidad: "pocas", presentacion: "Pañal Cierre Talla S — caja de 150 (6–13 lbs / 3–6 kg)" },
    { opcion: "M", precio: 46, precio_texto: "$46.00", disponibilidad: "pocas", presentacion: "Pañal Cierre Talla M — caja de 140 (12–22 lbs / 5.5–10 kg)" },
    { opcion: "XL", precio: 44, precio_texto: "$44.00", disponibilidad: "disponible", presentacion: "Pañal Cierre Talla XL — caja de 110 (26–55 lbs / 12–25 kg)" },
  ],
};

const PANTS = {
  codigo: "PANTS-PRUEBA",
  nombre: "Pañales Pants de Prueba",
  precio: 45,
  precio_texto: "$45.00",
  variantes: [
    { opcion: "L", precio: 45, precio_texto: "$45.00", disponibilidad: "agotado", presentacion: "Pañal Pants Talla L — caja de 120 (19–31 lbs / 9–14 kg)" },
    { opcion: "XL", precio: 45, precio_texto: "$45.00", disponibilidad: "pocas", presentacion: "Pañal Pants Talla XL — caja de 108 (26–44 lbs / 12–20 kg)" },
  ],
};

/** Lo que devuelve Odoo (`juan_tallas_de_hoy`). */
const TALLAS_DE_HOY = {
  productos: [CIERRE, PANTS],
  agotadas: ["Pañales Cierre de Prueba talla RN", "Pañales Pants de Prueba talla L"],
  nota: "Una talla «agotado» no se ofrece.",
};

function deHoy(): CatalogoDelTurno {
  const c = new CatalogoVisto();
  c.anotar("tallas_de_hoy", TALLAS_DE_HOY);
  return c.vista();
}

const ctx = (catalogo: CatalogoDelTurno = deHoy()): ContextoRevision => ({
  preciosProducto: new Set<number>(),
  cifrasConocidas: new Set([44, 45, 46, 48, 150, 140, 110, 120, 108]),
  catalogo,
});

const graves = (texto: string, c: ContextoRevision = ctx()) => analizar(texto, c).graves;
const tipos = (texto: string, c: ContextoRevision = ctx()) => graves(texto, c).map((g) => g.tipo);

describe("la guardia: una talla agotada solo se nombra para decir que se agotó", () => {
  it("conversaciones 439 y 443: «le recomiendo los Pants talla L» (agotada) se frena, aunque no diga «tenemos»", () => {
    const g = graves("Para su bebé le recomiendo los Pañales Pants de Prueba talla L.");
    expect(g.map((x) => x.tipo)).toEqual(["talla_agotada"]);
    expect(g[0].hecho).toBe("La talla L de Pañales Pants de Prueba está agotada por ahora.");
  });

  it("conversación 448: en una lista de tallas tampoco va", () => {
    expect(tipos("Tenemos los Pañales Cierre de Prueba en RN, S y M.")).toEqual(["talla_agotada"]);
    expect(tipos("Los Pañales Cierre de Prueba vienen en S, M y XL.")).toEqual([]);
  });

  it("decir que se agotó pasa, con cualquier forma de decirlo", () => {
    expect(tipos("La talla RN de los Pañales Cierre de Prueba se nos agotó; la S sí la tenemos.")).toEqual([]);
    expect(tipos("Los Pañales Pants de Prueba talla L están agotados por ahora.")).toEqual([]);
    expect(tipos("La L de los Pañales Pants de Prueba no la tenemos hoy.")).toEqual([]);
  });

  it("«recién nacido» es la edad del bebé, no la talla RN", () => {
    expect(tipos("Para un recién nacido le recomiendo los Pañales Cierre de Prueba talla S.")).toEqual([]);
    expect(nombraTalla("para un recién nacido", "RN")).toBe(true);
    expect(nombraTalla("para un recién nacido", "RN", false)).toBe(false);
  });

  it("la talla sola, sin el producto: se frena si está agotada en TODOS los que la tienen", () => {
    expect(tipos("Para ese peso le recomiendo la talla L.")).toEqual(["talla_agotada"]);
    expect(tipos("Para ese peso le recomiendo la talla RN.")).toEqual(["talla_agotada"]);
    // La XL hay en los dos; si en alguno la L sí hay, no se sabe de cuál habla: pasa.
    expect(tipos("Para ese peso le recomiendo la talla XL.")).toEqual([]);
    const conOtraL = new CatalogoVisto();
    conOtraL.anotar("tallas_de_hoy", { productos: [CIERRE, PANTS, { codigo: "BRISA", nombre: "Pañales Brisa de Prueba", variantes: [{ opcion: "G", disponibilidad: "disponible" }] }] });
    expect(tipos("Para ese peso le recomiendo la talla L.", ctx(conOtraL.vista()))).toEqual([]);
  });

  it("si el modelo insiste, sale el dato del catálogo en lugar de la oración", () => {
    expect(repararConElCatalogo("Le recomiendo los Pañales Pants de Prueba talla L.", ctx())).toBe("La talla L de Pañales Pants de Prueba está agotada por ahora.");
  });

  it("sin el catálogo de hoy (un Odoo de antes), como antes", () => {
    expect(tipos("Para su bebé le recomiendo los Pañales Pants de Prueba talla L.", ctx({ productos: [], kits: [], cuentas: [] }))).toEqual([]);
  });
});

describe("el catálogo de hoy", () => {
  it("tallas_de_hoy se anota como buscar_productos, pero no va a la memoria de la conversación", () => {
    const c = new CatalogoVisto();
    c.anotar("tallas_de_hoy", TALLAS_DE_HOY);
    expect(c.vista().productos.map((p) => p.nombre)).toEqual(["Pañales Cierre de Prueba", "Pañales Pants de Prueba"]);
    expect(c.vistaParaLaMemoria().productos).toEqual([]);
    // Lo que el modelo sí consultó de un producto queda en la memoria.
    c.anotar("ver_producto", { producto: PANTS });
    expect(c.vistaParaLaMemoria().productos.map((p) => p.nombre)).toEqual(["Pañales Pants de Prueba"]);
  });

  it("lo consultado en el turno va encima de lo de hoy, y lo de hoy encima de la memoria", () => {
    const viejo = new CatalogoVisto();
    viejo.anotar("ver_producto", { producto: { ...PANTS, variantes: PANTS.variantes.map((v) => ({ ...v, disponibilidad: "disponible" })) } });
    const junto = encimaDe(viejo.vista(), deHoy());
    expect(junto.productos.find((p) => p.codigo === "PANTS-PRUEBA")!.tallas[0].disponibilidad).toBe("agotado");
    expect(tallasAgotadas(junto)).toEqual(["Pañales Cierre de Prueba talla RN", "Pañales Pants de Prueba talla L"]);
  });

  it("la nota de las agotadas y la del peso", () => {
    expect(notaDeTallasAgotadas([])).toBe("");
    const nota = notaDeTallasAgotadas(tallasAgotadas(deHoy()));
    expect(nota).toContain("Pañales Pants de Prueba talla L");
    expect(nota).toContain("le sirve por su peso");
    // 28 lb: la L de Pants le serviría pero está agotada; la XL de cierre y la de Pants sí hay.
    const peso = notaDelPeso([{ lb: 28, kg: 12.7, unidad: "lb" }], deHoy());
    expect(peso).toContain("le sirven SOLO: Pañales Cierre de Prueba talla XL");
    expect(peso).toContain("AGOTADAS hoy: Pañales Pants de Prueba talla L (19–31 lb / 9–14 kg)");
    // 8 lb: la RN está agotada y la S le sirve.
    expect(notaDelPeso([{ lb: 8, kg: 3.6, unidad: "lb" }], deHoy())).toContain("AGOTADAS hoy: Pañales Cierre de Prueba talla RN");
    // 24 lb: solo la L (agotada) le sirve: se le dice que se agotó.
    expect(notaDelPeso([{ lb: 24, kg: 10.9, unidad: "lb" }], deHoy())).toContain("Ninguna talla que haya hoy cubre ese peso");
  });
});

function mundo(): Mundo {
  const m = crearMundo();
  m.odoo.defs = [...m.odoo.defs, DEF_TALLAS_DE_HOY];
  m.odoo.manejadores.tallas_de_hoy = () => TALLAS_DE_HOY;
  return m;
}

const sistemas = (m: Mundo, i: number) =>
  JSON.stringify((m.modelo.doGenerateCalls[i].prompt as { role: string; content: unknown }[]).filter((p) => p.role === "system").map((p) => p.content));

describe("el turno, de punta a punta", () => {
  it("antes: sin consultar nada, ofrecía la L agotada y salía; ahora la guardia la frena y se le pide reescribir", async () => {
    const m = mundo();
    m.guion([{ texto: "Para 28 libras le recomiendo los Pañales Pants de Prueba talla L." }, { texto: "La talla L de los Pañales Pants de Prueba se agotó; para 28 libras le sirve la talla XL." }]);
    await m.conversar("mi bebé pesa 28 libras, ¿qué pañal me recomienda?");
    const texto = m.canal.textos.join("\n");
    expect(texto).not.toContain("le recomiendo los Pañales Pants de Prueba talla L");
    expect(texto).toContain("se agotó");
    // La primera pasada ya tenía la nota de las agotadas; la segunda, la corrección.
    expect(sistemas(m, 0)).toContain("<tallas_agotadas>");
    expect(sistemas(m, 0)).toContain("AGOTADAS hoy: Pañales Pants de Prueba talla L");
    expect(sistemas(m, 1)).toContain("talla que hoy está agotada");
  });

  it("se pide una sola vez por minuto (la caché de la conversación)", async () => {
    const m = mundo();
    m.guion([{ texto: "Con gusto." }]);
    await m.conversar("hola");
    await m.conversar("¿qué tallas tienen?");
    expect(m.odoo.llamadas.filter((l) => l.nombre === "tallas_de_hoy")).toHaveLength(1);
  });

  it("un Odoo de antes (sin la herramienta) no la pide y todo sigue igual", async () => {
    const m = crearMundo();
    m.guion([{ texto: "Con gusto." }]);
    await m.conversar("hola");
    expect(m.odoo.llamadas.some((l) => l.nombre === "tallas_de_hoy")).toBe(false);
    expect(sistemas(m, 0)).not.toContain("<tallas_agotadas>");
  });

  it("si Odoo falla al darlas, el turno sigue sin la nota", async () => {
    const m = mundo();
    m.odoo.manejadores.tallas_de_hoy = () => {
      throw new Error("se cayó");
    };
    m.guion([{ texto: "Con gusto." }]);
    await m.conversar("hola");
    expect(m.canal.textos.join("\n")).toContain("Con gusto.");
    expect(sistemas(m, 0)).not.toContain("<tallas_agotadas>");
  });
});
