// @ts-check
// Enviar una respuesta por WhatsApp con ritmo humano.
//
// Una «respuesta» es una secuencia: burbujas de texto, luego imágenes y
// documentos con su pie, y los restos de pies largos. Entre una y otra se
// respeta el ritmo (ritmo.mjs); antes de cada texto se muestra «escribiendo…».
// El socket de Baileys llega inyectado, así que esto se prueba con un doble.

import { esperaEntreBurbujas, pausaMedio, pausaPensar, tiempoEscribiendo } from "./ritmo.mjs";

/**
 * Un medio ya descargado y comprobado, listo para mandar.
 * @typedef {{ tipo: "imagen" | "documento", bytes: Uint8Array, mime: string, nombre: string, pie?: string, restoPie: string[] }} MedioListo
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
 *   fallosDeLlaves?: () => number,
 * }} Peticion
 *
 * `fallosDeLlaves`: cuántos lotes de llaves no se pudieron guardar hasta ahora (lib/auth-remoto.mjs). Sirve para el
 * envío DUDOSO (2026-12-10): Baileys cifra, manda el mensaje a WhatsApp y recién DESPUÉS guarda las llaves que usó
 * (todo dentro de una «transacción» de su almacén). Si lo que falla es ese guardado, `sendMessage` lanza con el mensaje
 * ya entregado. Decir «falló» ahí hace que Juan lo reintente y la clienta lo reciba dos, tres, seis veces.
 */

/**
 * Manda todo, en orden. Si algo falla a mitad, devuelve lo que SÍ salió (ids)
 * para que quien llama no repita lo ya enviado. Y si el que falló probablemente
 * salió igual (falló el guardado de sus llaves, no el envío), lo dice en `dudoso`
 * (su id): ése NO se debe reintentar.
 *
 * @param {Peticion} p
 * @returns {Promise<{ ok: boolean, ids: string[], enviados: { chunks: number, medios: number }, error?: string, dudoso?: string }>}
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
      await f();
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
        contenido =
          m.tipo === "imagen"
            ? { image: m.bytes, mimetype: m.mime, ...(m.pie ? { caption: m.pie } : {}) }
            : { document: m.bytes, mimetype: m.mime, fileName: m.nombre, ...(m.pie ? { caption: m.pie } : {}) };
      }

      // El id se genera y se anota ANTES de enviar: es lo que distingue el eco de
      // este mensaje de una respuesta escrita por una persona desde el teléfono.
      const messageId = p.generarId(sock.user?.id);
      p.registro.anotar(messageId);
      enVuelo = messageId;
      fallosAntes = p.fallosDeLlaves?.() ?? 0;
      await sock.sendMessage(jid, contenido, { messageId });
      enVuelo = null;
      ids.push(messageId);
      if (item.clase === "texto") enviados.chunks += 1;
      else enviados.medios += 1;
      p.alEnviar?.(messageId, item.clase === "texto" ? contenido : null);
    }
    return { ok: true, ids, enviados };
  } catch (e) {
    // Falló el guardado de llaves mientras salía este mensaje: WhatsApp ya lo tiene, casi seguro.
    const dudoso = enVuelo !== null && (p.fallosDeLlaves?.() ?? 0) > fallosAntes ? enVuelo : null;
    return { ok: false, ids, enviados, error: e instanceof Error ? e.message : String(e), ...(dudoso ? { dudoso } : {}) };
  }
}
