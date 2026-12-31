// El pago con Yappy no se aprobó a tiempo: Odoo da el MISMO enlace de la compra (`dcasa_compra._j_ya_pago`, estado «pago_en_proceso») y el
// Worker lo cambiaba por «sin_enlace», porque esa respuesta no trae `modo`. Caleb pasaba a una persona un cobro que ella podía terminar.
import { describe, expect, it } from "vitest";
import { conElEnlaceDePago, RegistroDelTurno } from "../../src/motor/herramientas";
import { crearMundo } from "../helpers/mundo";

const SITIO = "https://dcasapty.com";
const REAL = `${SITIO}/mi-compra/2/${"0a1b2c3d".repeat(4)}`;
const FRASE = `No nos llegó la confirmación de su pago con Yappy. Si ya le descontaron, no pague otra vez y escríbanos por el chat. Si no le descontaron, puede pagar de nuevo. Es este mismo enlace: ${REAL}`;
const VENCIDO = { estado: "pago_en_proceso", cotizacion: "S00209", enlace: REAL, frase_para_el_cliente: FRASE, instruccion: "Dale la frase tal cual. Si dice que ya le descontaron, no le des el enlace." };

function mundo(resultado: unknown = VENCIDO) {
  const m = crearMundo();
  m.odoo.defs = [...m.odoo.defs, { nombre: "enlace_de_pago", descripcion: "El enlace para pagar su cotización.", parametros: { type: "object", properties: {} } }];
  m.odoo.manejadores.enlace_de_pago = () => resultado;
  return { m, dicho: () => m.canal.textos.join("\n") };
}
const PIDE = { llamadas: [{ nombre: "enlace_de_pago", args: {} }] };

describe("Yappy vencido: el mismo enlace para pagar otra vez", () => {
  it("Caleb se lo da", async () => {
    const { m, dicho } = mundo();
    m.guion([PIDE, { texto: FRASE }]);
    await m.conversar("se me venció el yappy, ¿qué hago?");
    expect(dicho()).toContain(REAL);
    expect(m.odoo.de("pasar_a_vendedora")).toHaveLength(0);
  });

  it("si dice que ya le descontaron, el código no le pone el enlace encima", async () => {
    const { m, dicho } = mundo();
    m.guion([PIDE, { texto: "No use ese enlace otra vez, por favor. El equipo revisa su pago y le contesta por aquí." }]);
    await m.conversar("me salió vencido pero ya me descontaron la plata");
    expect(dicho()).not.toContain("mi-compra");
    expect(dicho()).toContain("El equipo revisa su pago");
  });

  it("con el pago todavía abierto no hay enlace que dar", async () => {
    const { m, dicho } = mundo({ estado: "pago_en_proceso", cotizacion: "S00209", instruccion: "No des otro enlace." });
    m.guion([PIDE, { texto: `Pague aquí: ${REAL}` }, { texto: "Termine de aprobarlo en la página que ya tiene abierta, por favor." }]);
    await m.conversar("¿ya quedó?");
    expect(dicho()).not.toContain("mi-compra");
  });

  it("solo la página de la compra, con su llave: otro enlace con ese estado no pasa", () => {
    for (const enlace of [`${SITIO}/checkout/S00209`, `${SITIO}/mi-compra/2/`, "http://dcasapty.com/mi-compra/2/x", 5, null])
      expect(conElEnlaceDePago({ ...VENCIDO, enlace }, undefined, new RegistroDelTurno()), String(enlace)).toMatchObject({ estado: "sin_enlace" });
    expect(conElEnlaceDePago({ ...VENCIDO, estado: "listo" }, undefined, new RegistroDelTurno())).toMatchObject({ estado: "sin_enlace" });
  });
});
