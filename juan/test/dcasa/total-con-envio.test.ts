/**
 * Chat 46 (2026-12-31): con el envío ya cotizado, Caleb dio como «total a pagar» el precio de la caja y la clienta pagó de menos. Y una frase
 * salió cortada: «Si su pago entra antes de las 12:00 m.».
 */
import { describe, expect, it } from "vitest";
import { analizar, quitarGraves, repararConElCatalogo, type ContextoRevision } from "../../src/dcasa/salvaguardas";
import { oraciones } from "../../src/dcasa/texto";
import { CatalogoVisto, catalogoConMemoria, guardarEnLaMemoria, leerMemoriaDelCatalogo, memoriaComoTexto } from "../../src/motor/catalogo";
import { partirEnBurbujas } from "../../src/motor/burbujas";
import { crearMundo } from "../helpers/mundo";

const ctx = (extra: Partial<ContextoRevision> = {}): ContextoRevision => ({
  preciosProducto: new Set(), cobraItbms: false, cifrasConocidas: new Set([40, 44, 4, 70]), totales: new Set([44]), ...extra,
});
const tipos = (t: string, c = ctx()) => analizar(t, c).graves.map((g) => g.tipo);

describe("el total lleva el envío", () => {
  it("el precio de la caja no sale como total", () => {
    for (const t of ["El total a pagar es $40.00 (los Pants XXL).", "*Total: $40.00*", "Serían $40 en total.", "Su total queda en *$40.00*", "Son $40.00 de total."]) expect(tipos(t), t).toContain("total_sin_envio");
  });
  it("el que dio Odoo con el envío, sí; y el precio dicho como precio también", () => {
    for (const t of ["El total a pagar es $44.00.", "Total: $44", "Serían $44 en total.", "La caja cuesta $40.00.", "Subtotal: $40.00", "• 1 × Pants XXL: $40.00\n• Envío: $4.00\nTotal: $44.00"]) expect(tipos(t), t).not.toContain("total_sin_envio");
  });
  it("si dice claro que falta el envío, sale; «sin costo de envío» no cuenta", () => {
    for (const t of ["Total sin el envío: $40.00", "El total es $40.00 más el envío."]) expect(tipos(t), t).not.toContain("total_sin_envio");
    expect(tipos("El total es $40.00, sin costo de envío.")).toContain("total_sin_envio");
  });
  it("tampoco sale con el número del pedido, las cajas o un renglón en medio, ni dicho «a pagar»", () => {
    for (const t of [
      "El total de su pedido (S00042) es $40.00. ¿Le paso el enlace?",
      "El total de las 2 cajas es $70.00.",
      "Total por las 2 cajas: $70.00",
      "Total a pagar:\n*$40.00*",
      "Son $40.00 totales.",
      "El total a pagar es $40.00 y ya no falta el envío.",
      "A pagar: $40.00",
      "Serían $40.00 a pagar.",
      "Total a pagar\n$40.00",
      "Total del pedido S00042, talla XXL de 112 pañales: $40.00",
      "El total es $40.00 más envío gratis.",
      "El total a pagar es $40.00. Ese total ya no lleva más envío.",
      "Las 2 cajas son $70.00 en total, ¿le paso el enlace?",
      "El total a pagar por el combo es $70.00.",
    ]) expect(tipos(t), t).toContain("total_sin_envio");
    expect(quitarGraves("Listo.\nTotal a pagar:\n$40.00\n¿A qué barriada?", ctx())).toBe("Listo. ¿A qué barriada?");
  });
  it("avisar que falta el envío se puede decir de muchas maneras", () => {
    for (const t of [
      "El total es $40.00 (no incluye el envío).",
      "El total es $40.00, el envío va aparte.",
      "El total es $40.00 + envío.",
      "El total es $40.00 antes del envío.",
      "El total es $40.00, todavía sin contar con el envío.",
      "El total es $40.00 más el costo del envío.",
      "El total es $40.00 y a eso se le suma el envío.",
      "El total es $40.00, más $4.00 de envío.",
      "El total es B/. 40.00, más B/. 4.00 de envío.",
      "El total es $40.00 + $4.00 (envío).",
      "El total es $40.00, sin contar todavía el envío.",
      "El total es $40.00, envío no incluido.",
      "El total es $40.00 y le sumamos el envío según su barriada.",
      "El total es $40.00. El envío depende de su barriada.",
      "El total es $40.00. Falta sumarle el envío: ¿a qué barriada va?",
    ]) expect(tipos(t), t).not.toContain("total_sin_envio");
  });
  it("lo que cuestan un combo o varias cajas, el ahorro y el total de productos no son el total del pedido", () => {
    for (const t of [
      "El combo le queda en $70 en total.",
      "Las 2 cajas le salen en $70.00 en total. ¿A qué barriada se las enviamos?",
      "Se ahorra $4.00 en total.",
      "Las dos le quedan en $70.00 en total.",
      "Total productos: $40.00\nTotal a pagar: $44.00",
      "¿Va a pagar la caja de $40.00 o el combo de $70.00?",
      "Solo hay que pagar $4.00 de envío hasta Brisas del Golf.",
      "El envío a pagar es de $4.00.",
      "Al motorizado no le debe pagar nada: los $4.00 ya van en su pedido.",
      "El total es 44 dólares: 40 dólares la caja y 4 dólares el envío.",
      "Total de productos: $40.00\nEnvío: $4.00\nTotal a pagar: $44.00",
    ]) expect(tipos(t), t).not.toContain("total_sin_envio");
  });
  it("no se queda colgado con un mensaje raro y larguísimo", () => {
    const antes = performance.now();
    for (const pedazo of ["2 toallitas ", "s123 ", "s00042 y ", "total 2 cajas ", "mas envio "]) tipos(`total de ${pedazo.repeat(Math.ceil(4000 / pedazo.length))} 9999 es $40.00`);
    expect(performance.now() - antes).toBeLessThan(3000);
  });
  it("puede preguntar cuál cotización va a pagar, con el total de cada una", () => {
    const catalogo = { productos: [], kits: [], cuentas: [], abiertas: [{ numero: "S00041", total: 40 }, { numero: "S00042", total: 70 }] };
    const t = "Tiene dos cotizaciones: S00041 (total $40.00) y S00042 (total $70.00). ¿Cuál va a pagar?";
    expect(tipos(t, ctx({ catalogo }))).not.toContain("total_sin_envio");
    expect(tipos(t)).toContain("total_sin_envio");
    expect(tipos("El total a pagar es $40.00.", ctx({ catalogo }))).toContain("total_sin_envio");
  });
  it("lo que escribe una persona no se toca, y sin el dato no se revisa", () => {
    expect(tipos("El total es $40.", ctx({ escritoAMano: true }))).not.toContain("total_sin_envio");
    expect(tipos("El total es $40.", ctx({ totales: undefined }))).not.toContain("total_sin_envio");
  });
  it("si el modelo insiste, esa oración se quita y lo demás sale", () => {
    const t = "Perfecto. El total a pagar es $40.00. ¿A qué barriada se lo enviamos?";
    expect(quitarGraves(t, ctx())).toBe("Perfecto. ¿A qué barriada se lo enviamos?");
    expect(repararConElCatalogo(t, ctx())).not.toContain("$40");
  });
});

describe("de dónde sale un total bueno", () => {
  const visto = (nombre: string, r: unknown) => { const c = new CatalogoVisto(); c.anotar(nombre, r); return c.vista(); };
  it("una cotización sin el envío no lo da; con el envío y el enlace de pago, sí", () => {
    expect(visto("cotizar", { cotizacion: { total: 40, total_texto: "$40.00", envio: null } }).totales).toEqual([]);
    expect(visto("agregar_envio", { cotizacion: { total: 44, total_texto: "$44.00", envio: { lineas: [] } } }).totales).toEqual([44]);
    expect(visto("enlace_de_pago", { total: 44, total_texto: "$44.00" }).totales).toEqual([44]);
    // Quien paga en la quincena: Odoo ya le sumó el envío.
    expect(visto("anotar_fecha_de_pago", { estado: "anotada", total_texto: "$44.00" }).totales).toEqual([44]);
    const cual = visto("enlace_de_pago", { estado: "cual_cotizacion", cotizaciones: [{ numero: "S00041", total_texto: "$40.00" }] });
    expect([cual.totales, cual.abiertas]).toEqual([[], [{ numero: "S00041", total: 40 }]]);
  });
  it("se acuerda en los mensajes que siguen, y una memoria de antes no rompe nada", () => {
    const turno = visto("enlace_de_pago", { total: 44 });
    const vacio = { productos: [], kits: [], cuentas: [] };
    const m = leerMemoriaDelCatalogo(memoriaComoTexto(guardarEnLaMemoria(vacio, turno, 1000)), 2000);
    expect(catalogoConMemoria(m, vacio).totales).toEqual([44]);
    expect(leerMemoriaDelCatalogo(JSON.stringify(vacio), 2000).totales).toEqual([]);
  });
});

describe("en la conversación entera", () => {
  const producto = { codigo: "PANTS", nombre: "Toallitas de Prueba", precio: 40, precio_texto: "$40.00", disponibilidad: "disponible" };
  const conversa = async (segunda: string) => {
    const m = crearMundo({ config: { cobra_itbms: false, venta_solo_en_linea: "Vendemos únicamente por internet." } });
    m.odoo.manejadores.buscar_productos = () => ({ productos: [producto] });
    m.guion([
      { llamadas: [{ nombre: "buscar_productos", args: { consulta: "toallitas" } }] },
      { texto: "El total a pagar es $40.00. ¿Le paso el enlace?" },
      { texto: segunda },
    ]);
    await m.conversar("ya los tengo");
    return m.canal.textos.join("\n");
  };
  it("se le pide reescribirlo y a la clienta le llega lo corregido", async () => {
    expect(await conversa("La caja cuesta $40.00. ¿A qué barriada se la enviamos?")).toContain("La caja cuesta $40.00. ¿A qué barriada se la enviamos?");
  });
  it("si insiste, ese total no sale", async () => {
    const salio = await conversa("El total a pagar es $40.00. ¿A qué barriada se la enviamos?");
    expect(salio).not.toContain("$40");
    expect(salio).toContain("barriada");
  });
});

describe("el mediodía no corta la oración", () => {
  it("tampoco al partir un párrafo largo en dos mensajes", () => {
    const largo = `${"Le cuento cómo es el envío de su pedido. ".repeat(7)}Si su pago entra antes de las 12:00 m. d. sale en la mañana.`;
    const b = partirEnBurbujas(largo);
    expect(b.length).toBeGreaterThan(1);
    expect(b.at(-1)).toContain("Si su pago entra antes de las 12:00 m. d. sale en la mañana.");
  });
  it("«12:00 m. d.» y «12:00 m.» siguen con lo que viene", () => {
    expect(oraciones("Gracias. Si su pago entra antes de las 12:00 m. d., sale hoy. ¿Le ayudo?")).toEqual(["Gracias.", "Si su pago entra antes de las 12:00 m. d., sale hoy.", "¿Le ayudo?"]);
    expect(oraciones("Hoy es hasta las 12 m. y ya.")).toHaveLength(1);
    for (const dos of ["Es la talla M. Trae 144.", "Los sábados es hasta las 12:00 m. ¿A qué barriada se lo enviamos?", "El corte es a las 12:00 m. d. El total es $44.", "Le aparto la talla 3 M. ¿Se la envío?"]) expect(oraciones(dos), dos).toHaveLength(2);
    expect(oraciones("Sale a la 1:00 p. m. El chofer le avisa.")).toHaveLength(1);
  });
  it("con la regla del horario, la frase entera sale; sin ella, se quita entera", () => {
    const t = "¡Gracias! Si su pago entra antes de las 12:00 m. d., sale hoy.";
    const bien = ctx({ mismoDia: true, cifrasConocidas: new Set([12, 0]), numerosEnTexto: new Set([12, 0]) });
    expect(quitarGraves(t, bien)).toBe(t);
    expect(quitarGraves(t, ctx())).toBe("¡Gracias!");
  });
});
