// Seguimientos (2026-12-23): conversaciones 525 («despacharse hoy martes» un lunes), 151 (el mismo texto dos veces el mismo día) y 180
// (dijo que no le funciona «gracias de todas maneras» y le siguieron escribiendo). Datos inventados.
import { describe, expect, it } from "vitest";
import { noQuiereSeguimiento } from "../../src/dcasa/intencion";
import { prometeFechaOEntrega, repiteUnMensajeDelBot } from "../../src/dcasa/seguimiento";

// Lunes 21 de diciembre de 2026, 9:14 a. m. en Panamá (UTC-5).
const LUNES = Date.UTC(2026, 11, 21, 14, 14);
const ZONA = "America/Panama";

describe("el seguimiento no promete despachos ni nombra un día que no es hoy (525)", () => {
  it("se frena", () => {
    expect(prometeFechaOEntrega("Su pedido está listo para despacharse hoy martes sin falta.", ZONA, LUNES)).toBe("prometía un despacho o una llegada");
    expect(prometeFechaOEntrega("¿Le parece si lo vemos el martes?", ZONA, LUNES)).toBe("nombraba el martes y hoy es lunes");
    expect(prometeFechaOEntrega("Le llega mañana a su casa.", ZONA, LUNES)).toBe("prometía un despacho o una llegada");
    expect(prometeFechaOEntrega("Feliz sábado 🙏🏻", ZONA, LUNES)).toBe("nombraba el sabado y hoy es lunes");
  });

  it("pasa: el día de hoy, preguntar a dónde va la entrega, o sin fechas", () => {
    expect(prometeFechaOEntrega("Feliz lunes. ¿Pudo ver la talla para su bebé?", ZONA, LUNES)).toBeNull();
    expect(prometeFechaOEntrega("¿En qué barriada le hacemos la entrega?", ZONA, LUNES)).toBeNull();
    expect(prometeFechaOEntrega("¿Cuánto pesa su bebé ahora?", ZONA, LUNES)).toBeNull();
  });
});

describe("el seguimiento no repite algo que el asistente ya dijo, aunque no sea lo último ni con el mismo saludo (151)", () => {
  const filas = [
    { rol: "bot" as const, texto: "Buenos días. ¿Pudo decidir la talla para su bebé? Con gusto le ayudo 🙏🏻" },
    { rol: "cliente" as const, texto: "Ok" },
    { rol: "bot" as const, texto: "Con gusto." },
  ];
  it("se frena", () => {
    expect(repiteUnMensajeDelBot(["Buenas tardes. ¿Pudo decidir la talla para su bebé? Con gusto le ayudo 🙏🏻"], filas)).toBe(true);
  });
  it("pasa: un texto nuevo, o uno corto que se repite (no cuenta)", () => {
    expect(repiteUnMensajeDelBot(["Buenas tardes. ¿Cuánto pesa su bebé ahora?"], filas)).toBe(false);
    expect(repiteUnMensajeDelBot(["Con gusto."], filas)).toBe(false);
  });
});

describe("no quiere seguimiento: el «gracias de todas maneras» (180)", () => {
  it("se apaga el seguimiento", () => {
    for (const t of ["No me funciona así, pero gracias de todas maneras", "gracias de todos modos", "no gracias, ya compré en otro lado por ahora"]) expect(noQuiereSeguimiento(t), t).toBe(true);
  });
  it("no se apaga con un «por ahora no» o un «otro día»: Odoo lo anota (2026-12-23)", () => {
    for (const t of ["Lo voy a dejar por ahora", "No, gracias, compro otro día", "por el momento no me interesa"]) expect(noQuiereSeguimiento(t), t).toBe(false);
  });
  it("no se apaga por un reclamo o una duda", () => {
    for (const t of ["el enlace no me funciona", "gracias, ¿y la talla M?", "no me sirve la S, ¿tiene M?"]) expect(noQuiereSeguimiento(t), t).toBe(false);
  });
});
