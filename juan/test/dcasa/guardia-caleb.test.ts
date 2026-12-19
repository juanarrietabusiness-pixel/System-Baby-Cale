/**
 * Las nueve fallas reales de Caleb revisadas el 2026-12-17, de punta a punta por el motor. Cada prueba manda la respuesta MALA tal como
 * salió («antes») y comprueba lo que la clienta recibe ahora («después»). Los productos, las marcas, los precios, las cajas y los rangos
 * de peso son de PRUEBA (con el mismo formato que el catálogo real); ninguna clienta real.
 */
import { describe, expect, it } from "vitest";
import { crearMundo, type Mundo } from "../helpers/mundo";

/** Un pañal por tallas con el formato de las fichas: caja y rango de peso en la presentación de cada talla. */
const NUBE = {
  codigo: "NUBE-PRUEBA",
  nombre: "Pañales Nube de Prueba",
  precio: 44,
  precio_texto: "desde $44.00",
  mas_itbms: false,
  disponibilidad: "disponible",
  precio_varia_por_talla: true,
  variantes: [
    { opcion: "RN", precio: 48, precio_texto: "$48.00", disponibilidad: "disponible", presentacion: "Pañal Nube Talla RN — caja de 150 (4–10 lbs / 2–4.5 kg)" },
    { opcion: "S", precio: 48, precio_texto: "$48.00", disponibilidad: "disponible", presentacion: "Pañal Nube Talla S — caja de 150 (6–13 lbs / 3–6 kg)" },
    { opcion: "M", precio: 46, precio_texto: "$46.00", disponibilidad: "disponible", presentacion: "Pañal Nube Talla M — caja de 140 (12–22 lbs / 5.5–10 kg)" },
    { opcion: "XL", precio: 44, precio_texto: "$44.00", disponibilidad: "disponible", presentacion: "Pañal Nube Talla XL — caja de 110 (26–55 lbs / 12–25 kg)" },
  ],
};

/** Otro con las tallas en letras de la ficha («P (S)», «G»): la G es más barata que la P. */
const BRISA = {
  codigo: "BRISA-PRUEBA",
  nombre: "Pañales Brisa de Prueba",
  precio: 34,
  precio_texto: "desde $34.00",
  mas_itbms: false,
  disponibilidad: "disponible",
  precio_varia_por_talla: true,
  variantes: [
    { opcion: "P (S)", precio: 36, precio_texto: "$36.00", disponibilidad: "disponible", presentacion: "Pañal Brisa Talla P (S): (7.5 - 13 lb) (3.5 - 6 kg) 150 pañales" },
    { opcion: "M", precio: 36, precio_texto: "$36.00", disponibilidad: "disponible", presentacion: "Pañal Brisa Talla M: (13 - 22 lb) (6 - 10 kg) 132 pañales" },
    { opcion: "G", precio: 34, precio_texto: "$34.00", disponibilidad: "disponible", presentacion: "Pañal Brisa Talla G: (20 - 31 lb) (9 - 14 kg) 126 pañales" },
  ],
};

const buscarNube = { llamadas: [{ nombre: "buscar_productos", args: { consulta: "pañales nube" } }] };
const buscarBrisa = { llamadas: [{ nombre: "buscar_productos", args: { consulta: "pañales brisa" } }] };

/** Conocimiento «siempre a la vista» de prueba (Ajustes de Caleb → `conocimiento_fijo`). */
const CONOCIMIENTO = [
  { id: 44, titulo: "Descuentos", contenido: "Por la compra de 3 cajas o más, 5% de descuento en el total. No hay otros descuentos." },
  { id: 60, titulo: "Marcas que vendemos", contenido: "Vendemos pañales Nube y toallitas Lirio Baby. Lirio Baby es una marca, no el nombre de una persona." },
];

function mundo(config: Record<string, unknown> = {}): Mundo {
  const m = crearMundo({ config });
  m.odoo.manejadores.buscar_productos = (a) => ({ productos: /brisa/i.test(String(a.consulta ?? "")) ? [BRISA] : [NUBE] });
  // El seguimiento le vuelve a pedir a Odoo lo de hoy de lo que se habló (2026-12-17, conversaciones 158 y 180).
  m.odoo.manejadores.ver_producto = (a) => {
    const p = [NUBE, BRISA].find((x) => x.codigo === String(a.codigo));
    if (!p) throw new Error("producto no encontrado");
    return { producto: p };
  };
  return m;
}

const texto = (m: Mundo) => m.canal.textos.join("\n");

const sistemas = (m: Mundo, i: number) =>
  (m.modelo.doGenerateCalls[i].prompt as { role: string; content: unknown; providerOptions?: unknown }[]).filter((p) => p.role === "system");

const seguimiento = (m: Mundo, ultimo: number, numero: 1 | 2 = 1) =>
  m.motor.seguimiento({ conversacion_id: 12, numero, contexto: { interes: "pañales", ultimo_mensaje_ts: new Date(ultimo).toISOString() } });

describe("1 · conversación 396: el «Recién Nacido» a B/. 7.95 y «paquete de 40»", () => {
  it("antes salía; ahora no sale y en su lugar va lo que dice el catálogo de la RN", async () => {
    const m = mundo();
    const malo = "El pañal Recién Nacido de Pañales Nube de Prueba está a B/. 7.95, paquete de 40.";
    m.guion([buscarNube, { texto: malo }, { texto: malo }]);
    await m.conversar("cuánto cuesta el pañal recién nacido nube?");
    expect(texto(m)).not.toContain("7.95");
    expect(texto(m)).not.toContain("paquete de 40");
    expect(texto(m)).toContain("La talla RN de Pañales Nube de Prueba: caja de 150, a $48.00.");
  });
});

describe("2 · conversación 420: «el XL trae 20 pañales por bolsa… 1 bolsa por pack»", () => {
  it("lo que trae la caja solo sale de la ficha de esa talla", async () => {
    const m = mundo();
    const malo = "La talla XL de Pañales Nube de Prueba trae 20 pañales por bolsa, 1 bolsa por pack.";
    m.guion([buscarNube, { texto: malo }, { texto: malo }]);
    await m.conversar("cuántos pañales trae la XL nube?");
    expect(texto(m)).not.toContain("20 pañales");
    expect(texto(m)).toContain("La talla XL de Pañales Nube de Prueba: caja de 110, a $44.00.");
  });

  it("si el modelo se corrige con la nota, sale su respuesta corregida", async () => {
    const m = mundo();
    const g = m.guion([
      buscarNube,
      { texto: "La talla XL de Pañales Nube de Prueba trae 20 pañales por bolsa, 1 bolsa por pack." },
      { texto: "La talla XL de Pañales Nube de Prueba viene en caja de 110, a $44.00." },
    ]);
    await m.conversar("cuántos pañales trae la XL nube?");
    expect(g.prompts()[2]).toContain("<correccion>");
    expect(texto(m)).toContain("viene en caja de 110, a $44.00");
  });
});

describe("3 · conversación 423: «XL con 140 pañales» (la caja de la M) y el descuento mandado al equipo", () => {
  it("la caja de otra talla no sale (también nombrando la talla sola)", async () => {
    const m = mundo();
    const malo = "La XL viene con 140 pañales.";
    m.guion([buscarNube, { texto: malo }, { texto: malo }]);
    await m.conversar("y la XL cuántos trae?");
    expect(texto(m)).not.toContain("140 pañales");
  });

  it("el descuento: la entrada de descuentos va siempre a la vista, en la parte del prompt que se cachea", async () => {
    const m = mundo({ conocimiento_fijo: CONOCIMIENTO });
    m.guion([{ texto: "Por la compra de 3 cajas o más tiene 5% de descuento en el total." }]);
    await m.conversar("hay descuento si compro varias cajas?");
    const [estable, dinamico] = sistemas(m, 0);
    expect(estable.providerOptions).toEqual({ anthropic: { cacheControl: { type: "ephemeral" } } });
    expect(String(estable.content)).toContain("<conocimiento_de_la_tienda>");
    expect(String(estable.content)).toContain("[#44] Descuentos\nPor la compra de 3 cajas o más, 5% de descuento en el total.");
    expect(String(dinamico.content)).not.toContain("<conocimiento_de_la_tienda>");
    // La regla 3 ya no lo manda al equipo si el conocimiento contesta.
    expect(String(estable.content)).toContain("si ya contesta, no digas que el equipo se lo confirma");
    // Y lo que dice el conocimiento sale tal cual (sus cifras lo respaldan como si lo hubiera traído buscar_conocimiento).
    expect(texto(m)).toContain("tiene 5% de descuento en el total");
  });

  it("un descuento que el conocimiento no trae no sale", async () => {
    const m = mundo({ conocimiento_fijo: CONOCIMIENTO });
    const malo = "Por la compra de 3 cajas o más tiene 15% de descuento.";
    m.guion([{ texto: `Con gusto. ${malo}` }, { texto: `Con gusto. ${malo}` }]);
    await m.conversar("hay descuento si compro varias cajas?");
    expect(texto(m)).not.toContain("15%");
  });
});

describe("4 · conversación 424: «la P a $34» (el precio de la G), sin consultar el catálogo en ese turno", () => {
  it("antes la cifra vieja del bot lo respaldaba; ahora la memoria del catálogo dice que la P es $36", async () => {
    const m = mundo();
    m.guion([buscarBrisa, { texto: "La talla G de Pañales Brisa de Prueba está a $34.00." }]);
    await m.conversar("precio de la G brisa?");
    expect(texto(m)).toContain("está a $34.00");
    const malo = "La talla P de Pañales Brisa de Prueba está a $34.00.";
    m.guion([{ texto: malo }, { texto: malo }]); // sin herramientas: el $34 solo estaba en un mensaje viejo del bot
    await m.conversar("y la P?");
    const ultimo = m.canal.textos.at(-1)!;
    expect(ultimo).not.toContain("$34.00");
    expect(ultimo).toContain("La talla P (S) de Pañales Brisa de Prueba: 150 pañales, a $36.00.");
  });

  it("un precio que dijo una persona del equipo sí lo sigue respaldando", async () => {
    const m = mundo();
    m.guion([buscarBrisa, { texto: "La talla G de Pañales Brisa de Prueba está a $34.00." }]);
    await m.conversar("precio de la G brisa?");
    await m.motor.enviarVendedora({ texto: "Esta semana la caja de pañales Brisa G le queda en $30.00." });
    await m.motor.fijarEstado({ estado: "bot" });
    m.guion([{ texto: "Sí, como le dijo el equipo, esta semana le queda en $30.00." }]);
    await m.conversar("entonces a $30?");
    expect(m.canal.textos.at(-1)).toContain("le queda en $30.00");
  });

  it("la memoria del catálogo no pasa de su plazo: tres días después ya no respalda nada", async () => {
    const m = mundo();
    m.guion([buscarBrisa, { texto: "La talla P de Pañales Brisa de Prueba está a $36.00." }]);
    await m.conversar("precio de la P brisa?");
    await m.pasar(73 * 3600_000);
    const malo = "La talla P de Pañales Brisa de Prueba está a $36.00.";
    m.guion([{ texto: malo }, { texto: malo }]);
    await m.conversar("sigue a ese precio?");
    expect(m.canal.textos.at(-1)).not.toContain("$36.00");
  });
});

describe("5 · conversación 402: «tiene 3 meses» → la talla S «para esa edad»", () => {
  it("no recomienda por la edad: pide el peso", async () => {
    const m = mundo();
    const malo = "Para esa edad le sirve la talla S de Pañales Nube de Prueba.";
    m.guion([buscarNube, { texto: malo }, { texto: malo }]);
    await m.conversar("mi bebé tiene 3 meses, qué talla le compro?");
    expect(texto(m)).not.toContain("Para esa edad");
    expect(texto(m)).toContain("Para recomendarle la talla correcta, ¿cuánto pesa su bebé?");
    // El modelo ya lo sabía en la parte del turno: con la edad sola, se pregunta el peso.
    expect(String(sistemas(m, 0)[1].content)).toContain("<peso_del_bebe>");
    expect(String(sistemas(m, 0)[1].content)).toMatch(/3 meses/);
  });

  it("sin peso tampoco recomienda una talla; si la clienta ya dijo la talla, sí se habla de ella", async () => {
    const m = mundo();
    const malo = "Le recomiendo la talla M de Pañales Nube de Prueba.";
    m.guion([buscarNube, { texto: malo }, { texto: malo }]);
    await m.conversar("qué pañal nube me recomiendas?");
    expect(texto(m)).not.toContain("Le recomiendo la talla M");
    const m2 = mundo();
    m2.guion([buscarNube, { texto: "La talla M de Pañales Nube de Prueba le queda en caja de 140, a $46.00." }]);
    await m2.conversar("quiero la talla M de los nube");
    expect(texto(m2)).toContain("caja de 140, a $46.00");
  });
});

describe("6 · las libras leídas como kilos («16 libras»)", () => {
  it("el peso llega al modelo en libras y en kilos, y una talla que no es para ese peso no sale", async () => {
    const m = mundo();
    const malo = "Para 16 kilos le sirve la talla XL de Pañales Nube de Prueba.";
    m.guion([buscarNube, { texto: malo }, { texto: malo }]);
    await m.conversar("mi bebé pesa 16 libras, qué talla de nube le sirve?");
    expect(String(sistemas(m, 0)[1].content)).toContain("16 lb (7.3 kg)");
    expect(texto(m)).not.toContain("talla XL");
    expect(texto(m)).toContain("Para 16 lb (7.3 kg) le sirve la talla M de Pañales Nube de Prueba (12–22 lb / 5.5–10 kg).");
  });

  it("la talla que sí es para su peso sale tal cual", async () => {
    const m = mundo();
    m.guion([buscarNube, { texto: "Para 16 libras le sirve la talla M de Pañales Nube de Prueba, caja de 140, a $46.00." }]);
    await m.conversar("mi bebé pesa 16 libras, qué talla de nube le sirve?");
    expect(texto(m)).toContain("le sirve la talla M de Pañales Nube de Prueba, caja de 140, a $46.00");
  });

  it("si la clienta pidió una talla que no es la de su peso, se le dice una vez y después se respeta (conversación 429)", async () => {
    const m = mundo();
    const sinAvisar = "La talla XL de Pañales Nube de Prueba le queda en caja de 110, a $44.00.";
    m.guion([buscarNube, { texto: sinAvisar }, { texto: sinAvisar }]);
    await m.conversar("pesa 16 libras pero quiero la talla XL de nube para después");
    expect(texto(m)).not.toContain("le queda en caja de 110");
    expect(texto(m)).toContain("la talla XL de Pañales Nube de Prueba (26–55 lb / 12–25 kg) le quedaría grande. Por su peso le sirve la talla M de Pañales Nube de Prueba (12–22 lb / 5.5–10 kg).");
    // Ya se le dijo: si la quiere igual, se le da su dato.
    m.guion([buscarNube, { texto: sinAvisar }]);
    await m.conversar("sí, pesa 16 libras, la quiero igual para cuando crezca");
    expect(m.canal.textos.at(-1)).toContain("le queda en caja de 110, a $44.00");
  });

  it("el peso guardado vence: un mes después ya no frena ni decide la talla (hay que volver a preguntarlo)", async () => {
    const m = mundo();
    m.guion([buscarNube, { texto: "Para 16 libras le sirve la talla M de Pañales Nube de Prueba." }]);
    await m.conversar("mi bebé pesa 16 libras, qué talla de nube le sirve?");
    await m.pasar(31 * 24 * 3600_000);
    const malo = "Le recomiendo la talla XL de Pañales Nube de Prueba.";
    const g = m.guion([buscarNube, { texto: malo }, { texto: malo }]);
    await m.conversar("y ahora qué talla le compro?");
    expect(g.prompts()[0]).not.toContain("16 lb (7.3 kg)");
    expect(m.canal.textos.at(-1)).toContain("¿cuánto pesa su bebé?");
  });

  it("un número solo es peso si contesta a «¿cuánto pesa?» (y en libras)", async () => {
    const m = mundo();
    m.guion([{ texto: "Con gusto. ¿Cuánto pesa su bebé?" }]);
    await m.conversar("qué talla de nube le sirve?");
    m.guion([buscarNube, { texto: "Para 16 libras le sirve la talla M de Pañales Nube de Prueba." }]);
    await m.conversar("16");
    expect(String(sistemas(m, 0)[1].content)).toContain("16 lb (7.3 kg)");
  });
});

describe("10 · conversación 429: «76.60» libras y la clienta había pedido la «XG»", () => {
  /** Con la XXL de las fichas reales: «+55 lbs». */
  const CON_XXL = {
    ...NUBE,
    variantes: [
      ...NUBE.variantes,
      { opcion: "XXL", precio: 44, precio_texto: "$44.00", disponibilidad: "disponible", presentacion: "Pañal Nube Talla XXL — caja de 110 (+55 lbs / +25 kg)" },
    ],
  };
  const conXxl = () => {
    const m = mundo();
    m.odoo.manejadores.buscar_productos = () => ({ productos: [CON_XXL] });
    return m;
  };

  it("antes ofreció la XL (26–55 lb) junto a la XXL; ahora se le dice una vez que la XL le queda pequeña y cuál le sirve", async () => {
    const m = conXxl();
    m.guion([{ texto: "Con gusto. ¿Cuánto pesa su bebé? Un peso aproximado en libras me sirve." }]);
    await m.conversar("Talla xg de nube");
    const malo =
      "Con 76.6 libras, su bebé está en el rango de la talla XL de Pañales Nube de Prueba (26 a 55 lb, caja de 110, $44.00) o la talla XXL (caja de 110, $44.00). ¿Cuál de estas dos le interesa?";
    m.guion([buscarNube, { texto: malo }, { texto: malo }]);
    await m.conversar("76.60");
    const salio = m.canal.textos.at(-1)!;
    expect(salio).not.toContain("¿Cuál de estas dos le interesa?");
    expect(salio).toContain("la talla XL de Pañales Nube de Prueba (26–55 lb / 12–25 kg) le quedaría pequeña");
    expect(salio).toContain("le sirve la talla XXL de Pañales Nube de Prueba (más de 55 lb / más de 25 kg)");
  });

  it("sin haber pedido la XG, ofrecer la XL «en el rango» junto a la XXL tampoco pasa: solo la de su peso", async () => {
    const m = conXxl();
    m.guion([{ texto: "Con gusto. ¿Cuánto pesa su bebé?" }]);
    await m.conversar("qué talla de nube me sirve?");
    const malo = "Con 76.6 libras, su bebé está en el rango de la talla XL o la talla XXL de Pañales Nube de Prueba.";
    m.guion([buscarNube, { texto: malo }, { texto: malo }]);
    await m.conversar("76.60");
    const salio = m.canal.textos.at(-1)!;
    expect(salio).not.toContain("rango de la talla XL");
    expect(salio).toContain("Para 76.6 lb (34.7 kg) le sirve la talla XXL de Pañales Nube de Prueba (más de 55 lb / más de 25 kg).");
  });

  it("la que sí es de su peso sale tal cual", async () => {
    const m = conXxl();
    m.guion([{ texto: "Con gusto. ¿Cuánto pesa su bebé?" }]);
    await m.conversar("qué talla de nube me sirve?");
    m.guion([buscarNube, { texto: "Con 76.6 libras le sirve la talla XXL de Pañales Nube de Prueba, caja de 110, a $44.00." }]);
    await m.conversar("76.60");
    expect(m.canal.textos.at(-1)).toContain("le sirve la talla XXL de Pañales Nube de Prueba, caja de 110, a $44.00");
  });
});

describe("7 · conversación 154: el seguimiento con «60 pañales por paquete» y otra talla para el mismo peso", () => {
  async function conPesoYTalla() {
    const m = mundo();
    m.guion([buscarNube, { texto: "Para 8 libras le sirve la talla S de Pañales Nube de Prueba, caja de 150, a $48.00." }]);
    await m.conversar("mi bebé pesa 8 libras, qué talla de nube le sirve?");
    expect(texto(m)).toContain("le sirve la talla S");
    const ultimo = m.ahora();
    await m.pasar(5 * 3600_000);
    return { m, ultimo };
  }

  it("lo que trae la caja en el seguimiento solo sale del catálogo visto (si no, no sale nada)", async () => {
    const { m, ultimo } = await conPesoYTalla();
    const antes = m.canal.textos.length;
    const g = m.guion([{ texto: "Hola, ¿pudo ver los pañales? La talla S trae 60 pañales por paquete." }]);
    const r = await seguimiento(m, ultimo);
    expect(r).toMatchObject({ ok: true, resultado: "descartado", motivo: expect.stringMatching(/no pasó la revisión/) });
    expect(m.canal.textos).toHaveLength(antes);
    // El seguimiento recibió lo de hoy de lo que se habló (se lo volvió a pedir a Odoo) y el peso (no tiene herramientas).
    expect(m.odoo.llamadas.filter((l) => l.nombre === "ver_producto").map((l) => l.args)).toEqual([{ codigo: "NUBE-PRUEBA" }]);
    const visto = g.prompts()[0];
    expect(visto).toContain("Lo que hay HOY de lo que se habló");
    expect(visto).toContain("caja de 150");
    expect(visto).toContain("8 lb (3.6 kg)");
  });

  it("no cambia la talla ya recomendada para el mismo peso (si lo intenta, no sale nada)", async () => {
    const { m, ultimo } = await conPesoYTalla();
    const antes = m.canal.textos.length;
    m.guion([{ texto: "Hola, ¿pudo ver los pañales? Para su bebé de 8 libras la talla RN es ideal." }]);
    expect(await seguimiento(m, ultimo)).toMatchObject({ resultado: "descartado" });
    expect(m.canal.textos).toHaveLength(antes);
  });

  it("la talla y la caja correctas sí salen en el seguimiento", async () => {
    const { m, ultimo } = await conPesoYTalla();
    m.guion([{ texto: "Hola, ¿pudo ver los pañales? La talla S viene en caja de 150." }]);
    await seguimiento(m, ultimo);
    expect(m.canal.textos.at(-1)).toBe("Buenas tardes, ¿pudo ver los pañales? La talla S viene en caja de 150.");
  });
});

describe("8 · conversación 125: un mensaje que empezaba con «[Vendedora] …»", () => {
  it("la marca entre corchetes no sale y lo del equipo llega al modelo como nota del sistema", async () => {
    const m = mundo();
    m.guion([{ texto: "Hola, con gusto." }]);
    await m.conversar("hola");
    await m.motor.enviarVendedora({ texto: "Ya le separamos la caja." });
    await m.motor.fijarEstado({ estado: "bot" });
    const g = m.guion([{ texto: "[Vendedora] Su caja ya está separada. ¿Le ayudo con algo más?" }]);
    await m.conversar("gracias");
    expect(m.canal.textos.at(-1)).toBe("Su caja ya está separada. ¿Le ayudo con algo más?");
    expect(g.prompts()[0]).toContain("[Sistema: una persona del equipo le escribió esto al cliente");
    expect(g.prompts()[0]).not.toContain("[Vendedora]");
  });
});

describe("9 · conversación 415: «usan Lirio Baby» (una marca que se vende) y el bot la llamó «Lirio»", () => {
  it("la entrada de las marcas va siempre a la vista (en la parte que se cachea) y dice que es una marca", async () => {
    const m = mundo({ conocimiento_fijo: CONOCIMIENTO });
    m.guion([{ texto: "Sí, las toallitas Lirio Baby las vendemos." }]);
    await m.conversar("nosotros usamos Lirio Baby");
    const estable = String(sistemas(m, 0)[0].content);
    expect(estable).toContain("[#60] Marcas que vendemos");
    expect(estable).toContain("Lirio Baby es una marca, no el nombre de una persona.");
    expect(texto(m)).toContain("las vendemos");
  });

  it("en el seguimiento, una marca que la tienda vende se puede nombrar y una que no vende, no", async () => {
    const m = mundo({ conocimiento_fijo: CONOCIMIENTO });
    m.guion([{ texto: "Con gusto le ayudo con las toallitas." }]);
    await m.conversar("usamos Lirio Baby y antes usábamos Marcalejana");
    const ultimo = m.ahora();
    await m.pasar(5 * 3600_000);
    // Con una marca que no vende, no sale nada (2026-12-17: un seguimiento con una frase quitada salía a medias).
    const antes = m.canal.textos.length;
    m.guion([{ texto: "Hola, ¿pudo ver las toallitas Lirio Baby? Si extraña las Marcalejana, aquí estamos." }]);
    expect(await seguimiento(m, ultimo)).toMatchObject({ resultado: "descartado" });
    expect(m.canal.textos).toHaveLength(antes);
    // Con la que sí vende, sale.
    m.guion([{ texto: "Hola, ¿pudo ver las toallitas Lirio Baby?" }]);
    await m.pasar(60_000);
    expect(await seguimiento(m, ultimo, 2)).toMatchObject({ resultado: "enviado" });
    expect(m.canal.textos.at(-1)).toBe("Buenas tardes, ¿pudo ver las toallitas Lirio Baby?");
  });
});

describe("el turno que se rehace y el conocimiento fijo vacío no cambian lo de siempre", () => {
  it("sin conocimiento fijo, el prompt no trae el bloque", async () => {
    const m = mundo();
    m.guion([{ texto: "Hola." }]);
    await m.conversar("hola");
    expect(String(sistemas(m, 0)[0].content)).not.toContain("Respuestas que la tienda cargó en su Conocimiento");
    expect(String(sistemas(m, 0)[0].content)).not.toContain("[#");
  });
});

describe("11 · seguimientos del 2026-12-17 (conversaciones 158, 161, 179 y 180): ven la conversación entera, la hora y lo que hay hoy", () => {
  async function deNoche() {
    const m = mundo();
    await m.pasar(10 * 3600_000); // 8 p. m. en Panamá
    m.guion([buscarNube, { texto: "Para 8 libras le sirve la talla S de Pañales Nube de Prueba, caja de 150, a $48.00." }]);
    await m.conversar("Buenas noches, mi bebé pesa 8 libras, ¿qué talla de nube le sirve?");
    return { m, ultimo: m.ahora() };
  }

  it("el n.º 2, días después a las 9:30 a. m.: ve lo que ya se le contestó, con fechas, y saluda con «Buenos días»", async () => {
    const { m, ultimo } = await deNoche();
    await m.pasar(5 * 24 * 3600_000 + 13.5 * 3600_000); // 9:30 a. m., más de 5 días después
    const g = m.guion([{ texto: "Buenas noches. ¿Pudo ver los pañales? La talla S viene en caja de 150." }]);
    expect(await seguimiento(m, ultimo, 2)).toEqual({ ok: true, resultado: "enviado" });
    expect(m.canal.textos.at(-1)).toBe("Buenos días. ¿Pudo ver los pañales? La talla S viene en caja de 150.");
    const visto = g.prompts()[0];
    expect(visto).toContain("Cliente: Buenas noches, mi bebé pesa 8 libras");
    expect(visto).toContain("Tienda (asistente): Para 8 libras le sirve la talla S de Pañales Nube de Prueba");
    expect(visto).toMatch(/Lo último de la conversación lo dijo la tienda/);
    expect(visto).toMatch(/hace \d+ días/);
    expect(visto).toMatch(/Empieza con «Buenos días»/);
    // La memoria del catálogo ya venció (72 h), pero se sabe de qué se habló y se le pidió a Odoo lo de hoy.
    expect(m.odoo.llamadas.filter((l) => l.nombre === "ver_producto").map((l) => l.args)).toEqual([{ codigo: "NUBE-PRUEBA" }]);
    expect(visto).toContain("Lo que hay HOY de lo que se habló");
  });

  it("si hoy la talla está agotada, el seguimiento que la ofrece no sale y el modelo la vio «(agotada)»", async () => {
    const { m, ultimo } = await deNoche();
    await m.pasar(13 * 3600_000);
    m.odoo.manejadores.ver_producto = () => ({ producto: { ...NUBE, variantes: NUBE.variantes.map((v) => (v.opcion === "S" ? { ...v, disponibilidad: "agotado" } : v)) } });
    const antes = m.canal.textos.length;
    const g = m.guion([{ texto: "Hola, ¿le preparo la caja de Pañales Nube de Prueba talla S?" }]);
    expect(await seguimiento(m, ultimo)).toMatchObject({ ok: true, resultado: "descartado" });
    expect(m.canal.textos).toHaveLength(antes);
    expect(g.prompts()[0]).toMatch(/talla S: [^\n]*\(agotada\)/);
  });

  it("si el producto ya no está (archivado), ninguna de sus tallas se ofrece", async () => {
    const { m, ultimo } = await deNoche();
    await m.pasar(5 * 24 * 3600_000 + 13.5 * 3600_000);
    m.odoo.manejadores.ver_producto = () => {
      throw new Error("producto no encontrado");
    };
    const antes = m.canal.textos.length;
    m.guion([{ texto: "¿Pudo ver la talla S de Pañales Nube de Prueba?" }]);
    // La guardia de siempre ya la frena (una talla agotada nombrada como opción, 2026-12-17) o la del seguimiento (fuera del inventario).
    expect(await seguimiento(m, ultimo, 2)).toMatchObject({ resultado: "descartado", motivo: expect.stringMatching(/que hoy no hay|talla_agotada/) });
    expect(m.canal.textos).toHaveLength(antes);
  });

  it("un seguimiento sin tallas ni datos sale aunque Odoo no tenga el producto", async () => {
    const { m, ultimo } = await deNoche();
    await m.pasar(13 * 3600_000);
    m.odoo.manejadores.ver_producto = () => {
      throw new Error("producto no encontrado");
    };
    m.guion([{ texto: "Hola, ¿pudo ver los pañales? Aquí estamos para lo que necesite 🙏🏻" }]);
    expect(await seguimiento(m, ultimo)).toEqual({ ok: true, resultado: "enviado" });
    expect(m.canal.textos.at(-1)).toBe("Buenos días, ¿pudo ver los pañales? Aquí estamos para lo que necesite 🙏🏻");
  });
});

describe("12 · conversación 201 (2026-12-19): el seguimiento n.º 2 ofreció unas toallitas que hoy no hay, sin nombrar talla", () => {
  /** Unas toallitas de una sola presentación (la caja), como las de la tienda. */
  const LIRIO = {
    codigo: "LIRIO-PRUEBA",
    nombre: "Toallitas Lirio Baby de Prueba",
    precio: 20,
    precio_texto: "$20.00",
    mas_itbms: false,
    disponibilidad: "disponible",
    presentacion: "Toallitas Lirio Baby — caja de 600 toallitas (6 paquetes de 100)",
  };
  const BORRADOR = "Buenos días. ¿Le preparo su pedido de Pañales Nube de Prueba y las toallitas Lirio Baby? 🙏🏻";

  async function hablaronDeLasDos(lirioDeHoy: () => unknown) {
    const m = mundo();
    m.odoo.manejadores.buscar_productos = () => ({ productos: [NUBE, LIRIO] });
    await m.pasar(1 * 3600_000); // 11 a. m. en Panamá
    m.guion([{ llamadas: [{ nombre: "buscar_productos", args: { consulta: "nube y toallitas lirio" } }] }, { texto: "Tenemos los dos: Pañales Nube de Prueba y Toallitas Lirio Baby de Prueba." }]);
    await m.conversar("Hola, ¿tienen pañales nube y toallitas lirio?");
    const ultimo = m.ahora();
    m.odoo.manejadores.ver_producto = (a) => (String(a.codigo) === NUBE.codigo ? { producto: NUBE } : lirioDeHoy());
    await m.pasar(5 * 24 * 3600_000); // el n.º 2, días después, también a media mañana
    return { m, ultimo };
  }

  it("las toallitas hoy sin publicar: el seguimiento que las ofrece no sale, y el modelo las vio «(agotado)»", async () => {
    const { m, ultimo } = await hablaronDeLasDos(() => ({ estado: "hay_sin_publicar" }));
    const antes = m.canal.textos.length;
    const g = m.guion([{ texto: BORRADOR }]);
    expect(await seguimiento(m, ultimo, 2)).toMatchObject({ ok: true, resultado: "descartado", motivo: expect.stringMatching(/producto que hoy no hay/) });
    expect(m.canal.textos).toHaveLength(antes);
    expect(g.prompts()[0]).toContain("Toallitas Lirio Baby de Prueba (agotado)");
  });

  it("publicadas pero sin existencias: tampoco", async () => {
    const { m, ultimo } = await hablaronDeLasDos(() => ({ producto: { ...LIRIO, disponibilidad: "agotado" } }));
    m.guion([{ texto: BORRADOR }]);
    expect(await seguimiento(m, ultimo, 2)).toMatchObject({ resultado: "descartado", motivo: expect.stringMatching(/producto que hoy no hay/) });
  });

  it("si hoy sí hay, el mismo seguimiento sale", async () => {
    const { m, ultimo } = await hablaronDeLasDos(() => ({ producto: LIRIO }));
    m.guion([{ texto: BORRADOR }]);
    expect(await seguimiento(m, ultimo, 2)).toEqual({ ok: true, resultado: "enviado" });
    expect(m.canal.textos.at(-1)).toBe(BORRADOR);
  });
});
