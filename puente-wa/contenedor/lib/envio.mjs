// @ts-check
// Enviar una respuesta por WhatsApp con ritmo humano.
//
// Una «respuesta» es una secuencia: burbujas de texto, luego imágenes, videos y
// documentos con su pie, y los restos de pies largos. Entre una y otra se
// respeta el ritmo (ritmo.mjs); antes de cada texto se muestra «escribiendo…».
// El socket de Baileys llega inyectado, así que esto se prueba con un doble.

import { esperaEntreBurbujas, pausaMedio, pausaPensar, tiempoEscribiendo } from "./ritmo.mjs";

/**
 * Un medio ya descargado y comprobado, listo para mandar.
 * @typedef {{ tipo: "imagen" | "documento" | "video", bytes: Uint8Array, mime: string, nombre: string, pie?: string, restoPie: string[] }} MedioListo
 *
 * @typedef {{
 *   sock: any,
 *   jid: string,
 *   burbujas: string[],
 *   medios: MedioListo[],
 *   generarId: (userId?: string) => string,
 *   registro: { anotar(id: string, ahora?: number): void },
 *   ritmo: import("./ritmo.mjs").Ritmo,
 *   dormir: (ms: number) => Promise<void>,
 *   azar: () => number,
 *   ultimoEntrante?: { key: any } | null,
 *   alEnviar?: (id: string, contenido: any) => void,
 *   plazos?: { textoMs: number, medioMs: number, adornoMs?: number },
 *   fallosDeLlaves?: () => number,
 * }} Peticion
 *
 * `plazos` (traído de D'CASA, auditoría del 2026-12-03): cuánto puede tardar `sendMessage` con un texto o un archivo, y
 * cada adorno («leído», «escribiendo…»). Baileys puede quedarse esperando sin fin con el socket enfermo (una consulta de
 * dispositivos, la subida de un archivo); sin tope, ese envío colgaba la fila entera y a quien lo esperaba (Juan).
 *
 * `fallosDeLlaves`: cuántos lotes de llaves no se pudieron guardar hasta ahora (lib/auth-remoto.mjs). Sirve para el
 * envío DUDOSO (2026-12-10): Baileys cifra, manda el mensaje a WhatsApp y recién DESPUÉS guarda las llaves que usó
 * (todo dentro de una «transacción» de su almacén). Si lo que falla es ese guardado, `sendMessage` lanza con el mensaje
 * ya entregado. Decir «falló» ahí hace que Juan lo reintente y la clienta lo reciba dos, tres, seis veces.
 */

/** Un envío que no terminó dentro de su plazo. */
class EnvioColgado extends Error {
  /** @param {number} ms */
  constructor(ms) {
    super(`el mensaje no salió en ${Math.round(ms / 1000)} s (la conexión con WhatsApp no responde)`);
    this.name = "EnvioColgado";
  }
}

/**
 * Una promesa con tope: pasado `ms`, rechaza con `EnvioColgado`. Sin `ms`, la promesa tal cual.
 * @template T
 * @param {Promise<T>} promesa @param {number | undefined} ms
 * @returns {Promise<T>}
 */
function conTope(promesa, ms) {
  if (!ms || ms <= 0) return promesa;
  promesa.catch(() => {}); // si gana el tope, que su fallo tardío no quede «sin capturar»
  /** @type {ReturnType<typeof setTimeout> | undefined} */
  let reloj;
  const tope = new Promise((_, rechazar) => {
    reloj = setTimeout(() => rechazar(new EnvioColgado(ms)), ms);
  });
  return /** @type {Promise<T>} */ (Promise.race([promesa, tope]).finally(() => clearTimeout(reloj)));
}

/**
 * Manda todo, en orden. Si algo falla a mitad, devuelve lo que SÍ salió (ids)
 * para que quien llama no repita lo ya enviado. Y si el que falló probablemente
 * salió igual (falló el guardado de sus llaves, no el envío), lo dice en `dudoso`
 * (su id): ése NO se debe reintentar.
 *
 * @param {Peticion} p
 * @returns {Promise<{ ok: boolean, ids: string[], enviados: { chunks: number, medios: number }, error?: string, colgado?: boolean, dudoso?: string }>}
 */
export async function enviarSecuencia(p) {
  const { sock, jid, ritmo, dormir, azar } = p;
  /** @type {string[]} */
  const ids = [];
  const enviados = { chunks: 0, medios: 0 };

  /** @type {({ clase: "texto", texto: string } | { clase: "medio", medio: MedioListo })[]} */
  const items = [
    ...p.burbujas.map((texto) => /** @type {const} */ ({ clase: "texto", texto })),
    ...p.medios.flatMap((medio) => [
      /** @type {const} */ ({ clase: "medio", medio }),
      ...medio.restoPie.map((texto) => /** @type {const} */ ({ clase: "texto", texto })),
    ]),
  ];

  /**
   * Presencia («escribiendo…», leído): adorno. Si falla no se pierde la respuesta.
   * @param {() => Promise<unknown>} f
   */
  const sinFallar = async (f) => {
    try {
      await conTope(Promise.resolve().then(f), p.plazos?.adornoMs);
    } catch {
      /* la presencia nunca bloquea un mensaje */
    }
  };

  /** El id del mensaje que se está entregando a Baileys ahora mismo, y cuántos lotes de llaves habían fallado antes. */
  let enVuelo = /** @type {string | null} */ (null);
  let fallosAntes = 0;
  try {
    for (const [k, item] of items.entries()) {
      if (k === 0) {
        // La persona «lee» antes de contestar.
        if (p.ultimoEntrante?.key) await sinFallar(() => sock.readMessages([p.ultimoEntrante?.key]));
        await sinFallar(() => sock.presenceSubscribe(jid));
        await dormir(pausaPensar(azar, ritmo));
      } else {
        await dormir(esperaEntreBurbujas(azar, ritmo));
      }

      /** @type {any} */
      let contenido;
      if (item.clase === "texto") {
        await sinFallar(() => sock.sendPresenceUpdate("composing", jid));
        await dormir(tiempoEscribiendo(item.texto, azar, ritmo));
        await sinFallar(() => sock.sendPresenceUpdate("paused", jid));
        contenido = { text: item.texto };
      } else {
        await dormir(pausaMedio(azar, ritmo));
        const m = item.medio;
        const pie = m.pie ? { caption: m.pie } : {};
        contenido =
          m.tipo === "imagen"
            ? { image: m.bytes, mimetype: m.mime, ...pie }
            : m.tipo === "video" // el video de un producto (2026-12-17): se ve y se reproduce en el chat
              ? { video: m.bytes, mimetype: m.mime, ...pie }
              : { document: m.bytes, mimetype: m.mime, fileName: m.nombre, ...pie };
      }

      // El id se genera y se anota ANTES de enviar: es lo que distingue el eco de
      // este mensaje de una respuesta escrita por una persona desde el teléfono.
      const messageId = p.generarId(sock.user?.id);
      p.registro.anotar(messageId);
      enVuelo = messageId;
      fallosAntes = p.fallosDeLlaves?.() ?? 0;
      await conTope(sock.sendMessage(jid, contenido, { messageId }), item.clase === "texto" ? p.plazos?.textoMs : p.plazos?.medioMs);
      enVuelo = null;
      ids.push(messageId);
      if (item.clase === "texto") enviados.chunks += 1;
      else enviados.medios += 1;
      p.alEnviar?.(messageId, item.clase === "texto" ? contenido : null);
    }
    return { ok: true, ids, enviados };
  } catch (e) {
    const colgado = e instanceof EnvioColgado;
    // Falló el guardado de llaves mientras salía este mensaje: WhatsApp ya lo tiene, casi seguro. Y uno que se colgó a
    // medio salir tampoco se sabe: Baileys guarda las llaves DESPUÉS de mandarlo, y es justo ese guardado lo que se puede
    // colgar. En D'CASA un colgado se reintenta; aquí no se repite a ciegas (Juan lo trata como dudoso: nunca un duplicado).
    const dudoso = enVuelo !== null && (colgado || (p.fallosDeLlaves?.() ?? 0) > fallosAntes) ? enVuelo : null;
    return {
      ok: false,
      ids,
      enviados,
      error: e instanceof Error ? e.message : String(e),
      ...(colgado ? { colgado: true } : {}),
      ...(dudoso ? { dudoso } : {}),
    };
  }
}
