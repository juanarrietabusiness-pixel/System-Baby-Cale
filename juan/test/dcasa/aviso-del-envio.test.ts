// El aviso «el envío se ajusta ahí mismo» va dentro de la frase que Odoo arma con el enlace de pago (pedido del dueño, 2027-01-02).
// Si el modelo además lo dice con sus palabras, la clienta lo leería dos veces: sale una sola vez, y el enlace no se toca.
import { describe, expect, it } from "vitest";
import { sinRepetirElAvisoDelEnvio } from "../../src/dcasa/textos";

const ENLACE = "https://tienda.example/mi-compra/7/0123456789abcdef0123456789abcdef";
const AVISO = "Si su casa queda más lejos o más cerca, el envío se ajusta ahí mismo y usted ve el total final antes de pagar.";
const FRASE = `El total de su pedido (S00007) es $20, con el envío. Aquí confirma su dirección y paga en línea con Yappy o tarjeta: ${ENLACE} ${AVISO} El enlace vale por 8 horas.`;

describe("El aviso del envío, una sola vez", () => {
  it("la frase de Odoo sola queda tal cual", () => {
    expect(sinRepetirElAvisoDelEnvio(FRASE)).toBe(FRASE);
    expect(sinRepetirElAvisoDelEnvio(`¡Listo! 😊\n\n${FRASE}`)).toBe(`¡Listo! 😊\n\n${FRASE}`);
  });

  it("si el modelo lo dijo antes con sus palabras, queda solo el de Odoo", () => {
    const salida = sinRepetirElAvisoDelEnvio(`¡Perfecto! 😊 Recuerde que el envío se ajusta según dónde quede su casa.\n\n${FRASE}`);
    expect(salida).toBe(`¡Perfecto! 😊\n\n${FRASE}`);
  });

  it("si lo repite después, también se quita, y el enlace sigue entero", () => {
    const salida = sinRepetirElAvisoDelEnvio(`${FRASE}\n\nOjo: si queda más lejos el envío se ajusta y lo ve antes de pagar. ¿Le ayudo con algo más?`);
    expect(salida).toBe(`${FRASE}\n\n¿Le ayudo con algo más?`);
    expect(salida).toContain(ENLACE);
    expect(salida.match(/env[ií]o se ajusta/g)).toHaveLength(1);
  });

  it("la frase entera dos veces: el aviso sale una vez y no se pierde ningún enlace", () => {
    const salida = sinRepetirElAvisoDelEnvio(`${FRASE}\n\n${FRASE}`);
    expect(salida.match(/env[ií]o se ajusta/g)).toHaveLength(1);
    expect(salida.split(ENLACE)).toHaveLength(3);
  });

  it("sin la frase de Odoo, dicho dos veces por el modelo, queda el primero", () => {
    const salida = sinRepetirElAvisoDelEnvio("El envío se ajusta con su ubicación. El total lo ve ahí. Le repito: el envío se ajusta ahí mismo.");
    expect(salida).toBe("El envío se ajusta con su ubicación. El total lo ve ahí.");
  });

  it("un texto que no habla de eso no cambia", () => {
    const texto = "El envío a Arraiján cuesta $5. ¿Se lo preparo?";
    expect(sinRepetirElAvisoDelEnvio(texto)).toBe(texto);
  });
});
