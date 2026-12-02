// @ts-check
// El equivalente de `useMultiFileAuthState` de Baileys, pero contra el Worker.
//
// Baileys guarda dos cosas: `creds`, que es la identidad del dispositivo vinculado,
// y las llaves de sesión de Signal. Mientras `creds` sobreviva, no hay QR nuevo —
// y eso es lo que hace viable este canal.
//
// Aquí NO tocan el disco: el disco del contenedor es descartable. Van al Worker,
// que las guarda CIFRADAS en el almacenamiento SQLite del Durable Object (en el
// CRM de origen iban a una base D1; aquí no se crea ningún recurso extra).
//
// El almacén por LOTES no es una optimización: es lo que hace que el canal se
// pueda vincular. Al emparejar, WhatsApp exige subir 812 llaves de un solo uso;
// Baileys las entrega al almacén en UNA llamada y enseguida las relee todas.
// Sirviéndolas de a una son ~1.600 viajes y Baileys corta la operación a los 30 s
// (UPLOAD_TIMEOUT). Se midió en el CRM de origen: de a una, el emparejamiento moría
// a mitad de camino y el teléfono quedaba vinculado a un dispositivo que nunca
// terminó de instalarse. Los valores viajan ya serializados con el replacer de
// Baileys (que sabe convertir sus Buffer); el Worker los guarda como texto.

/**
 * @typedef {(ruta: string, init?: any) => Promise<{ ok: boolean, status: number, text(): Promise<string>, json(): Promise<any> }>} Puente
 */

/** El cuerpo del error, recortado. El Worker explica ahí por qué rechazó. */
/** @param {{ text(): Promise<string> }} r */
async function porQue(r) {
  try {
    return (await r.text()).replace(/\s+/g, " ").slice(0, 300);
  } catch {
    return "";
  }
}

/**
 * Cliente del almacén remoto de claves.
 * @param {Puente} puente
 * @param {{ reviver: any, replacer: any }} BufferJSON
 */
export function crearClienteKv(puente, BufferJSON) {
  return {
    async get(/** @type {string} */ clave) {
      const r = await puente(`/puente/kv?clave=${encodeURIComponent(clave)}`);
      if (r.status === 404) return null;
      if (!r.ok) throw new Error(`kvGet(${clave}) → ${r.status} · ${await porQue(r)}`);
      return JSON.parse(await r.text(), BufferJSON.reviver);
    },
    async set(/** @type {string} */ clave, /** @type {unknown} */ valor) {
      const r = await puente(`/puente/kv?clave=${encodeURIComponent(clave)}`, {
        method: "PUT",
        body: JSON.stringify(valor, BufferJSON.replacer),
      });
      if (!r.ok) throw new Error(`kvSet(${clave}) → ${r.status} · ${await porQue(r)}`);
    },
    async del(/** @type {string} */ clave) {
      await puente(`/puente/kv?clave=${encodeURIComponent(clave)}`, { method: "DELETE" });
    },
    /**
     * Borra TODA la sesión guardada (credenciales, llaves de Signal, pre-keys, estado de la app), con una copia antes,
     * del lado del Worker. Es lo que se hace al desvincular: las llaves de la identidad vieja no le sirven a la nueva y,
     * si se quedaran, la poda de pre-keys (que conserva las de número más alto) podría quedarse justo con las viejas.
     */
    async sesionNueva() {
      const r = await puente("/puente/sesion-nueva", { method: "POST", headers: { "content-type": "application/json" }, body: "{}" });
      if (!r.ok) throw new Error(`sesionNueva → ${r.status} · ${await porQue(r)}`);
      return r.json();
    },
    async lote(/** @type {{ leer?: string[], escribir?: Record<string, string>, borrar?: string[] }} */ cuerpo) {
      const r = await puente("/puente/kv-lote", {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: JSON.stringify(cuerpo),
      });
      if (!r.ok) throw new Error(`kvLote → ${r.status} · ${await porQue(r)}`);
      return r.json();
    },
  };
}

/**
 * @typedef {{
 *   state: any,
 *   saveCreds: () => Promise<void>,
 *   veniaGuardada: boolean,
 *   deMemoria: boolean,
 *   esperarEscrituras: (maxMs: number) => Promise<boolean>,
 * }} EstadoRemoto
 */

/**
 * @param {ReturnType<typeof crearClienteKv>} kv
 * @param {{ BufferJSON: any, initAuthCreds: () => any, proto: any }} baileys
 * @param {{ alEscribir?: (escritas: string[], borradas: string[]) => void, credsEnMemoria?: any }} [opciones]
 *   `alEscribir` se entera de cada lote guardado (solo las CLAVES, nunca los valores): con eso
 *   el /estado cuenta cuántas llaves se escriben y de qué clase (ver lib/llaves.mjs).
 *
 *   `credsEnMemoria`: las credenciales del socket anterior. La carrera del 515 (2026-12-02): justo después de
 *   escanear, WhatsApp pide reiniciar la conexión (515) y el puente reconecta en 1 s, RELEYENDO las credenciales del
 *   Worker. Si la escritura de las credenciales recién vinculadas todavía no había llegado, se leían las de antes (sin
 *   vincular) y el teléfono veía fallar el vínculo o salía un QR nuevo. Quien reconecta espera antes las escrituras
 *   (`esperarEscrituras`); y si aun así lo guardado no está vinculado pero lo de memoria sí, se usa lo de memoria (y se
 *   vuelve a guardar). Al desvincular NO se pasa: ahí lo de memoria es justo lo que hay que olvidar.
 * @returns {Promise<EstadoRemoto>}
 */
export async function crearEstadoRemoto(kv, { BufferJSON, initAuthCreds, proto }, { alEscribir, credsEnMemoria } = {}) {
  const guardadas = await kv.get("creds");
  const deMemoria = Boolean(credsEnMemoria?.me?.id) && !guardadas?.me?.id;
  const creds = deMemoria ? credsEnMemoria : guardadas || initAuthCreds();

  /**
   * Las escrituras en vuelo (credenciales y llaves). Quien reconecta las espera: releer la sesión mientras todavía
   * viaja una escritura es leer una sesión vieja.
   * @type {Set<Promise<unknown>>}
   */
  const enVuelo = new Set();
  /** @template T @param {Promise<T>} p @returns {Promise<T>} */
  const seguir = (p) => {
    enVuelo.add(p);
    p.then(
      () => enVuelo.delete(p),
      () => enVuelo.delete(p),
    );
    return p;
  };

  // Las credenciales se guardan EN ORDEN, una tras otra: dos escrituras sueltas pueden llegar al revés y la vieja
  // pisaría a la nueva. Cada turno serializa `creds` en el momento de ir, así que siempre viaja lo último.
  /** @type {Promise<unknown>} */
  let cadenaCreds = Promise.resolve();
  const saveCreds = () => {
    const turno = cadenaCreds.then(async () => {
      await kv.set("creds", creds);
      try {
        alEscribir?.(["creds"], []);
      } catch {
        /* contar es una ayuda */
      }
    });
    cadenaCreds = turno.catch(() => {});
    return seguir(turno);
  };

  /**
   * Espera a que terminen las escrituras en vuelo, como mucho `maxMs`. `true` = todo quedó guardado (o falló, pero
   * ya no viaja nada); `false` = se acabó el tiempo con algo todavía en camino.
   * @param {number} maxMs
   */
  async function esperarEscrituras(maxMs) {
    const pendientes = [...enVuelo];
    if (pendientes.length === 0) return true;
    /** @type {ReturnType<typeof setTimeout> | undefined} */
    let reloj;
    const tope = new Promise((r) => {
      reloj = setTimeout(() => r(false), maxMs);
    });
    try {
      return /** @type {boolean} */ (await Promise.race([Promise.allSettled(pendientes).then(() => true), tope]));
    } finally {
      clearTimeout(reloj);
    }
  }

  // Lo de memoria ya estaba vinculado y lo guardado no: se guarda otra vez (la escritura que se perdió).
  if (deMemoria) saveCreds().catch(() => {});

  return {
    veniaGuardada: Boolean(guardadas),
    deMemoria,
    esperarEscrituras,
    state: {
      creds,
      keys: {
        // Una sola petición para TODAS las ids. Baileys pide de a cientos.
        get: async (/** @type {string} */ tipo, /** @type {string[]} */ ids) => {
          /** @type {Record<string, any>} */
          const salida = {};
          if (!ids.length) return salida;
          const { valores } = await kv.lote({ leer: ids.map((id) => `${tipo}-${id}`) });
          for (const id of ids) {
            const crudo = valores[`${tipo}-${id}`];
            if (crudo == null) {
              salida[id] = null;
              continue;
            }
            // El reviver de Baileys reconstruye sus Buffer. El Worker devuelve el
            // texto tal como se guardó, sin interpretarlo.
            let valor = JSON.parse(crudo, BufferJSON.reviver);
            // Caso especial documentado por Baileys: esta llave tiene que volver
            // como mensaje de protobuf, no como objeto pelado.
            if (tipo === "app-state-sync-key" && valor) {
              valor = proto.Message.AppStateSyncKeyData.fromObject(valor);
            }
            salida[id] = valor;
          }
          return salida;
        },
        // El lote entero en una petición: es el camino de las 812 llaves del emparejamiento.
        set: (/** @type {Record<string, Record<string, any>>} */ datos) =>
          seguir(
            (async () => {
              /** @type {Record<string, string>} */
              const escribir = {};
              /** @type {string[]} */
              const borrar = [];
              for (const tipo in datos) {
                for (const id in datos[tipo]) {
                  const valor = datos[tipo][id];
                  const clave = `${tipo}-${id}`;
                  if (valor) escribir[clave] = JSON.stringify(valor, BufferJSON.replacer);
                  else borrar.push(clave);
                }
              }
              if (!Object.keys(escribir).length && !borrar.length) return;
              await kv.lote({ escribir, borrar });
              try {
                alEscribir?.(Object.keys(escribir), borrar);
              } catch {
                // Contar es una ayuda: nunca puede romper el guardado de la sesión.
              }
            })(),
          ),
      },
    },
    saveCreds,
  };
}
