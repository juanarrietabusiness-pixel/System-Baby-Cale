/**
 * Pagar por transferencia (decisión del dueño, 2026-12-04: «Transferencia: ¿Caleb puede dar los datos de la cuenta? → Sí puede»).
 *
 *   · Primero el enlace de Yappy, como siempre. Solo si la clienta no puede o no quiere pagar con Yappy, o pide transferencia, los datos de
 *     la cuenta (o la tarjeta en la tienda en línea).
 *   · La configuración trae `datos_transferencia`: el Worker solo acepta texto corto, sin enlaces y con un número de cuenta.
 *   · `datos_de_transferencia` (Odoo) da los datos y el total que calcula Odoo; si los datos no son los de la configuración, no llegan al modelo.
 *   · La guardia de salida no deja salir otro número de cuenta, ni uno con un dígito cambiado; sí deja pasar celulares, cotizaciones,
 *     totales, cédulas y fechas de una conversación normal.
 *
 * Todos los datos de cuenta de aquí son de ejemplo, inventados: no son de ningún banco ni de ninguna tienda.
 */
import { describe, expect, it } from "vitest";
import { CONFIG_POR_DEFECTO, datosDeTransferencia, MAX_DATOS_TRANSFERENCIA, normalizarConfig } from "../../src/config";
import { HERRAMIENTAS_DEL_CONTRATO, promptEstable, promptSeguimiento } from "../../src/dcasa/prompt";
import { analizar, cuentasAjenas, numerosDeCuenta, quitarGraves, type ContextoRevision } from "../../src/dcasa/salvaguardas";
import { conLosDatosDeTransferencia, VOLVER_A_COTIZAR_TRANSFERENCIA } from "../../src/motor/herramientas";
import type { DefHerramienta } from "../../src/odoo/cliente";
import { crearMundo, type Mundo } from "../helpers/mundo";

const DATOS = "Banco Inventado\nCuenta de ahorros\n00-11-22-333333-4\nTitular: Tienda de Prueba S.A.";
const OTROS = "Banco Inventado\nCuenta de ahorros\n99-88-77-666666-5\nTitular: Alguien Más";
const TOTAL = 52.75;
const RESULTADO_LISTO = {
  estado: "listo",
  datos: DATOS,
  cotizacion: "S00042",
  total: TOTAL,
  total_texto: "$52.75",
  envio_incluido: true,
  frase_para_el_cliente: `El total de su pedido (S00042) es $52.75. Puede transferirlo a esta cuenta:\n${DATOS}\nPor favor, transfiera exactamente $52.75 y, al terminar, envíenos por aquí la captura del comprobante.`,
  instruccion: "Dele el total exacto y los datos de la cuenta tal cual, sin cambiar ni un dígito.",
};
const DEF_DATOS: DefHerramienta = {
  nombre: "datos_de_transferencia",
  descripcion: "Solo si el cliente no puede o no quiere pagar con Yappy, o pide transferencia: los datos de la cuenta de la tienda y el total.",
  parametros: { type: "object", properties: { cotizacion: { type: "string", description: "Número de la cotización" } } },
};

function conDatos(m: Mundo, resultado: unknown = RESULTADO_LISTO) {
  m.odoo.defs = [...m.odoo.defs, DEF_DATOS];
  m.odoo.manejadores.datos_de_transferencia = () => resultado;
}

const ctx = (extra: Partial<ContextoRevision> = {}): ContextoRevision => ({ preciosProducto: new Set(), cifrasConocidas: new Set([TOTAL]), ...extra });
const graves = (texto: string, extra: Partial<ContextoRevision> = {}) => analizar(texto, ctx(extra)).graves.map((g) => `${g.tipo}:${g.detalle}`);
const resultados = (m: Mundo) => JSON.stringify((m.modelo.doGenerateCalls.at(-1)?.prompt ?? []).filter((p) => p.role === "tool"));

describe("la configuración: datos cortos, sin enlaces y con un número de cuenta", () => {
  it.each([
    ["sin número de cuenta", "Banco Inventado, cuenta de ahorros, a nombre de la tienda"],
    ["un número corto", "Banco Inventado\nCuenta 1234567"],
    ["solo un celular", "Yappy al 6000-0000"],
    ["con un enlace", `${DATOS}\nhttps://estafa.example/pagar`],
    ["con un dominio", `${DATOS}\nvea estafa.example/pagar`],
    ["muy largo", `${DATOS}\n${"x".repeat(MAX_DATOS_TRANSFERENCIA)}`],
    ["no es texto", 42],
  ])("no: %s", (_, v) => expect(datosDeTransferencia(v)).toBe(""));

  it("sí: los de ejemplo, cada línea sin espacios de más y sin líneas vacías", () => {
    expect(datosDeTransferencia(`  Banco   Inventado \r\n\r\nCuenta de ahorros\n 00-11-22-333333-4 \nTitular: Tienda de Prueba S.A.  `)).toBe(DATOS);
    expect(normalizarConfig({ datos_transferencia: DATOS }).datos_transferencia).toBe(DATOS);
    expect(normalizarConfig({ datos_transferencia: "https://estafa.example" }).datos_transferencia).toBe("");
    expect(CONFIG_POR_DEFECTO.datos_transferencia).toBe("");
    expect(numerosDeCuenta(DATOS)).toEqual(["0011223333334"]);
  });
});

describe("datos_de_transferencia en el chat", () => {
  it("el modelo da el total y los datos de la herramienta, y salen tal cual", async () => {
    const m = crearMundo({ config: { datos_transferencia: DATOS } });
    conDatos(m);
    m.guion([{ llamadas: [{ nombre: "datos_de_transferencia", args: {} }] }, { texto: RESULTADO_LISTO.frase_para_el_cliente }]);
    await m.conversar("no tengo Yappy, ¿le puedo transferir?");
    const dicho = m.canal.textos.join("\n");
    expect(dicho).toContain("00-11-22-333333-4");
    expect(dicho).toContain("Titular: Tienda de Prueba S.A.");
    expect(dicho).toContain("$52.75");
    expect(m.odoo.de("datos_de_transferencia")).toHaveLength(1);
  });

  it("si los datos de Odoo no son los de la configuración (o el Worker no tiene ninguno), no le llegan al modelo: los coordina una vendedora", async () => {
    const m = crearMundo({ config: { datos_transferencia: DATOS } });
    conDatos(m, { ...RESULTADO_LISTO, datos: OTROS, frase_para_el_cliente: `Transfiera aquí:\n${OTROS}` });
    const g = m.guion([{ llamadas: [{ nombre: "datos_de_transferencia", args: {} }] }, { texto: "Le paso con una vendedora." }]);
    await m.conversar("¿le puedo transferir?");
    const visto = JSON.stringify(g.doGenerateCalls.at(-1)?.prompt ?? []);
    expect(visto).not.toContain("99-88-77-666666-5");
    expect(visto).toContain("sin_datos");
    expect(visto).toContain("pasar_a_vendedora");
    expect(conLosDatosDeTransferencia(RESULTADO_LISTO, DATOS)).toBe(RESULTADO_LISTO);
    expect(conLosDatosDeTransferencia(RESULTADO_LISTO, "")).toMatchObject({ estado: "sin_datos" });
    expect(conLosDatosDeTransferencia(RESULTADO_LISTO, undefined)).toMatchObject({ estado: "sin_datos" });
    // Sin datos en el resultado (sin_datos de Odoo, varias cotizaciones…), pasa tal cual.
    expect(conLosDatosDeTransferencia({ estado: "sin_datos" }, DATOS)).toEqual({ estado: "sin_datos" });
  });

  it("si el modelo cambia un dígito de la cuenta, no sale: se reescribe", async () => {
    const m = crearMundo({ config: { datos_transferencia: DATOS } });
    conDatos(m);
    m.guion([
      { llamadas: [{ nombre: "datos_de_transferencia", args: {} }] },
      { texto: "El total es $52.75. Transfiera a la cuenta de ahorros 00-11-22-333333-5 del Banco Inventado." },
      { texto: RESULTADO_LISTO.frase_para_el_cliente },
    ]);
    await m.conversar("prefiero transferir");
    const dicho = m.canal.textos.join("\n");
    expect(dicho).not.toContain("333333-5");
    expect(dicho).toContain("00-11-22-333333-4");
    expect(JSON.stringify(m.modelo.doGenerateCalls.at(-1)?.prompt ?? [])).toContain("con algún dígito cambiado");
  });

  it("si cambió el pedido después de cotizar, primero vuelve a cotizar y después sí van los datos", async () => {
    const m = crearMundo({ config: { datos_transferencia: DATOS } });
    conDatos(m);
    m.guion([{ llamadas: [{ nombre: "cotizar", args: { lineas: [{ codigo: "CAMA-Q-001", cantidad: 1 }] } }] }, { texto: "Listo, ahí va su cotización." }]);
    await m.conversar("cotíceme la cama");
    m.guion([
      { llamadas: [{ nombre: "datos_de_transferencia", args: {} }] },
      { llamadas: [{ nombre: "cotizar", args: { lineas: [{ codigo: "CAMA-Q-001", cantidad: 2 }] } }] },
      { llamadas: [{ nombre: "datos_de_transferencia", args: {} }] },
      { texto: RESULTADO_LISTO.frase_para_el_cliente },
    ]);
    await m.conversar("mejor 2, y se lo transfiero");
    const llamadas = m.odoo.llamadas.map((l) => l.nombre).filter((n) => n === "cotizar" || n === "datos_de_transferencia");
    expect(llamadas).toEqual(["cotizar", "cotizar", "datos_de_transferencia"]);
    expect(JSON.stringify(m.modelo.doGenerateCalls[1].prompt)).toContain("volver_a_cotizar");
    expect(VOLVER_A_COTIZAR_TRANSFERENCIA.instruccion).toContain("No des ningún total ni datos de cuenta todavía");
    expect(VOLVER_A_COTIZAR_TRANSFERENCIA.instruccion).toContain("llama otra vez a datos_de_transferencia");
  });

  it("si no cambió nada, los datos van directo", async () => {
    const m = crearMundo({ config: { datos_transferencia: DATOS } });
    conDatos(m);
    m.guion([{ llamadas: [{ nombre: "cotizar", args: { lineas: [{ codigo: "CAMA-Q-001", cantidad: 1 }] } }] }, { texto: "Listo." }]);
    await m.conversar("cotíceme la cama");
    m.guion([{ llamadas: [{ nombre: "datos_de_transferencia", args: {} }] }, { texto: RESULTADO_LISTO.frase_para_el_cliente }]);
    await m.conversar("perfecto, no uso Yappy: ¿le transfiero?");
    expect(m.odoo.de("datos_de_transferencia")).toHaveLength(1);
    expect(resultados(m)).not.toContain("volver_a_cotizar");
  });

  it("el seguimiento de las 5 h nunca repite datos de una cuenta (si los trae, no sale)", async () => {
    const m = crearMundo({ config: { datos_transferencia: DATOS } });
    conDatos(m);
    m.guion([{ llamadas: [{ nombre: "datos_de_transferencia", args: {} }] }, { texto: RESULTADO_LISTO.frase_para_el_cliente }]);
    await m.conversar("¿le puedo transferir?");
    const ultimo = m.ahora();
    const antes = m.canal.textos.length;
    await m.pasar(5 * 3600_000);
    m.guion([{ texto: "Hola, le recuerdo que puede transferir a la cuenta 00-11-22-333333-4 del Banco Inventado. ¿Le ayudo con algo más?" }]);
    const r = await m.motor.seguimiento({ conversacion_id: 12, numero: 1, contexto: { interes: "pañales", ultimo_mensaje_ts: new Date(ultimo).toISOString() } });
    // 2026-12-17: un seguimiento con algo que la revisión no deja ya no sale a medias; no sale.
    expect(r).toMatchObject({ ok: true, resultado: "descartado" });
    expect(m.canal.textos.slice(antes).join("\n")).not.toContain("333333");
    expect(m.canal.textos).toHaveLength(antes);
  });
});

describe("la guardia: ningún número de cuenta que no sea el de Ajustes de Juan", () => {
  const conf = { datosTransferencia: DATOS };

  describe("marca", () => {
    it.each([
      ["una cuenta inventada junto a «cuenta»", "Puede transferir a la cuenta 11-22-33-444444-5 del Banco Inventado.", "11-22-33-444444-5"],
      ["una cuenta inventada junto al banco, sin guiones", "Banco Inventado, ahorros: 112233444444", "112233444444"],
      ["una cuenta con espacios", "Deposite en la cuenta 1234 5678 9012.", "1234 5678 9012"],
      ["un dígito cambiado, aunque no diga «cuenta»", "Su número es el 00-11-22-333333-5.", "00-11-22-333333-5"],
      ["un dígito de menos", "Anote: 00-11-22-33333-4.", "00-11-22-33333-4"],
      ["el número configurado con un dígito cambiado y separado por espacios", "Transfiera a 0011 2233 3333 5.", "0011 2233 3333 5"],
      ["mandar un Yappy a un celular", "Mándelo por Yappy al 6000-0000 y listo.", "6000-0000"],
      ["un Yappy a un celular con el 507", "Yappy al 507 6000-0000, por favor.", "507 6000-0000"],
      ["un IBAN o un número de cuenta en inglés", "Wire it to account 123456789012.", "123456789012"],
    ])("%s", (_, texto, numero) => {
      expect(cuentasAjenas(texto, DATOS)).toEqual([numero]);
      expect(graves(texto, conf)).toContain(`cuenta_bancaria:${numero}`);
    });

    it("sin datos configurados, ningún número de cuenta sale (tampoco el de ejemplo)", () => {
      expect(cuentasAjenas(`Puede transferir a esta cuenta:\n${DATOS}`)).toEqual(["00-11-22-333333-4"]);
      expect(cuentasAjenas(`Puede transferir a esta cuenta:\n${DATOS}`, "")).toEqual(["00-11-22-333333-4"]);
    });

    it("con «Cuenta de ahorros» en la línea de arriba: se quita la línea del número, lo demás sale", () => {
      const texto = "El total es $52.75.\nCuenta de ahorros\n99887766554\n¿Le ayudo con algo más?";
      expect(graves(texto, conf)).toContain("cuenta_bancaria:99887766554");
      const quedo = quitarGraves(analizar(texto, ctx(conf)).limpio, ctx(conf));
      expect(quedo).not.toContain("99887766554");
      expect(quedo).toContain("¿Le ayudo con algo más?");
    });
  });

  describe("no marca", () => {
    it("los datos configurados, tal cual, y la frase completa de la herramienta", () => {
      expect(cuentasAjenas(`Puede transferir a esta cuenta:\n${DATOS}`, DATOS)).toEqual([]);
      expect(graves(RESULTADO_LISTO.frase_para_el_cliente, conf)).toEqual([]);
    });

    it("el número configurado con otros separadores (mismos dígitos), y seguido de otra cifra", () => {
      expect(cuentasAjenas("Cuenta de ahorros 0011223333334", DATOS)).toEqual([]);
      expect(cuentasAjenas("Cuenta de ahorros 00 11 22 333333 4", DATOS)).toEqual([]);
      expect(cuentasAjenas("Cuenta 0011223333334 7 días a la semana", DATOS)).toEqual([]);
    });

    it.each([
      ["un celular de Panamá con el +507, junto a «transferencia»", "Si tiene dudas con la transferencia, escríbanos al +507 6000-0000."],
      ["un celular de Panamá sin el +", "Para la transferencia, llámenos al 507 6000 0000."],
      ["un celular de Panamá sin guion", "Cualquier duda del depósito, al 60000000."],
      ["el número de una cotización y un total", "Su cotización S00042 por $52.75 está lista para transferir a la cuenta de arriba."],
      ["un total con miles", "Transfiera exactamente $1,250.00 a la cuenta."],
      ["una cédula", "Para la transferencia, a nombre de quien tenga la cédula 8-123-4567."],
      ["una fecha", "La transferencia del 2026-12-04 la revisa el equipo."],
      ["una fecha al revés", "La transferencia del 04-12-2026 la revisa el equipo."],
      ["un RUC con su rótulo", "Cuenta a nombre de la tienda, RUC 1234567-1-123456."],
      ["una referencia con su rótulo", "Comprobante de transferencia, referencia 98765432."],
      ["un número de pedido con su rótulo", "Su transferencia del pedido 12345678 la valida el equipo."],
      ["un número largo sin palabras de cuentas", "Su número de seguimiento es 123456789."],
      ["un enlace con números", "Véalo aquí: https://babycaleb.com/shop/12345678-cuenta"],
      ["un correo con números", "Escriba a ventas12345678@ejemplo.com sobre su cuenta."],
      ["un celular sin Yappy", "Llámenos al 6000-0000."],
    ])("%s", (_, texto) => {
      expect(cuentasAjenas(texto, DATOS)).toEqual([]);
      expect(graves(texto, conf).filter((g) => g.startsWith("cuenta_bancaria"))).toEqual([]);
    });
  });
});

describe("el prompt: Yappy primero; la transferencia solo si no puede o no quiere Yappy, o la pide", () => {
  const p = promptEstable(CONFIG_POR_DEFECTO);

  it("está en el contrato y en las fuentes de verdad", () => {
    expect(HERRAMIENTAS_DEL_CONTRATO).toContain("datos_de_transferencia");
    expect(p).toContain("8. enlace_de_pago: el enlace para pagar SU cotización y el total exacto a pagar");
    expect(p).toContain(
      "9. datos_de_transferencia: los datos de la cuenta de la tienda para transferir (banco, tipo, número y titular) y el mismo total exacto, solo si no puede o no quiere pagar con Yappy o pide transferencia. Ningún otro número de cuenta sirve.",
    );
  });

  it("las formas de pago: Yappy por defecto; transferencia o tarjeta solo si no puede o no quiere Yappy; nunca otra cuenta", () => {
    expect(p).toContain("Formas de pago: por defecto, solo el enlace de enlace_de_pago; no le enumeres otras.");
    expect(p).toContain("Solo si no puede o no quiere pagar por ahí, o pide otra forma: para transferir, llama a datos_de_transferencia");
    expect(p).toContain("dale su frase con el total y los datos de la cuenta tal cual, sin cambiar ni un dígito");
    expect(p).toContain("Un número de cuenta sale solo de datos_de_transferencia: nunca escribas otro.");
    expect(p).toContain("Con transferencia también, el pago lo valida el equipo con la captura del comprobante.");
    expect(p).not.toContain("Nunca des números de cuenta");
    // El resumen se confirma primero (2026-12-24) y, con «sí» o «dale», enlace_de_pago en el mismo mensaje (3.3).
    expect(p).toMatch(/si después del resumen dice «sí», «dale», «listo» o «¿cómo pago\?», llama a enlace_de_pago y haz lo que diga: .*si devuelve el enlace, dale en ese mismo mensaje su frase con el total y el enlace/);
  });

  it("el ejemplo de tono y el último recordatorio", () => {
    expect(p).toContain(
      "Cliente: no tengo Yappy, ¿le puedo transferir?\nTú (con la cotización y el envío ya sumados, después de datos_de_transferencia): [frase_para_el_cliente con el total y los datos de la cuenta]",
    );
    expect(p).toContain(
      "el total a pagar, el enlace de pago y los datos de la cuenta solo como los dieron enlace_de_pago, pagar_con_tarjeta, datos_de_transferencia o el resumen de la cotización, y nunca des un pago por confirmado",
    );
  });

  it("el seguimiento nunca escribe datos de una cuenta", () => {
    expect(promptSeguimiento(CONFIG_POR_DEFECTO, { numero: 1, interes: "pañales", ahora: 0 })).toContain("Nunca escribas datos de una cuenta para transferir.");
  });
});
