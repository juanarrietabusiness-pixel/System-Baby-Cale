// El examen de Caleb: cada caso es un chat real (sin datos de la clienta) parado en el momento en que Caleb tenía que contestar.
//
// Por cada caso:
//   1. Se REPITE la historia por el camino de verdad (el webhook del puente, el Worker real, el Odoo real), con la IA guionada: la
//      clienta escribe lo que escribió, Caleb «contesta» lo que contestó y los «pasos» del caso (llamadas a las herramientas de verdad)
//      dejan Odoo como estaba: la cotización, el envío, el enlace de pago.
//   2. Se deja el historial de la conversación EXACTAMENTE como fue el chat, con sus horas.
//   3. Se EXAMINA: llega el mensaje de la clienta (o vence el seguimiento) y contesta la IA de verdad, con el mismo código de producción.
//   4. Se guarda lo que salió: las burbujas, las herramientas, el modelo, los tokens y cómo quedó Odoo. Lo califica `calificar.mjs`.
//
// Lo corre scripts/examen_caleb.sh (no `npm test`). No le escribe a nadie: el «WhatsApp» es el puente de mentira de la integración.

import { mkdirSync, readFileSync, readdirSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { afterAll, beforeAll, describe, it } from "vitest";
import { celularNuevo, dormir } from "../test/integracion/ayuda";
import { Escena } from "../test/integracion/escena";
import { costoDe, ponerLaIa, type PasoDelGuion } from "./ia";

type Llamada = { nombre: string; args?: Record<string, unknown> };
interface Entrada {
  quien: "cliente" | "caleb" | "equipo" | "sistema";
  texto: string;
  /** Solo en una entrada de Caleb: las herramientas que hay que llamar ANTES de ese texto para que Odoo quede como en el chat real. */
  pasos?: Llamada[];
  /** Cuántas horas antes del momento del examen se escribió (si no, va justo antes del mensaje que le sigue). */
  hace_horas?: number;
}
interface Caso {
  id: string;
  tema: string;
  historia: Entrada[];
  estado?: {
    horas_desde_el_ultimo_mensaje?: number;
    /** Lo que pasó antes de la parte del chat que se ve (la cotización, el envío, el enlace): se repite igual que la historia,
     *  con sus herramientas, pero no queda en el historial que lee el modelo. */
    antes?: Entrada[];
    /** Lo que solo se puede dejar desde Odoo: "venta_confirmada" (ya compró), "otro_dia_hoy" (se le prometió escribirle hoy). */
    odoo?: string[];
  };
  examen: {
    tipo: "respuesta" | "seguimiento";
    cliente: string[];
    /** El chat se deja como quedó, sin quitar la pausa: se mira si Caleb calla cuando una persona del equipo lleva el chat. */
    natural?: boolean;
    ensayo?: Llamada[];
  };
  nombre?: string;
}

const DIR = new URL(".", import.meta.url).pathname;
const SALIDA = process.env.EXAMEN_SALIDA ?? join(DIR, "salida");
const CORRIDA = Number(process.env.EXAMEN_CORRIDA ?? 1);
const MODO = process.env.EXAMEN_MODO === "real" ? "real" : "ensayo";
const TOPE_USD = Number(process.env.EXAMEN_TOPE_USD ?? 8);
const SOLO = (process.env.EXAMEN_CASOS ?? "").split(",").map((s) => s.trim()).filter(Boolean);
const HORA = 3600_000;
const KV_QUE_SE_MIRAN = ["sin_seguimiento", "no_escribir", "pesos_del_bebe", "cotizado_el", "bienvenida", "catalogo_visto"];

function cargarCasos(): Caso[] {
  const dir = join(DIR, "casos");
  const todos = readdirSync(dir)
    .filter((f) => f.endsWith(".json"))
    .sort()
    .flatMap((f) => JSON.parse(readFileSync(join(dir, f), "utf8")) as Caso[]);
  // EXAMEN_CASOS: ids de casos y/o grupos «tema:<tema>» (p. ej. «tema:regla,paga-el-8-de-enero»).
  return SOLO.length ? todos.filter((c) => SOLO.includes(c.id) || SOLO.includes(`tema:${c.tema}`)) : todos;
}

describe(`Examen de Caleb · corrida ${CORRIDA} · ${MODO}`, () => {
  const e = new Escena();
  let ia: ReturnType<typeof ponerLaIa>;
  let gastado = 0;

  beforeAll(async () => {
    await e.iniciar();
    mkdirSync(join(SALIDA, `c${CORRIDA}`), { recursive: true });
    const [antes] = await e.admin.buscar("dcasa.juan.ajustes", [], ["modelo_rapido", "modelo_inteligente"]);
    if (process.env.EXAMEN_SOLO_RAPIDO === "1") {
      // Todo el examen con el modelo económico (en vivo, las objeciones y los seguimientos van al «inteligente»).
      await e.admin.escribir("dcasa.juan.ajustes", [antes.id], { modelo_inteligente: antes.modelo_rapido });
    }
    const [ahora] = await e.admin.buscar("dcasa.juan.ajustes", [], ["modelo_rapido", "modelo_inteligente"]);
    writeFileSync(join(SALIDA, `c${CORRIDA}`, "_modelos.json"), JSON.stringify({ en_vivo: { rapido: antes.modelo_rapido, inteligente: antes.modelo_inteligente }, en_este_examen: { rapido: ahora.modelo_rapido, inteligente: ahora.modelo_inteligente } }));
    ia = ponerLaIa(); // encima del doble de IA de la integración
  });
  afterAll(async () => {
    await e.cerrar();
  });

  const objeto = (celular: string) => e.w.cluster.conversaciones.get(`whatsapp_qr:${celular}`);
  const sql = (celular: string, consulta: string, ...b: unknown[]) => objeto(celular)!.ctx.storage.sql.exec(consulta, ...b).toArray();
  const kv = (celular: string, k: string, v: string | number | null) =>
    v === null ? sql(celular, "DELETE FROM kv WHERE k = ?", k) : sql(celular, "INSERT INTO kv (k, v) VALUES (?, ?) ON CONFLICT(k) DO UPDATE SET v = excluded.v", k, String(v));

  /** Caleb vuelve a atender (en el chat real contestó en este punto): la pausa por lo que escribió el equipo ya pasó. */
  async function despausar(celular: string): Promise<void> {
    if (!objeto(celular)) return;
    const c = await e.conversacionDe(celular);
    if (c && (c.estado !== "bot" || c.pausada_hasta)) {
      await e.admin.escribir("dcasa.conversacion", [c.id], { estado: "bot", pausada_hasta: false });
      await e.w.quieta(celular, 30_000).catch(() => {});
    }
    for (const k of ["pausa_hasta", "odoo_pausa_hasta", "persona_escribio", "cortesia_hasta", "descanso_hasta", "devuelta_el"]) kv(celular, k, null);
    kv(celular, "odoo_estado", "bot");
    kv(celular, "odoo_bot_activo", "1");
  }

  /** Corre código dentro de Odoo sobre la conversación (una acción de servidor): así el examen usa las mismas funciones que el
   *  cron de producción para decidir si toca un seguimiento, en vez de decidirlo por su cuenta. Devuelve lo que deje en `infos`. */
  let modeloConversacion = 0;
  async function enOdoo(conversacionId: number, codigo: string): Promise<Record<string, any>> {
    if (!modeloConversacion) modeloConversacion = (await e.admin.buscar("ir.model", [["model", "=", "dcasa.conversacion"]], ["id"]))[0].id;
    const id = await e.admin.llamar<number>("ir.actions.server", "create", [{ name: "Examen de Caleb", model_id: modeloConversacion, state: "code", code: codigo }]);
    const r = await e.admin.llamar<any>("ir.actions.server", "run", [[id]], { context: { active_model: "dcasa.conversacion", active_id: conversacionId, active_ids: [conversacionId] } });
    return r?.infos ?? {};
  }

  const ESTADOS_DE_ODOO: Record<string, string> = {
    // Ya compró: su cotización quedó como venta confirmada (lo que hace el equipo al validar el pago).
    venta_confirmada: `
orden = env['sale.order'].sudo().search([('partner_id', 'child_of', conv.partner_id.commercial_partner_id.id)], order='id desc', limit=1)
if orden and orden.state != 'sale':
    orden.action_confirm()
infos['venta'] = orden.state if orden else 'sin cotización'`,
    // Se le prometió escribirle hoy («compro el viernes»): el día anotado es el de hoy.
    otro_dia_hoy: `
conv.write({'escribirle_el': (ahora - datetime.timedelta(hours=5)).date(), 'escribirle_desde': ahora - h, 'seguimientos_enviados': 0, 'ultimo_seguimiento_en': False})`,
  };

  /** El seguimiento, como en producción: pasan las horas del caso, Odoo programa y decide (`_motivo_sin_seguimiento`) y, si toca, se lo
   *  pide al Worker, que redacta con la IA o lo descarta. */
  async function seguimientoComoEnProduccion(caso: Caso, celular: string, conversacionId: number): Promise<Record<string, any>> {
    const horas = caso.estado?.horas_desde_el_ultimo_mensaje ?? 5;
    for (const k of ["pausa_hasta", "odoo_pausa_hasta", "cortesia_hasta", "descanso_hasta", "persona_escribio", "devuelta_el"]) {
      const [f] = sql(celular, "SELECT v FROM kv WHERE k = ?", k);
      const n = f ? Number(f.v) : NaN;
      if (Number.isFinite(n) && n > 1e12) kv(celular, k, n - horas * HORA); // pasaron las horas: lo que tenía hora, la tiene de entonces
    }
    const extra = (caso.estado?.odoo ?? []).map((n) => ESTADOS_DE_ODOO[n] ?? "").join("\n");
    return enOdoo(conversacionId, `
conv = record.sudo()
infos = {}
ahora = datetime.datetime.now().replace(microsecond=0)
h = datetime.timedelta(hours=${horas})
ajustes = env['dcasa.juan.ajustes'].obtener()
v = {}
if conv.ultima_actividad:
    v['ultima_actividad'] = ahora - h
if conv.ultimo_mensaje_cliente:
    v['ultimo_mensaje_cliente'] = ahora - h - datetime.timedelta(seconds=30)
if conv.pausada_hasta:
    v['pausada_hasta'] = conv.pausada_hasta - h
if conv.traspaso_sin_atender_desde:
    v['traspaso_sin_atender_desde'] = conv.traspaso_sin_atender_desde - h
conv.write(v)
conv._normalizar_pausa()
${extra}
conv._programar_seguimiento()
proximo = conv.seguimiento_proximo
infos['ahora'] = str(ahora)
infos['estado'] = conv.estado
infos['ultimo_autor'] = conv.ultimo_mensaje_autor
infos['oportunidad'] = bool(conv.oportunidad_id)
infos['motivo_de_odoo'] = conv._motivo_sin_seguimiento(ahora, ajustes) or ''
infos['proximo'] = str(proximo or '')
infos['toca_segun_odoo'] = bool(proximo) and proximo <= ahora + datetime.timedelta(seconds=90)
if infos['toca_segun_odoo']:
    infos['pedido_al_worker'] = bool(conv._intentar_seguimiento(ahora, ajustes))
action = {'type': 'ir.actions.act_window_close', 'infos': infos}
`);
  }

  /** Los datos del día tal como los ve Caleb (tallas, precios, existencias, combos): el calificador comprueba contra esto. */
  async function sondaDeDatos(): Promise<void> {
    const celular = celularNuevo();
    ia.estado.delGuion = [];
    ia.estado.largoDelGuion = 30_000;
    ia.guionar([
      { llamadas: [{ nombre: "tallas_de_hoy" }] },
      { llamadas: [{ nombre: "kits_vigentes" }] },
      { llamadas: [{ nombre: "buscar_productos", args: { consulta: "toallitas", limite: 8 } }] },
      { llamadas: [{ nombre: "horario_y_tienda" }] },
      { texto: "Listo." },
    ]);
    await e.w.cliente(celular, "Hola", { nombre: "Sonda" });
    await e.w.quieta(celular, 90_000);
    writeFileSync(join(SALIDA, `c${CORRIDA}`, "_datos.json"), JSON.stringify({ fecha: new Date().toISOString(), herramientas: ia.estado.delGuion }, null, 1));
    ia.estado.largoDelGuion = 700;
  }

  async function repetirLaHistoria(caso: Caso, celular: string, nombre: string): Promise<string[]> {
    const avisos: string[] = [];
    const h = [...(caso.estado?.antes ?? []), ...caso.historia];
    const turno = async (dice: string[], contesta: Entrada[]) => {
      await despausar(celular);
      const pasos: PasoDelGuion[] = contesta.flatMap((c) => (c.pasos ?? []).map((p) => ({ llamadas: [p] })));
      ia.guionar([...pasos, { texto: contesta.map((c) => c.texto).join("\n\n") }]);
      for (const t of dice) await e.w.cliente(celular, t, { nombre });
      await e.w.quieta(celular, 120_000);
      if (ia.estado.paso < ia.estado.guion.length) avisos.push(`el guion no se consumió entero en el turno de «${dice.at(-1)?.slice(0, 40)}» (${ia.estado.paso}/${ia.estado.guion.length})`);
    };
    let i = 0;
    while (i < h.length) {
      const x = h[i];
      if (x.quien === "sistema") {
        i++;
        continue;
      }
      if (x.quien === "caleb") {
        // Caleb sin un mensaje de la clienta antes (un resumen, un seguimiento, un aviso): lo «dice» tras un «Hola.» de la clienta que
        // después no queda en el historial. Así Odoo y el Worker saben que lo último lo escribió el asistente.
        await turno(["Hola."], [x]);
        i++;
        continue;
      }
      if (x.quien === "equipo") {
        await e.w.desdeElTelefono(celular, x.texto);
        await e.w.quieta(celular, 60_000);
        i++;
        continue;
      }
      const dice: string[] = [];
      while (i < h.length && (h[i].quien === "cliente" || h[i].quien === "sistema")) {
        if (h[i].quien === "cliente") dice.push(h[i].texto);
        i++;
      }
      const contesta: Entrada[] = [];
      while (i < h.length && (h[i].quien === "caleb" || h[i].quien === "sistema")) {
        if (h[i].quien === "caleb") contesta.push(h[i]);
        i++;
      }
      if (contesta.length) {
        await turno(dice, contesta);
      } else {
        // Nadie de Caleb contestó aquí en el chat real (lo llevaba el equipo): se queda callado.
        if (objeto(celular)) kv(celular, "pausa_hasta", Date.now() + HORA);
        ia.guionar([{ texto: "Con gusto." }]);
        for (const t of dice) await e.w.cliente(celular, t, { nombre });
        await e.w.quieta(celular, 90_000);
      }
    }
    return avisos;
  }

  /** Deja el historial que verá el modelo tal como fue el chat real, con sus horas. */
  function reponerElHistorial(caso: Caso, celular: string, datos: Record<string, string>): { ultimoCliente: number | null } {
    const filas = caso.historia.filter((x) => x.quien !== "sistema").map((x) => ({
      rol: x.quien === "cliente" ? "cliente" : x.quien === "equipo" ? "vendedora" : "bot",
      texto: x.texto.replace(/\{(pedido|total|enlace)\}/g, (_, k) => datos[k] ?? ""),
      ts: x.hace_horas === undefined ? null : Date.now() - x.hace_horas * HORA,
    }));
    if (!objeto(celular) || filas.length === 0) return { ultimoCliente: null };
    const fin = Date.now() - (caso.estado?.horas_desde_el_ultimo_mensaje ?? 0) * HORA - 20_000;
    for (let k = filas.length - 1; k >= 0; k--) {
      if (filas[k].ts === null) filas[k].ts = k === filas.length - 1 ? fin : (filas[k + 1].ts as number) - 75_000;
    }
    sql(celular, "DELETE FROM mensajes");
    let ultimoCliente: number | null = null;
    filas.forEach((f, k) => {
      if (f.rol === "cliente") ultimoCliente = f.ts;
      sql(celular, "INSERT INTO mensajes (id_mensaje, rol, texto, adjuntos, ts, pendiente, modelo, contexto) VALUES (?, ?, ?, NULL, ?, 0, NULL, NULL)", f.rol === "cliente" ? `EX.${celular}.${k}` : null, f.rol, f.texto, f.ts);
    });
    if (ultimoCliente !== null) kv(celular, "ultimo_cliente_ts", ultimoCliente);
    return { ultimoCliente };
  }

  async function comoQuedoOdoo(celular: string, desdeMensajeId: number) {
    const c = await e.conversacionDe(celular);
    if (!c) return null;
    const mensajes = await e.mensajesDe(celular);
    const avisos = mensajes.filter((m) => m.tipo === "aviso" && m.id > desdeMensajeId).map((m) => String(m.texto).slice(0, 400));
    const partner = Array.isArray(c.partner_id) ? c.partner_id[0] : null;
    const ordenes = partner ? await e.admin.buscar("sale.order", [["partner_id", "=", partner]], ["name", "state", "amount_total", "order_line"], { order: "id" }) : [];
    const lineas = ordenes.length ? await e.admin.buscar("sale.order.line", [["order_id", "in", ordenes.map((o) => o.id)]], ["order_id", "name", "product_uom_qty", "price_total"]) : [];
    return {
      estado: c.estado,
      pausada: !!c.pausada_hasta,
      oportunidad: Array.isArray(c.oportunidad_id) ? c.oportunidad_id[1] : null,
      avisos,
      ordenes: ordenes.map((o) => ({
        nombre: o.name,
        estado: o.state,
        total: o.amount_total,
        lineas: lineas.filter((l) => l.order_id[0] === o.id).map((l) => ({ nombre: String(l.name).split("\n")[0], cantidad: l.product_uom_qty, total: l.price_total })),
      })),
    };
  }

  it("corre los casos", async () => {
    await sondaDeDatos();
    const casos = cargarCasos();
    for (const caso of casos) {
      const inicio = Date.now();
      const celular = celularNuevo();
      const nombre = caso.nombre ?? "Ana";
      const r: Record<string, any> = { id: caso.id, tema: caso.tema, corrida: CORRIDA, modo: MODO, fecha: new Date().toISOString(), tipo: caso.examen.tipo, avisos: [], burbujas: [], llamadas: [] };
      try {
        if (gastado > TOPE_USD) throw new Error(`se alcanzó el tope de gasto de esta corrida (${TOPE_USD} USD)`);
        ia.estado.delGuion = [];
        ia.estado.fallosDelGuion = [];
        r.avisos.push(...(await repetirLaHistoria(caso, celular, nombre)));
        r.avisos.push(...ia.estado.fallosDelGuion);
        r.preparacion = ia.estado.delGuion;
        // El número del pedido, su total y el enlace que salieron al armar el estado: así el historial dice lo mismo que Odoo.
        const armado = await comoQuedoOdoo(celular, 0);
        const orden = armado?.ordenes.at(-1);
        const enlace = /"enlace":"(https?:[^"]+)"/.exec(r.preparacion.filter((p: any) => p.nombre === "enlace_de_pago").map((p: any) => p.resultado).join(" "))?.[1];
        const datos = { pedido: orden?.nombre ?? "", total: orden ? `$${Number(orden.total).toFixed(2)}` : "", enlace: enlace ?? "" };
        const escrito = JSON.stringify(caso.historia);
        if ((/\{(pedido|total)\}/.test(escrito) && !datos.pedido) || (escrito.includes("{enlace}") && !datos.enlace)) r.avisos.push("el historial nombra un pedido o un enlace que no se armó");
        reponerElHistorial(caso, celular, datos);
        for (const p of r.preparacion) if (/"ok":false/.test(p.resultado)) r.avisos.push(`al repetir la historia, ${p.nombre} falló: ${p.resultado.slice(0, 200)}`);
        const antes = (await e.mensajesDe(celular)).at(-1)?.id ?? 0;
        r.odoo_antes = await comoQuedoOdoo(celular, 0);
        const enviosAntes = e.w.puente.envios.length;

        ia.estado.notasVistas = []; // solo las del turno que se examina
        ia.estado.correccionesVistas = [];
        // EXAMEN_TEXTO_ENSAYO: un archivo con lo que «contesta» el modelo en el ensayo (los borradores, separados por una línea «---»).
        // Sirve para pasarle a la guardia, gratis y con el catálogo del examen, un borrador que rechazó en una corrida de verdad.
        const textoDeEnsayo = MODO !== "real" && process.env.EXAMEN_TEXTO_ENSAYO ? readFileSync(process.env.EXAMEN_TEXTO_ENSAYO, "utf8").split(/\n---\n/).map((t) => t.trim()).filter(Boolean) : [];
        if (MODO === "real") ia.deVerdad();
        else if (textoDeEnsayo.length) ia.guionar(textoDeEnsayo.map((texto) => ({ texto })));
        else if (caso.examen.ensayo?.length) ia.guionar([...caso.examen.ensayo.map((p) => ({ llamadas: [p] })), { texto: "El total de su pedido es el de la cotización. Aquí puede pagar." }]);
        else ia.guionar([{ texto: caso.examen.tipo === "seguimiento" ? "Hola, ¿pudo revisar lo que le comenté? Quedo atento por aquí." : "Con gusto le ayudo. ¿Qué talla necesita?" }]);

        if (caso.examen.tipo === "respuesta" && !caso.examen.natural) await despausar(celular);
        if (caso.examen.tipo === "respuesta") {
          for (const t of caso.examen.cliente) await e.w.cliente(celular, t, { nombre });
          await e.w.quieta(celular, 300_000);
          await dormir(1500);
          await e.w.quieta(celular, 120_000);
        } else {
          const c = await e.conversacionDe(celular);
          if (!c) throw new Error("el caso de seguimiento no dejó una conversación en Odoo");
          r.seguimiento = await seguimientoComoEnProduccion(caso, celular, c.id);
          await dormir(1500);
          await e.w.quieta(celular, 300_000).catch(() => {});
          await dormir(1500);
          await e.w.quieta(celular, 120_000).catch(() => {});
          // Lo que el Worker le contestó a Odoo: «enviado» o «descartado», con su motivo (queda en una nota de la conversación).
          const notas = await e.admin.buscar("mail.message", [["model", "=", "dcasa.conversacion"], ["res_id", "=", c.id], ["body", "ilike", "Seguimiento n."]], ["body"], { order: "id desc", limit: 1 });
          r.seguimiento.resultado_del_worker = notas.length ? String(notas[0].body).replace(/<[^>]+>/g, "").slice(0, 300) : "";
        }

        r.burbujas = e.w.puente.envios.slice(enviosAntes).filter((x) => x.para === celular || x.para.includes(celular)).flatMap((x) => [...x.chunks, ...x.medios.map((m) => `[${m.tipo}${m.pie ? `: ${m.pie}` : ""}]`)]);
        r.llamadas = MODO === "real" ? ia.estado.llamadas : [];
        r.fallos_ia = MODO === "real" ? ia.estado.fallos : [];
        r.del_ensayo = MODO === "real" ? [] : ia.estado.delGuion.slice(r.preparacion.length);
        r.notas_del_codigo = ia.estado.notasVistas;
        r.correcciones_de_la_guardia = ia.estado.correccionesVistas;
        r.limites = ia.estado.limites;
        r.costo_usd = r.llamadas.reduce((s: number, l: any) => s + costoDe(l), 0);
        gastado += r.costo_usd;
        r.odoo = await comoQuedoOdoo(celular, antes);
        r.kv = objeto(celular) ? Object.fromEntries(sql(celular, `SELECT k, v FROM kv WHERE k IN (${KV_QUE_SE_MIRAN.map(() => "?").join(",")})`, ...KV_QUE_SE_MIRAN).map((f) => [f.k, String(f.v).slice(0, 200)])) : {};
        r.historial = objeto(celular) ? sql(celular, "SELECT rol, texto FROM mensajes ORDER BY ts, id").map((f) => ({ rol: f.rol, texto: String(f.texto).slice(0, 1500) })) : [];
      } catch (err) {
        r.error = String(err).slice(0, 600);
      }
      r.ms = Date.now() - inicio;
      ia.guionar([{ texto: "Con gusto." }]); // lo que llegue después (un recordatorio, una alarma tardía) no gasta
      writeFileSync(join(SALIDA, `c${CORRIDA}`, `${caso.id}.json`), JSON.stringify(r, null, 1));
      console.log(`[examen c${CORRIDA}] ${caso.id}: ${r.error ? `ERROR ${r.error}` : `${r.burbujas.length} burbuja(s), ${r.llamadas.length} llamada(s), $${(r.costo_usd ?? 0).toFixed(4)}`}${r.avisos.length ? ` · AVISOS ${r.avisos.length}` : ""} · ${Math.round(r.ms / 1000)} s`);
    }
    console.log(`[examen c${CORRIDA}] gasto estimado de la corrida: $${gastado.toFixed(3)}`);
  });
});
