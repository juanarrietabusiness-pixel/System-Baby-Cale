/**
 * Cerrar la venta por el chat (pedido del jefe, 2026-12-04, con las decisiones del dueño del 2026-12-08), lo que toca al Worker:
 *
 *   · 3.4 Sin mensajes repetidos: el mismo texto no sale dos veces seguidas (ni en una respuesta ni en un seguimiento); lo que el cliente
 *     escribe mientras el bot piensa lo contesta su propio turno; y un envío que quizás sí salió (el canal no contestó a tiempo) no se
 *     reintenta: ni la respuesta del bot, ni un mensaje de Odoo (el recordatorio de pago) con el mismo `id_envio`.
 *   · La cotización lleva siempre el envío: el `respaldo_envio` se toma de la herramienta que lo puso, sea cual sea.
 *   · Con tarjeta: el enlace de SU cotización solo sale de `pagar_con_tarjeta` (https, con su llave de acceso); la guardia no deja salir otro.
 *   · Con el pedido cambiado después de cotizar, ni la tarjeta ni la fecha de pago van hasta volver a cotizar.
 *
 * Los enlaces, los lugares y los montos son inventados.
 */
import { describe, expect, it } from "vitest";
import { EnvioDudosoError } from "../../src/canales/tipos";
import { crearWhatsappQr } from "../../src/canales/whatsappQr";
import type { Env } from "../../src/env";
import { HERRAMIENTAS_DEL_CONTRATO, promptEstable } from "../../src/dcasa/prompt";
import { analizar, enlacesDelPortalAjenos, type ContextoRevision } from "../../src/dcasa/salvaguardas";
import { CONFIG_POR_DEFECTO } from "../../src/config";
import { repiteLoUltimoDelBot } from "../../src/motor/conversacion";
import {
  ARMAN_LA_COTIZACION,
  conElEnlaceDelPortal,
  RegistroDelTurno,
  TRAEN_EL_PAGO_DEL_RESUMEN,
  VOLVER_A_COTIZAR_FECHA,
  VOLVER_A_COTIZAR_TARJETA,
} from "../../src/motor/herramientas";
import type { DefHerramienta } from "../../src/odoo/cliente";
import { crearMundo, type Mundo } from "../helpers/mundo";

const PORTAL = "https://tienda.example/my/orders/42?access_token=llave-inventada-123";
const OTRO_PORTAL = "https://tienda.example/my/orders/43?access_token=otra-llave-456";
const YAPPY = "https://link.yappy.com.pa/stc/PruebaInventada123";
const TOTAL = 52.75;

const RESULTADO_TARJETA = {
  estado: "listo",
  enlace: PORTAL,
  cotizacion: "S00042",
  total: TOTAL,
  total_texto: "$52.75",
  envio_incluido: true,
  frase_para_el_cliente: `Para pagar con tarjeta, abra este enlace de su pedido S00042: ${PORTAL} Ahí verá el total, $52.75 (con el envío), y el botón para pagar con su tarjeta.`,
  instruccion: "Dale la frase con el enlace tal cual (no lo cambies, no lo acortes y no escribas otro).",
};
const def = (nombre: string, descripcion: string): DefHerramienta => ({
  nombre,
  descripcion,
  parametros: { type: "object", properties: { cotizacion: { type: "string", description: "Número de la cotización" } } },
});
const DEF_TARJETA = def("pagar_con_tarjeta", "Solo si el cliente quiere pagar con tarjeta: el enlace de SU cotización, con el envío.");
const DEF_ENLACE = def("enlace_de_pago", "El enlace de pago de Yappy y el total de la cotización de esta conversación.");
const DEF_FECHA: DefHerramienta = {
  nombre: "anotar_fecha_de_pago",
  descripcion: "Si el cliente quiere pagar más adelante: anota esa fecha en su cotización.",
  parametros: { type: "object", properties: { fecha: { type: "string", description: "AAAA-MM-DD" } }, required: ["fecha"] },
};

function conTarjeta(m: Mundo, resultado: unknown = RESULTADO_TARJETA) {
  m.odoo.defs = [...m.odoo.defs, DEF_TARJETA];
  m.odoo.manejadores.pagar_con_tarjeta = () => resultado;
}

const ctx = (extra: Partial<ContextoRevision> = {}): ContextoRevision => ({ preciosProducto: new Set(), cifrasConocidas: new Set([TOTAL]), ...extra });
const graves = (texto: string, extra: Partial<ContextoRevision> = {}) => analizar(texto, ctx(extra)).graves.map((g) => `${g.tipo}:${g.detalle}`);
const vistoPorElModelo = (m: Mundo) => JSON.stringify((m.modelo.doGenerateCalls.at(-1)?.prompt ?? []).filter((p) => p.role === "tool"));
const veces = (textos: string[], frase: string) => textos.filter((t) => t.includes(frase)).length;

describe("3.4: el mismo texto no sale dos veces seguidas", () => {
  const filas = (...f: [string, string][]) => f.map(([rol, texto]) => ({ rol: rol as "bot" | "cliente", texto }));

  it("repiteLoUltimoDelBot: lo que el bot acaba de mandar, seguido y sin mayúsculas ni espacios de más", () => {
    const historia = filas(["cliente", "hola"], ["bot", "¡Hola! Soy el asistente."], ["bot", "Con gusto, ¿qué talla busca?"]);
    expect(repiteLoUltimoDelBot(["Con gusto, ¿qué talla busca?"], historia)).toBe(true);
    expect(repiteLoUltimoDelBot(["con gusto,   ¿qué talla  busca?"], historia)).toBe(true);
    expect(repiteLoUltimoDelBot(["¡Hola! Soy el asistente.", "Con gusto, ¿qué talla busca?"], historia)).toBe(true);
    // Otra cosa, o lo mismo después de que el cliente volvió a escribir, sí sale.
    expect(repiteLoUltimoDelBot(["Con gusto, ¿para qué peso?"], historia)).toBe(false);
    expect(repiteLoUltimoDelBot(["Con gusto, ¿qué talla busca?"], [...historia, ...filas(["cliente", "¿y de nuevo?"])])).toBe(false);
    expect(repiteLoUltimoDelBot([], historia)).toBe(false);
  });

  it("el cliente escribe mientras el bot piensa y el turno siguiente contesta lo mismo: sale una sola vez", async () => {
    const m = crearMundo();
    const g = m.guion([
      { texto: "Con gusto, ¿qué talla busca?", alGenerar: async () => void (await m.escribir("pañales")) },
      { texto: "Con gusto, ¿qué talla busca?" },
    ]);
    await m.conversar("hola");
    await m.pasar(16_000);
    expect(g.doGenerateCalls.length).toBe(2);
    expect(veces(m.canal.textos, "¿qué talla busca?")).toBe(1);
  });

  it("el seguimiento que repite lo último del bot no sale", async () => {
    const m = crearMundo();
    m.guion([{ texto: "Con gusto. ¿Desea que le arme la cotización?" }]);
    await m.conversar("¿tienen pañales talla M?");
    const ultimo = m.ahora();
    const antes = m.canal.textos.length;
    await m.pasar(5 * 3600_000);
    m.guion([{ texto: "Con gusto. ¿Desea que le arme la cotización?" }]);
    const r = await m.motor.seguimiento({ conversacion_id: 12, numero: 1, contexto: { interes: "pañales", ultimo_mensaje_ts: new Date(ultimo).toISOString() } });
    expect(r).toMatchObject({ ok: true, resultado: "descartado" });
    expect(m.canal.textos.length).toBe(antes);
  });
});

describe("3.4: un envío que quizás sí salió no se reintenta", () => {
  it("la respuesta del bot: no se vuelve a mandar ni a generar, una persona lo revisa y la bienvenida no se repite", async () => {
    const m = crearMundo();
    const g = m.guion([{ texto: "Claro, le ayudo." }, { texto: "Con gusto, aquí sigo." }]);
    m.canal.dudoso = 1; // le llegó al cliente, pero el canal no contestó a tiempo
    await m.conversar("hola");
    const bienvenida = m.canal.salidas[0].burbujas[0];
    await m.pasar(61_000);
    await m.pasar(301_000);
    expect(g.doGenerateCalls.length).toBe(1);
    expect(veces(m.canal.textos, "Claro, le ayudo.")).toBe(1);
    const avisos = m.odoo.de("pasar_a_vendedora");
    expect(avisos).toHaveLength(1);
    expect(String(avisos[0].args.motivo)).toMatch(/No se sabe si la respuesta del asistente le llegó/);
    // Lo que escriba después no trae otra vez la bienvenida (quizás ya la vio).
    await m.motor.fijarEstado({ estado: "bot" });
    await m.conversar("¿sigue ahí?");
    expect(veces(m.canal.textos, bienvenida)).toBe(1);
  });

  it("un mensaje de Odoo (el recordatorio de pago) con el mismo id_envio no sale dos veces", async () => {
    const m = crearMundo();
    m.guion([{ texto: "Con gusto." }]);
    await m.conversar("hola");
    m.canal.dudoso = 1;
    const recordatorio = { id_envio: "odoo-msg-77", autor: "bot" as const, texto: "Le escribo por su pedido S00042: el total es $52.75." };
    await expect(m.motor.enviarVendedora(recordatorio)).rejects.toThrow(/No se sabe si este mensaje le llegó/);
    await expect(m.motor.enviarVendedora(recordatorio)).rejects.toBeInstanceOf(EnvioDudosoError);
    expect(veces(m.canal.textos, "Le escribo por su pedido S00042")).toBe(1);
    // Otro mensaje, con su propio id_envio, sale normal.
    await m.motor.enviarVendedora({ id_envio: "odoo-msg-78", autor: "bot", texto: "Otro aviso." });
    expect(veces(m.canal.textos, "Otro aviso.")).toBe(1);
  });

  it("un fallo que seguro no salió sí se reintenta (como siempre)", async () => {
    const m = crearMundo();
    m.guion([{ texto: "Claro, le ayudo." }]);
    m.canal.fallar = 2;
    await m.conversar("hola");
    await m.pasar(61_000);
    expect(veces(m.canal.textos, "Claro, le ayudo.")).toBe(1);
    expect(m.odoo.de("pasar_a_vendedora")).toHaveLength(0);
  });

  describe("el puente de WhatsApp por QR dice cuándo no se sabe", () => {
    const WA_TOKEN = "token-compartido-con-el-puente-0123456789";
    const adaptador = crearWhatsappQr({ fetch: async () => new Response("") });
    const env = (fetch: () => Promise<Response>) => ({ WA_TOKEN, PUENTE: { fetch } }) as unknown as Env;
    const enviar = (e: Env) => adaptador.enviar("whatsapp_qr", { para: "50760000000", burbujas: ["Uno"], medios: [] }, e).catch((x) => x);

    it("el contenedor no contestó (502) o el puente no respondió: dudoso", async () => {
      expect(await enviar(env(async () => Response.json({ error: "El contenedor no contestó: conexión cortada" }, { status: 502 })))).toBeInstanceOf(EnvioDudosoError);
      expect(await enviar(env(async () => Promise.reject(new Error("se cortó la conexión"))))).toBeInstanceOf(EnvioDudosoError);
    });

    it("un error que dice que no salió, o la configuración que falta, no es dudoso", async () => {
      for (const r of [new Response("tope", { status: 429 }), Response.json({ ok: false, ids: [], enviados: { chunks: 0, medios: 0 } }, { status: 502 })]) {
        const e = await enviar(env(async () => r));
        expect(e).toBeInstanceOf(Error);
        expect(e).not.toBeInstanceOf(EnvioDudosoError);
      }
      const sinPuente = await adaptador.enviar("whatsapp_qr", { para: "50760000000", burbujas: ["Uno"], medios: [] }, { WA_TOKEN } as Env).catch((x) => x);
      expect(sinPuente).not.toBeInstanceOf(EnvioDudosoError);
    });
  });
});

describe("la cotización lleva siempre el envío: el respaldo viene de la herramienta que lo puso", () => {
  it("enlace_de_pago que sumó el envío solo: su respaldo_envio llega a la guardia y el modelo no lo ve", async () => {
    const m = crearMundo({ config: { enlace_pago_yappy: YAPPY } });
    m.odoo.defs = [...m.odoo.defs, DEF_ENLACE];
    m.odoo.manejadores.enlace_de_pago = () => ({
      estado: "listo",
      enlace: YAPPY,
      cotizacion: "S00042",
      total: TOTAL,
      total_texto: "$52.75",
      resumen_para_el_cliente: "Su pedido S00042:\n• 1 × Pañal inventado: $49.25\n• Envío a domicilio: Pueblo Simulado: $3.50\nTotal: $52.75",
      frase_para_el_cliente: `El total de su pedido (S00042) es $52.75. Para pagar con Yappy, abra este enlace: ${YAPPY}`,
      respaldo_envio: { lugares: [{ nombres: ["Envío a domicilio: Pueblo Simulado", "Pueblo Simulado"], normal: 3.5, final: null, ahorro: null, gratis: false, condicional: false, minimo: null, compra: null, cargos: [], lleva_itbms: false }], total: TOTAL },
    });
    m.guion([{ llamadas: [{ nombre: "enlace_de_pago", args: {} }] }, { texto: `El envío a Pueblo Simulado es de $3.50 y el total de su pedido es $52.75. Para pagar con Yappy, abra este enlace: ${YAPPY}` }]);
    await m.conversar("dale, ¿cómo pago?");
    expect(vistoPorElModelo(m)).not.toContain("respaldo_envio");
    const dicho = m.canal.textos.join("\n");
    expect(dicho).toContain("$3.50");
    expect(dicho).toContain(YAPPY);
  });

  it("envio_por_agencia arma la cotización como agregar_envio: trae el pago del resumen y cuenta como cotizar", () => {
    expect([...ARMAN_LA_COTIZACION]).toEqual(expect.arrayContaining(["cotizar", "agregar_envio", "envio_por_agencia"]));
    expect([...TRAEN_EL_PAGO_DEL_RESUMEN]).toEqual(expect.arrayContaining(["cotizar", "agregar_envio", "envio_por_agencia"]));
  });
});

describe("con tarjeta: el enlace de SU cotización, solo de pagar_con_tarjeta", () => {
  it("está en el contrato y en el prompt (Yappy primero; nunca un enlace a mano)", () => {
    for (const n of ["pagar_con_tarjeta", "envio_por_agencia", "anotar_fecha_de_pago"]) expect(HERRAMIENTAS_DEL_CONTRATO).toContain(n);
    const p = promptEstable(CONFIG_POR_DEFECTO);
    expect(p).toContain("si pide pagar con tarjeta, llama a pagar_con_tarjeta");
    expect(p).toContain("Con tarjeta, solo el enlace de pagar_con_tarjeta.");
  });

  it("conElEnlaceDelPortal: https con su llave de acceso pasa y queda anotado; otro no llega al modelo", () => {
    const reg = new RegistroDelTurno();
    expect(conElEnlaceDelPortal(RESULTADO_TARJETA, reg)).toBe(RESULTADO_TARJETA);
    expect(reg.enlacesPortal).toEqual([PORTAL]);
    for (const enlace of ["http://tienda.example/my/orders/42?access_token=x", "https://tienda.example/my/orders/42", "no es un enlace", 42]) {
      const otro = new RegistroDelTurno();
      expect(conElEnlaceDelPortal({ ...RESULTADO_TARJETA, enlace }, otro)).toMatchObject({ estado: "sin_enlace" });
      expect(otro.enlacesPortal).toEqual([]);
    }
    // Sin enlace (sin tarjeta, sin envío…) pasa tal cual.
    expect(conElEnlaceDelPortal({ estado: "sin_tarjeta" }, new RegistroDelTurno())).toEqual({ estado: "sin_tarjeta" });
  });

  it("la guardia: un enlace del portal que no dio pagar_con_tarjeta en este turno no sale; el de un producto, sí", () => {
    expect(enlacesDelPortalAjenos(`Pague aquí: ${PORTAL}`, [PORTAL])).toEqual([]);
    expect(enlacesDelPortalAjenos(`Pague aquí: ${OTRO_PORTAL}.`, [PORTAL])).toEqual([OTRO_PORTAL]);
    expect(enlacesDelPortalAjenos("Pague aquí: https://tienda.example/my/invoices/9")).toEqual(["https://tienda.example/my/invoices/9"]);
    expect(enlacesDelPortalAjenos("Pague aquí: https://tienda.example/shop/payment")).toEqual(["https://tienda.example/shop/payment"]);
    // El enlace único de la compra: solo el que dio la herramienta en este turno.
    const compra = `https://tienda.example/mi-compra/12/${"0a1b2c3d".repeat(4)}`;
    expect(enlacesDelPortalAjenos(`Pague aquí: ${compra}`)).toEqual([compra]);
    expect(enlacesDelPortalAjenos(`Pague aquí: ${compra}`, [compra])).toEqual([]);
    expect(enlacesDelPortalAjenos("Véalo aquí: https://tienda.example/shop/panal-talla-m-12")).toEqual([]);
    expect(graves(`Pague con tarjeta aquí: ${OTRO_PORTAL}`, { enlacesPortal: [PORTAL] })).toContain(`enlace_de_pago:${OTRO_PORTAL}`);
    expect(graves(`Pague con tarjeta aquí: ${PORTAL}`, { enlacesPortal: [PORTAL] })).toEqual([]);
    // Una persona del equipo sí puede compartir el enlace de una cotización desde Odoo.
    expect(graves(`Aquí su cotización: ${OTRO_PORTAL}`, { escribePersona: true })).toEqual([]);
  });

  it("en el chat: el enlace de la herramienta sale tal cual; uno escrito por la IA, no", async () => {
    const m = crearMundo();
    conTarjeta(m);
    m.guion([{ llamadas: [{ nombre: "pagar_con_tarjeta", args: {} }] }, { texto: RESULTADO_TARJETA.frase_para_el_cliente }]);
    await m.conversar("¿puedo pagar con tarjeta?");
    expect(m.canal.textos.join("\n")).toContain(PORTAL);

    const otra = crearMundo();
    otra.guion([{ texto: `Claro, pague con tarjeta aquí: ${OTRO_PORTAL}` }, { texto: `Claro, pague con tarjeta aquí: ${OTRO_PORTAL}` }]);
    await otra.conversar("¿puedo pagar con tarjeta?");
    expect(otra.canal.textos.join("\n")).not.toContain("access_token");
  });

  it("si cambió el pedido después de cotizar, ni la tarjeta ni la fecha de pago van hasta volver a cotizar", async () => {
    const m = crearMundo();
    conTarjeta(m);
    m.guion([{ llamadas: [{ nombre: "cotizar", args: { lineas: [{ codigo: "CAMA-Q-001", cantidad: 1 }] } }] }, { texto: "Listo, ahí va su cotización." }]);
    await m.conversar("cotíceme la cama");
    m.guion([
      { llamadas: [{ nombre: "pagar_con_tarjeta", args: {} }] },
      { llamadas: [{ nombre: "cotizar", args: { lineas: [{ codigo: "CAMA-Q-001", cantidad: 2 }] } }] },
      { llamadas: [{ nombre: "pagar_con_tarjeta", args: {} }] },
      { texto: RESULTADO_TARJETA.frase_para_el_cliente },
    ]);
    await m.conversar("mejor 2, y pago con tarjeta");
    const llamadas = m.odoo.llamadas.map((l) => l.nombre).filter((n) => n === "cotizar" || n === "pagar_con_tarjeta");
    expect(llamadas).toEqual(["cotizar", "cotizar", "pagar_con_tarjeta"]);
    expect(JSON.stringify(m.modelo.doGenerateCalls[1].prompt)).toContain("volver_a_cotizar");
    expect(VOLVER_A_COTIZAR_TARJETA.instruccion).toContain("llama otra vez a pagar_con_tarjeta");

    const f = crearMundo();
    f.odoo.defs = [...f.odoo.defs, DEF_FECHA];
    f.odoo.manejadores.anotar_fecha_de_pago = () => ({ estado: "anotada", cotizacion: "S00042", frase_para_el_cliente: "Con gusto, le dejo anotado su pedido." });
    f.guion([{ llamadas: [{ nombre: "cotizar", args: { lineas: [{ codigo: "CAMA-Q-001", cantidad: 1 }] } }] }, { texto: "Listo, ahí va su cotización." }]);
    await f.conversar("cotíceme la cama");
    f.guion([{ llamadas: [{ nombre: "anotar_fecha_de_pago", args: { fecha: "2026-12-15" } }] }, { texto: "Con gusto." }]);
    await f.conversar("mejor 2, y le pago en la quincena");
    expect(f.odoo.de("anotar_fecha_de_pago")).toHaveLength(0);
    expect(VOLVER_A_COTIZAR_FECHA.instruccion).toContain("No anotes la fecha");
  });
});

describe("el prompt: cerrar con «sí» o «dale», contra entrega y la quincena (3.3 y 3.6)", () => {
  const p = promptEstable(CONFIG_POR_DEFECTO);

  it("con «sí», «dale» o «¿cómo pago?» después del resumen: el total y el enlace en el mismo mensaje", () => {
    expect(p).toContain("si después del resumen dice «sí», «dale», «listo» o «¿cómo pago?», llama a enlace_de_pago y haz lo que diga: si devuelve falta_ubicacion o confirmar_ubicacion, mándale solo su frase (el enlace para marcar su casa en el mapa va antes del pago; tú no le pidas la ubicación por tu cuenta); si dice que falta confirmar, mándale ese resumen y espera su sí; si devuelve el enlace, dale en ese mismo mensaje su frase con el total y el enlace, sin otra pregunta antes");
    expect(p).toContain("Cliente: dale\nTú (después del resumen, con enlace_de_pago en ese mismo turno): [frase_para_el_cliente con el total y el enlace]");
  });

  it("contra entrega no: se paga antes, con el enlace", () => {
    expect(p).toContain("Si pide pagar contra entrega: aquí el pedido se paga antes: dale el total y el enlace con enlace_de_pago.");
  });

  it("la quincena: pagar ya o ese día, se anota la fecha y nunca se pide un abono", () => {
    expect(p).toContain("ofrécele hacerlo ya o ese día");
    expect(p).toContain("llama a anotar_fecha_de_pago");
    expect(p).toContain("No hay apartado ni abono: nunca le pidas un abono.");
  });

  it("el correo después del comprobante es opcional y no frena nada (1.7)", () => {
    expect(p).toContain("pídele su correo para mandarle el comprobante de compra (es opcional: si no lo da, no insistas; nada espera por él)");
  });
});
