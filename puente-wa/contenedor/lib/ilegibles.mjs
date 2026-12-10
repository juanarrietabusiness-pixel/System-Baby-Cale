// @ts-check
// Los mensajes que LLEGARON pero no se pudieron abrir (2026-12-10, «conectado pero sordo»).
//
// Cuando las llaves de Signal que el contenedor tiene en memoria y las que están guardadas en el
// Durable Object dejan de coincidir (una escritura que no llegó, un contenedor con la época vieja),
// el socket sigue «conectado» y los mensajes siguen entrando… pero ninguno se puede descifrar.
// Desde fuera todo se ve bien: no hay caída, no hay error, solo silencio. Antes, esos mensajes se
// contaban como `sin_contenido` junto con las reacciones y los avisos de protocolo, y nadie los veía.
//
// Baileys (7.0.0-rc14, lib/Utils/decode-wa-message.js y lib/Socket/messages-recv.js) los deja ver
// de DOS maneras, y hacen falta las dos:
//   · casi siempre entrega el mensaje como un «stub» CIPHERTEXT (sin contenido) por `messages.upsert`,
//     después de pedirle al teléfono de la clienta que lo reenvíe;
//   · pero si el error es «Key used already or never filled» (justo el de unas llaves que no se
//     guardaron) lo rechaza SIN entregarlo: lo único que queda es su registro «failed to decrypt
//     message». Por eso se mira también el logger.
// Las dos vías traen el id del mensaje: se cuenta una vez por id.

/** `proto.WebMessageInfo.StubType.CIPHERTEXT` (WAProto de Baileys 7): «no se pudo descifrar». */
export const STUB_CIPHERTEXT = 2;

/**
 * El stub de un mensaje que llegó SIN cifrar (anuncios de «clic a WhatsApp», «ver una vez»): Baileys le pide el
 * contenido al teléfono y lo entrega después. No es un problema de llaves: no cuenta como ilegible.
 */
export const SIN_MENSAJE_EN_EL_NODO = "Message absent from node";

/** El texto exacto con que Baileys registra un mensaje que no pudo descifrar (lib/Utils/decode-wa-message.js). */
export const REGISTRO_DE_FALLO_AL_DESCIFRAR = "failed to decrypt message";

/**
 * ¿Es el «stub» de un mensaje que no se pudo descifrar?
 * @param {any} msg
 */
export function esIlegible(msg) {
  if (!msg || msg.message) return false;
  if (Number(msg.messageStubType) !== STUB_CIPHERTEXT) return false;
  return msg.messageStubParameters?.[0] !== SIN_MENSAJE_EN_EL_NODO;
}

/**
 * Envuelve el logger que se le da a Baileys para enterarse de cada «failed to decrypt message». Todo lo demás pasa tal
 * cual (con pino en `silent`, tampoco ese registro se escribe en ningún lado: solo se cuenta). `child()` devuelve otro
 * envuelto, porque Baileys crea hijos.
 *
 * @param {any} base
 * @param {(llave: { id?: string, remoteJid?: string, fromMe?: boolean }) => void} alFallar
 * @returns {any}
 */
export function vigilarDescifrado(base, alFallar) {
  /** @param {any} logger */
  const envolver = (logger) =>
    new Proxy(logger, {
      get(objetivo, prop) {
        if (prop === "error") {
          return (/** @type {any[]} */ ...args) => {
            if (args[1] === REGISTRO_DE_FALLO_AL_DESCIFRAR && args[0]?.key) {
              try {
                alFallar(args[0].key);
              } catch {
                /* contar es una ayuda: nunca rompe a Baileys */
              }
            }
            return typeof objetivo.error === "function" ? objetivo.error(...args) : undefined;
          };
        }
        if (prop === "child") {
          return (/** @type {any[]} */ ...args) => envolver(typeof objetivo.child === "function" ? objetivo.child(...args) : objetivo);
        }
        const valor = Reflect.get(objetivo, prop, objetivo);
        return typeof valor === "function" ? valor.bind(objetivo) : valor;
      },
    });
  return envolver(base ?? {});
}
