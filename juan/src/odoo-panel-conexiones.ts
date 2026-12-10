// Las rutas de «Conexiones» del panel de Odoo (docs/JUAN_ODOO.md): el QR para vincular WhatsApp y reiniciar o desvincular el
// puente. Todas con `Authorization: Bearer <JUAN_WORKER_TOKEN>` (la comprueba rutas.ts antes de llegar aquí).
//
//   GET  /odoo/qr          → { ok, estado, qr, edad_s, vence_en_s }   el QR como imagen PNG (data URL); nada más
//   GET  /odoo/whatsapp-estado → la salud del puente (estado, memoria, procesador, colas, reconexiones, QR): solo números y
//                            palabras cortas; nunca el QR, una clave, la sesión ni un número de teléfono (2026-12-02)
//   POST /odoo/reiniciar   → { ok, mensaje }              el puente se apaga y vuelve; la sesión se conserva
//   POST /odoo/desvincular → { ok }                       cierra la sesión: hay que escanear un QR nuevo
//   GET  /odoo/whatsapp-apartados → { ok, total, apartados:[{id, llego_hace_min, apartado_hace_min, intentos, vencido}] }
//                            los mensajes de clientes que el puente apartó tras fallar 5 veces (2026-12-10): solo cuentas,
//                            nunca el mensaje ni el número
//   POST /odoo/reintentar-apartados → { ok, devueltos, vencidos, sin_lugar, quedan_apartados, pendientes, mensaje }
//                            vuelven a la cola del puente y Juan los recibe en la próxima vuelta (idempotente)
//
// El Worker habla con el puente por el service binding PUENTE (nunca por internet). El QR es una credencial en el aire mientras
// dure: JAMÁS se escribe en un registro (ni al éxito ni en un error), no se guarda y no se cachea (`cache-control: no-store`).
// Los errores dicen solo el estado HTTP y un texto corto, nunca el cuerpo que contestó el puente.

import type { Env } from "./env";
import { esObjeto, fallo, respuesta } from "./odoo-panel-comun";
import { tokenParaCabecera } from "./seguridad";

const PREFIJO_QR = "data:image/png;base64,";
const MAX_QR = 200_000;
const PLAZO_MS = 8000;

/** Lo que el puente llama de una forma y el panel de otra. */
const ESTADOS: Record<string, string> = {
  "esperando-qr": "necesita_qr",
  conectada: "conectado",
  cerrada: "desconectado",
  desvinculada: "desvinculada",
  arrancando: "arrancando",
  apagado: "apagado",
  // 2026-12-02: ya se escaneó y se está terminando de instalar · preparando un código nuevo · el puente no contestó a tiempo
  // pero tiene sesión (lo normal justo después de escanear).
  vinculando: "vinculando",
  generando: "generando",
  ocupado: "ocupado",
};


/** Los NOMBRES de lo que falta para hablar con el puente, o [] si todo está. */
export function faltantesDelPuente(env: Env): string[] {
  const faltan: string[] = [];
  if (!env.PUENTE) faltan.push("PUENTE");
  if (!env.WA_TOKEN) faltan.push("WA_TOKEN");
  return faltan;
}

async function alPuente(env: Env, ruta: string, metodo: "GET" | "POST"): Promise<{ status: number; cuerpo: Record<string, unknown> } | "sin_respuesta"> {
  let reloj: ReturnType<typeof setTimeout> | undefined;
  try {
    const delPuente = await Promise.race([
      env.PUENTE!.fetch(`https://puente${ruta}`, {
        method: metodo,
        headers: { "content-type": "application/json", "x-wa-token-b64": tokenParaCabecera(env.WA_TOKEN!) },
        ...(metodo === "POST" ? { body: "{}" } : {}),
      }),
      new Promise<null>((res) => (reloj = setTimeout(() => res(null), PLAZO_MS))),
    ]);
    if (!delPuente) return "sin_respuesta";
    let cuerpo: unknown = {};
    try {
      cuerpo = await delPuente.json();
    } catch {
      /* el puente contestó sin JSON: se ve por el estado */
    }
    return { status: delPuente.status, cuerpo: esObjeto(cuerpo) ? cuerpo : {} };
  } catch (e) {
    // Solo el tipo: el mensaje de un fallo de red podría traer una dirección.
    console.warn(`[juan] puente ${ruta}: ${e instanceof Error ? e.name : "fallo"}`);
    return "sin_respuesta";
  } finally {
    clearTimeout(reloj);
  }
}

/** Un texto corto y seguro del puente (sin saltos ni nada que parezca un QR o una clave larga). */
function textoCorto(v: unknown): string | undefined {
  if (typeof v !== "string") return undefined;
  const t = v.replace(/[\r\n\t]+/g, " ").trim();
  if (!t || t.length > 200 || t.startsWith("data:")) return undefined;
  return t;
}

const num = (v: unknown): number | null => (typeof v === "number" && Number.isFinite(v) ? v : null);
const obj = (v: unknown): Record<string, unknown> => (esObjeto(v) ? v : {});
const palabra = (v: unknown): string | null => (typeof v === "string" && /^[a-z_-]{1,30}$/.test(v) ? v : null);

/**
 * La salud del puente para el panel y para Brian (`estado_del_whatsapp`), de `GET /api/estado`: SOLO lo que sirve para decidir
 * (¿conectado?, ¿le falta memoria o procesador?, ¿reconecta en bucle?, ¿cómo va el QR?). Se elige campo por campo: nada de la
 * sesión, ninguna clave, ningún número de teléfono, ni el QR.
 */
export function saludDelPuente(e: Record<string, unknown>) {
  const c = obj(e.contenedor);
  const m = obj(c.metricas);
  const memoria = obj(m.memoria);
  const cpu = obj(m.cpu);
  const bucle = obj(m.bucle);
  const colas = obj(m.colas);
  const mensajes = obj(m.mensajes);
  const qr = obj(c.qr);
  const latido = obj(e.latido);
  const propia = obj(latido.ultimaSalidaPropia);
  const lectura = obj(e.lectura);
  const umbral = obj(lectura.umbral);
  const ultimas = obj(e.ultimas_metricas);
  const sesion = obj(e.sesion);
  return {
    estado: palabra(e.estado) ?? "desconocido",
    conectado: e.conectado === true,
    desconectado_min: num(e.desconectado_min),
    ocupado: e.ocupado === true,
    contenedor_responde: Object.keys(c).length > 0 && c.error === undefined,
    conexion: palabra(c.conexion),
    vinculando: c.vinculando === true,
    sincronizando: c.sincronizando === true,
    ultimo_error: textoCorto(c.ultimoError) ?? null,
    memoria: { rss_mb: num(memoria.rssMB), rss_maximo_mb: num(memoria.rssMaximoMB), contenedor_mb: num(memoria.contenedorMB), limite_mb: num(memoria.limiteMB) },
    cpu: { porcentaje: num(cpu.porcentaje), limitado_porcentaje: num(cpu.limitadoPorcentaje), limite_vcpu: num(cpu.limiteVcpu) },
    bucle: { retraso_p99_ms: num(bucle.retrasoP99Ms), retraso_max_ms: num(bucle.retrasoMaxMs) },
    colas: { entrantes: num(colas.entrantes), envios: num(colas.envios) },
    reconexiones_ultima_hora: num(m.reconexionesUltimaHora),
    // `ilegibles` (2026-12-10): mensajes que llegaron y el contenedor no pudo abrir (lib/ilegibles.mjs del puente).
    mensajes: { recibidos: num(mensajes.recibidos), procesados: num(mensajes.procesados), minutos_desde_el_ultimo: num(mensajes.minutosDesdeElUltimo), ilegibles: num(mensajes.ilegibles) },
    // Envíos que salieron sin poder guardar sus llaves (no se reintentan), y si el contenedor está por reiniciarse solo y por qué.
    envios_dudosos: num(c.enviosDudosos),
    saliendo: textoCorto(c.saliendo) ?? null,
    qr: { generados: num(qr.generados), edad_s: num(qr.edadS), vence_en_s: num(qr.venceEnS), en_pausa: qr.enPausa === true },
    latido: {
      arranques_ultima_hora: num(latido.arranquesUltimaHora),
      reinicios_forzados: num(latido.reiniciosForzados),
      ultima_salida: textoCorto(latido.ultimaSalida) ?? null,
      // Las veces que el contenedor se reinició a propósito (75: llaves sin guardar; 76: memoria alta). Ver docs/JUAN_PUENTE.md.
      salidas_propias: num(latido.salidasPropias),
      ultima_salida_propia:
        Object.keys(propia).length > 0 ? { codigo: num(propia.codigo), motivo: textoCorto(propia.motivo) ?? null, en: textoCorto(propia.en) ?? null } : null,
    },
    // ¿Puede abrir lo que le llega? El detector de «conectado pero sordo» del puente (puente-wa/src/sordera.ts): solo cuentas y fechas.
    lectura: {
      ventana_min: num(lectura.ventana_min),
      ilegibles: num(lectura.ilegibles),
      legibles: num(lectura.legibles),
      entregados_a_juan: num(lectura.entregados_a_juan),
      ilegibles_ultima_hora: num(lectura.ilegibles_ultima_hora),
      legibles_ultima_hora: num(lectura.legibles_ultima_hora),
      entregados_ultima_hora: num(lectura.entregados_ultima_hora),
      ultimo_ilegible: textoCorto(lectura.ultimo_ilegible) ?? null,
      umbral: { ilegibles: num(umbral.ilegibles), minutos: num(umbral.minutos) },
      reinicios_por_sordera: num(lectura.reinicios_por_sordera),
      reiniciado_por_sordera: textoCorto(lectura.reiniciado_por_sordera) ?? null,
      pide_qr: lectura.pide_qr === true,
    },
    ultimas_metricas: {
      en: textoCorto(ultimas.en) ?? null,
      rss_mb: num(ultimas.rssMB),
      rss_maximo_mb: num(ultimas.rssMaximoMB),
      cpu_porcentaje: num(ultimas.cpuPorcentaje),
      retraso_bucle_ms: num(ultimas.retrasoBucleMs),
    },
    sesion: { vinculada: sesion.vinculado === true, instalacion_completa: typeof sesion.instalacionCompleta === "boolean" ? sesion.instalacionCompleta : null },
    pendientes: num(e.pendientes),
    // Mensajes de clientes que fallaron muchas veces al entregarse a Juan mientras otros sí entraban: apartados, no se reintentan solos.
    pendientes_apartados: num(e.pendientes_apartados),
  };
}

/** Cuántos apartados se pasan como mucho (el puente los guarda 48 h; en la práctica son pocos). */
const MAX_APARTADOS = 50;

/** Los apartados del puente (`GET /api/apartados`), campo por campo: id, minutos, intentos y si venció. Nada más pasa. */
export function apartadosDelPuente(c: Record<string, unknown>) {
  const lista = Array.isArray(c.apartados) ? c.apartados : [];
  const apartados = lista
    .filter(esObjeto)
    .slice(0, MAX_APARTADOS)
    .map((a) => ({
      id: num(a.id),
      llego_hace_min: num(a.llego_hace_min),
      apartado_hace_min: num(a.apartado_hace_min),
      intentos: num(a.intentos),
      vencido: a.vencido === true,
    }));
  return { total: num(c.total) ?? lista.length, apartados };
}

/** Lo que contestó el puente al reintentar los apartados: solo cuentas y su frase corta. */
function reintentoDelPuente(c: Record<string, unknown>) {
  return {
    devueltos: num(c.devueltos),
    vencidos: num(c.vencidos),
    sin_lugar: num(c.sin_lugar),
    quedan_apartados: num(c.quedan_apartados),
    pendientes: num(c.pendientes),
    ...(textoCorto(c.mensaje) ? { mensaje: textoCorto(c.mensaje) } : {}),
  };
}

const RUTAS_GET = new Set(["/odoo/qr", "/odoo/whatsapp-estado", "/odoo/whatsapp-apartados"]);

export async function manejarConexiones(ruta: string, req: Request, env: Env): Promise<Response> {
  const esperado = RUTAS_GET.has(ruta) ? "GET" : "POST";
  if (req.method !== esperado) return fallo("método no permitido", 405);
  const faltan = faltantesDelPuente(env);
  if (faltan.length) {
    return fallo(`El puente de WhatsApp no está conectado a este Worker: faltan ${faltan.join(" y ")}.`, 503, { faltan });
  }

  if (ruta === "/odoo/qr") {
    const r = await alPuente(env, "/api/qr", "GET");
    if (r === "sin_respuesta") return fallo("El puente de WhatsApp no contestó.", 504);
    if (r.status >= 400) return fallo(`El puente respondió ${r.status}.`, 502);
    const crudo = r.cuerpo.qr;
    // Solo una imagen PNG: cualquier otra cosa no se pinta en el panel.
    const qr = typeof crudo === "string" && crudo.startsWith(PREFIJO_QR) && crudo.length <= MAX_QR ? crudo : null;
    const estadoCrudo = typeof r.cuerpo.estado === "string" ? r.cuerpo.estado : "";
    const edad = typeof r.cuerpo.edadMs === "number" && Number.isFinite(r.cuerpo.edadMs) ? Math.round(r.cuerpo.edadMs / 1000) : null;
    // Cuánto le queda a ESTE código: el panel lo muestra como cuenta atrás (y pide otro a tiempo).
    const vence = qr && typeof r.cuerpo.venceEnMs === "number" && Number.isFinite(r.cuerpo.venceEnMs) ? Math.max(0, Math.floor(r.cuerpo.venceEnMs / 1000)) : null;
    const mensaje = textoCorto(r.cuerpo.ultimoError);
    return respuesta({
      ok: true,
      estado: ESTADOS[estadoCrudo] ?? (estadoCrudo.slice(0, 30) || "desconocido"),
      qr,
      edad_s: edad,
      ...(vence !== null ? { vence_en_s: vence } : {}),
      ...(mensaje && !qr ? { mensaje } : {}),
    });
  }

  if (ruta === "/odoo/whatsapp-estado") {
    const r = await alPuente(env, "/api/estado", "GET");
    if (r === "sin_respuesta") return fallo("El puente de WhatsApp no contestó.", 504);
    if (r.status >= 400) return fallo(`El puente respondió ${r.status}.`, 502);
    return respuesta({ ok: true, ...saludDelPuente(r.cuerpo) });
  }

  if (ruta === "/odoo/whatsapp-apartados") {
    const r = await alPuente(env, "/api/apartados", "GET");
    if (r === "sin_respuesta") return fallo("El puente de WhatsApp no contestó.", 504);
    if (r.status >= 400) return fallo(`El puente respondió ${r.status}.`, 502);
    return respuesta({ ok: true, ...apartadosDelPuente(r.cuerpo) });
  }

  if (ruta === "/odoo/reintentar-apartados") {
    const r = await alPuente(env, "/api/apartados/reintentar", "POST");
    if (r === "sin_respuesta") return fallo("El puente de WhatsApp no contestó.", 504);
    if (r.status >= 400) {
      const motivo = textoCorto(r.cuerpo.error);
      return fallo(motivo ? `El puente respondió ${r.status}: ${motivo}` : `El puente respondió ${r.status}.`, 502);
    }
    return respuesta({ ok: true, ...reintentoDelPuente(r.cuerpo) });
  }

  const ruta_puente = ruta === "/odoo/reiniciar" ? "/api/reiniciar" : "/api/desvincular";
  const r = await alPuente(env, ruta_puente, "POST");
  if (r === "sin_respuesta") return fallo("El puente de WhatsApp no contestó.", 504);
  if (r.status >= 400) {
    const motivo = textoCorto(r.cuerpo.error);
    return fallo(motivo ? `El puente respondió ${r.status}: ${motivo}` : `El puente respondió ${r.status}.`, 502);
  }
  return respuesta({ ok: true, ...(textoCorto(r.cuerpo.mensaje) ? { mensaje: textoCorto(r.cuerpo.mensaje) } : {}) });
}
