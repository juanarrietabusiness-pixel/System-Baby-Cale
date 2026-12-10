// @ts-check
// Del mensaje de Baileys al JSON del contrato con Juan.
//
// Baileys no deja una URL para bajar el archivo «después»: la nota de voz o la
// foto se descarga aquí, en el momento, o se pierde (lección del 23-sep-2026 en el
// CRM de origen). Viaja en base64 dentro del JSON (`medio.base64`).

import { construirWebhook } from "./contrato.mjs";
import { celularDeJid } from "./numeros.mjs";
import { LIMITE_ENTRANTE, mimeLimpio, nombreSeguro } from "./medios.mjs";
import { contenidoDe } from "./propios.mjs";

/** Clases que son un archivo para descargar. */
const CLASES_CON_ARCHIVO = new Set(["imagen", "audio", "documento", "video"]);

/**
 * Lo que dice el texto cuando la clienta comparte su ubicación: el punto viaja aparte (`ubicacion`). Las mismas frases que usa Juan
 * (juan/src/canales/ubicacion.ts): es lo que se guarda de la conversación y lo único que ve el modelo.
 */
export const TEXTO_UBICACION_COMPARTIDA = "(la clienta compartió su ubicación de entrega)";
export const TEXTO_UBICACION_ILEGIBLE = "(la clienta intentó compartir una ubicación, pero no llegó bien)";
/** La tienda la compartió desde el teléfono: no es el punto de entrega de nadie, así que no viaja. */
export const TEXTO_UBICACION_PROPIA = "Ubicación compartida desde el teléfono";

/**
 * Cuánto se espera, como mucho, a que baje un archivo entrante (hasta 12 MB, `LIMITE_ENTRANTE`). Los servidores de
 * medios de WhatsApp lo sirven en segundos; 45 s es más del doble de lo que se le da a una descarga saliente
 * (`TIMEOUT_DESCARGA_MS` = 20 s, lib/descarga.mjs) porque esto sí puede ser un video. Una descarga colgada ocupaba la
 * cola de entrantes (de a uno: la memoria es poca) y dejaba esperando a todos los mensajes de detrás.
 */
export const TIEMPO_DESCARGA_ENTRANTE_MS = 45_000;

/** La descarga pasó el tope de bytes (WhatsApp declaró un tamaño y mandó otro). */
export class DescargaDemasiadoGrande extends Error {
  /** @param {number} bytes */
  constructor(bytes) {
    super(`el archivo pasó el tope (${bytes} bytes o más)`);
    this.name = "DescargaDemasiadoGrande";
    this.bytes = bytes;
  }
}

/** La descarga no terminó a tiempo. */
export class DescargaLenta extends Error {
  /** @param {number} ms */
  constructor(ms) {
    super(`la descarga tardó más de ${Math.round(ms / 1000)} s`);
    this.name = "DescargaLenta";
  }
}

/**
 * Baja un archivo de WhatsApp sin pasarse de `maxBytes` ni de `tiempoMaxMs` (2026-12-10, memoria del contenedor `lite`).
 * Antes se pedía el archivo ENTERO a memoria y recién después se medía: un archivo que mentía su tamaño, o una descarga
 * que no terminaba nunca, se comía la memoria o la cola. Ahora se lee por trozos (el flujo de Baileys,
 * `downloadMediaMessage(…, "stream")`) y se corta en cuanto pasa el tope o el tiempo.
 *
 * `abrir` devuelve el flujo, o un Buffer ya entero (el doble de Baileys de las pruebas): a ése igual se lo mide.
 *
 * @param {() => Promise<any>} abrir
 * @param {{ maxBytes: number, tiempoMaxMs?: number }} opciones
 * @returns {Promise<Uint8Array>}
 */
export async function descargarConTope(abrir, { maxBytes, tiempoMaxMs = TIEMPO_DESCARGA_ENTRANTE_MS }) {
  /** @type {ReturnType<typeof setTimeout> | undefined} */
  let reloj;
  /** @type {any} */
  let flujo = null;
  let cortado = false;
  const cerrar = (/** @type {any} */ f) => {
    try {
      f?.destroy?.();
    } catch {
      /* ya estaba cerrado */
    }
  };
  /** @type {Promise<never>} */
  const tope = new Promise((_, rechazar) => {
    reloj = setTimeout(() => {
      cortado = true;
      cerrar(flujo);
      rechazar(new DescargaLenta(tiempoMaxMs));
    }, tiempoMaxMs);
  });
  const bajar = (async () => {
    const fuente = await abrir();
    if (cortado) {
      cerrar(fuente);
      throw new DescargaLenta(tiempoMaxMs);
    }
    if (fuente instanceof Uint8Array) {
      if (fuente.length > maxBytes) throw new DescargaDemasiadoGrande(fuente.length);
      return fuente;
    }
    flujo = fuente;
    /** @type {Buffer[]} */
    const trozos = [];
    let total = 0;
    for await (const trozo of fuente) {
      total += trozo.length;
      if (total > maxBytes) {
        cerrar(fuente);
        throw new DescargaDemasiadoGrande(total);
      }
      trozos.push(Buffer.isBuffer(trozo) ? trozo : Buffer.from(trozo));
    }
    return Buffer.concat(trozos, total);
  })();
  // Si gana el tope, la descarga cortada termina en error más tarde: que no quede como «promesa sin capturar».
  bajar.catch(() => {});
  try {
    return await Promise.race([bajar, tope]);
  } finally {
    clearTimeout(reloj);
  }
}

/** Nombre por defecto de cada clase de archivo cuando WhatsApp no trae uno. */
const NOMBRE_BASE = { imagen: "imagen", audio: "nota-de-voz", documento: "documento", video: "video" };

/**
 * El número del cliente en la forma del contrato: E.164 sin «+». Si el chat es
 * un identificador `@lid` y WhatsApp no deja ver el teléfono, se entrega el jid
 * completo (`…@lid`): sigue siendo una llave estable para Juan y `/api/enviar`
 * sabe contestarle.
 *
 * @param {string[]} candidatos  Nombres que se conocen del chat (jid, jid alterno, mapeados).
 * @returns {{ de: string, jid: string } | null}
 */
export function elegirDe(candidatos) {
  const limpios = candidatos.filter(Boolean);
  for (const c of limpios) {
    const celular = celularDeJid(c);
    if (celular) return { de: celular, jid: `${celular}@s.whatsapp.net` };
  }
  const lid = limpios.find((c) => c.endsWith("@lid"));
  if (lid) return { de: lid, jid: lid };
  return null;
}

/**
 * Arma el JSON para Juan a partir de un mensaje de Baileys.
 *
 * @param {any} msg
 * @param {{
 *   propio: boolean,
 *   candidatos: string[],
 *   descargarMedio: (msg: any, opciones: { maxBytes: number }) => Promise<Uint8Array>,
 *   ahora?: number,
 * }} p
 * @returns {Promise<{ payload: Record<string, unknown>, sinMedio: boolean } | null>}  null = no hay nada que entregar.
 */
export async function armarEntrante(msg, { propio, candidatos, descargarMedio, ahora = Date.now() }) {
  const contenido = contenidoDe(msg);
  if (contenido.clase === null) return null;

  const destino = elegirDe(candidatos);
  if (!destino) return null;

  const idMensaje = String(msg.key?.id ?? "");
  if (!idMensaje) return null;
  const ts = (Number(msg.messageTimestamp?.toNumber?.() ?? msg.messageTimestamp ?? 0) || 0) * 1000 || ahora;

  /** @type {string} */
  let tipo;
  /** @type {string | null} */
  let texto = contenido.texto?.trim() ? contenido.texto.trim() : null;
  /** @type {{ base64: string, mime: string, nombre: string } | null} */
  let medio = null;
  /** @type {{ motivo: string, mime?: string, bytes?: number } | null} */
  let medioOmitido = null;
  /** @type {import("./propios.mjs").Punto | null} */
  let ubicacion = null;

  if (CLASES_CON_ARCHIVO.has(contenido.clase)) {
    tipo = contenido.clase;
    const clase = /** @type {"imagen" | "audio" | "documento" | "video"} */ (contenido.clase);
    const mime = mimeLimpio(contenido.mime) || "application/octet-stream";
    if (contenido.tamano > LIMITE_ENTRANTE[clase]) {
      medioOmitido = { motivo: "tamano", mime, bytes: contenido.tamano };
    } else {
      try {
        const bytes = await descargarMedio(msg, { maxBytes: LIMITE_ENTRANTE[clase] });
        if (bytes.length > LIMITE_ENTRANTE[clase]) {
          medioOmitido = { motivo: "tamano", mime, bytes: bytes.length };
        } else {
          const nombre = nombreSeguro(contenido.nombre, mime, NOMBRE_BASE[clase]);
          medio = { base64: Buffer.from(bytes).toString("base64"), mime, nombre };
        }
      } catch (e) {
        // Una que se cortó por el tope es «tamano» (como la que ya declaraba pasarse); una lenta o rota, «descarga_fallida».
        medioOmitido = e instanceof DescargaDemasiadoGrande ? { motivo: "tamano", mime, bytes: e.bytes } : { motivo: "descarga_fallida", mime };
      }
    }
  } else {
    // Texto, o algo que no es un archivo (ubicación, contacto, sticker propio):
    // todo viaja como texto. Un sticker que escribe la vendedora no trae texto, pero
    // SÍ significa que una persona tomó la conversación: se avisa igual.
    tipo = "texto";
    if (contenido.clase === "sticker") texto = "Sticker enviado desde el teléfono";
    if (contenido.clase === "ubicacion") {
      ubicacion = propio ? null : (contenido.ubicacion ?? null);
      texto = propio ? TEXTO_UBICACION_PROPIA : ubicacion ? TEXTO_UBICACION_COMPARTIDA : TEXTO_UBICACION_ILEGIBLE;
    }
  }

  if (tipo === "texto" && !texto) return null;

  const payload = construirWebhook({
    idMensaje,
    de: destino.de,
    // El nombre que trae WhatsApp es el de quien ESCRIBE: en un mensaje propio es
    // el de la dueña, no el del cliente.
    nombre: propio ? null : (typeof msg.pushName === "string" && msg.pushName.trim() ? msg.pushName.trim() : null),
    tipo,
    texto,
    medio,
    medioOmitido,
    ts,
    propio,
    jid: destino.jid,
    ubicacion,
  });
  return { payload, sinMedio: medio === null && CLASES_CON_ARCHIVO.has(contenido.clase) };
}
