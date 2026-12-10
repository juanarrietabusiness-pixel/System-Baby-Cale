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
 * El Worker dijo 409: este contenedor ya no es el escritor vigente de la sesión (arrancó otro después, o el Durable
 * Object subió la época). Reintentar no lo arregla: lo que este contenedor tiene en memoria ya no es lo que se guarda.
 */
export class EscritorObsoleto extends Error {
  /** @param {string} mensaje */
  constructor(mensaje) {
    super(mensaje);
    this.name = "EscritorObsoleto";
  }
}

/**
 * Las esperas entre intentos de una ESCRITURA de la sesión (credenciales o llaves). Diez segundos en total: lo que tarda
 * en pasar un tropiezo de red o un despliegue del Worker. Si después de eso no se guardó, no se sigue como si nada: la
 * memoria y lo guardado ya no coinciden (ver `alFallarEscritura`).
 */
export const ESPERAS_ESCRITURA_MS = [0, 1000, 3000, 6000];

/** @typedef {"llaves" | "creds" | "sesion"} TipoEscritura */

/**
 * Cliente del almacén remoto de claves.
 *
 * Las LECTURAS fallan sin más (quien lee decide). Las ESCRITURAS se reintentan y, si al final no se guardaron, avisan
 * por `alFallarEscritura` (2026-12-10, «conectado pero sordo»): Baileys ya avanzó en memoria lo que no quedó guardado,
 * y un contenedor que sigue así descifra con unas llaves y guarda otras (y a los 5 min, cuando vence la caché de
 * llaves de Baileys, relee las viejas y deja de poder abrir mensajes). El núcleo decide (lib/salida.mjs) según `tipo`:
 *   · `llaves`: un lote de llaves de Signal. Es un CAMBIO: si se pierde, se perdió (el siguiente no lo repite).
 *   · `creds`: las credenciales. Se guardan ENTERAS cada vez: la próxima escritura que llegue lo arregla sola.
 *   · `sesion`: borrar la sesión al desvincular (lo de memoria se descarta igual).
 *
 * @param {Puente} puente
 * @param {{ reviver: any, replacer: any }} BufferJSON
 * @param {{
 *   dormir?: (ms: number) => Promise<void>,
 *   esperas?: number[],
 *   alFallarEscritura?: (e: Error, detalle: { obsoleto: boolean, tipo: TipoEscritura }) => void,
 * }} [opciones]
 */
export function crearClienteKv(puente, BufferJSON, opciones = {}) {
  const dormir = opciones.dormir ?? ((/** @type {number} */ ms) => new Promise((r) => setTimeout(r, ms)));
  const esperas = opciones.esperas ?? ESPERAS_ESCRITURA_MS;
  /**
   * Lotes de llaves que no se pudieron guardar (tras reintentar), desde que arrancó. El envío los mira (lib/envio.mjs):
   * Baileys guarda las llaves de un mensaje DESPUÉS de mandarlo, así que si esto sube mientras un envío falla, el
   * mensaje probablemente salió.
   */
  let fallosDeLlaves = 0;

  /** @param {Error} e @param {boolean} obsoleto @param {TipoEscritura} tipo */
  function fallo(e, obsoleto, tipo) {
    if (tipo === "llaves") fallosDeLlaves += 1;
    try {
      opciones.alFallarEscritura?.(e, { obsoleto, tipo });
    } catch {
      /* avisar nunca rompe al que escribe */
    }
    return e;
  }

  /**
   * Una escritura con reintentos. Un 409 no se reintenta (es definitivo: otro es el escritor), ni un 4xx (cuerpo o
   * token: repetir no lo arregla); un error de red, un 5xx, un 408 o un 429, sí.
   * @param {string} nombre
   * @param {TipoEscritura} tipo
   * @param {() => Promise<{ ok: boolean, status: number, text(): Promise<string>, json(): Promise<any> }>} hacer
   */
  async function escribir(nombre, tipo, hacer) {
    /** @type {unknown} */
    let ultimo = null;
    for (const espera of esperas) {
      if (espera) await dormir(espera);
      let r;
      try {
        r = await hacer();
      } catch (e) {
        ultimo = e;
        continue;
      }
      if (r.ok) return r;
      const detalle = await porQue(r);
      if (r.status === 409) throw fallo(new EscritorObsoleto(`${nombre} → 409 · ${detalle}`), true, tipo);
      ultimo = new Error(`${nombre} → ${r.status} · ${detalle}`);
      if (r.status >= 400 && r.status < 500 && r.status !== 408 && r.status !== 429) break;
    }
    throw fallo(ultimo instanceof Error ? ultimo : new Error(`${nombre}: no se pudo guardar`), false, tipo);
  }

  return {
    /** Cuántos lotes de llaves no se pudieron guardar desde que arrancó el contenedor. */
    get fallosDeLlaves() {
      return fallosDeLlaves;
    },
    async get(/** @type {string} */ clave) {
      const r = await puente(`/puente/kv?clave=${encodeURIComponent(clave)}`);
      if (r.status === 404) return null;
      if (!r.ok) throw new Error(`kvGet(${clave}) → ${r.status} · ${await porQue(r)}`);
      return JSON.parse(await r.text(), BufferJSON.reviver);
    },
    async set(/** @type {string} */ clave, /** @type {unknown} */ valor) {
      const cuerpo = JSON.stringify(valor, BufferJSON.replacer);
      await escribir(`kvSet(${clave})`, clave === "creds" ? "creds" : "llaves", () => puente(`/puente/kv?clave=${encodeURIComponent(clave)}`, { method: "PUT", body: cuerpo }));
    },
    // Antes no miraba la respuesta: un borrado rechazado (409, 500) pasaba por bueno y la llave seguía guardada.
    async del(/** @type {string} */ clave) {
      await escribir(`kvDel(${clave})`, clave === "creds" ? "creds" : "llaves", () => puente(`/puente/kv?clave=${encodeURIComponent(clave)}`, { method: "DELETE" }));
    },
    /**
     * Borra TODA la sesión guardada (credenciales, llaves de Signal, pre-keys, estado de la app), con una copia antes,
     * del lado del Worker. Es lo que se hace al desvincular: las llaves de la identidad vieja no le sirven a la nueva y,
     * si se quedaran, la poda de pre-keys (que conserva las de número más alto) podría quedarse justo con las viejas.
     */
    async sesionNueva() {
      const r = await escribir("sesionNueva", "sesion", () =>
        puente("/puente/sesion-nueva", { method: "POST", headers: { "content-type": "application/json" }, body: "{}" }),
      );
      return r.json();
    },
    async lote(/** @type {{ leer?: string[], escribir?: Record<string, string>, borrar?: string[] }} */ cuerpo) {
      const pedir = () =>
        puente("/puente/kv-lote", {
          method: "POST",
          headers: { "content-type": "application/json" },
          body: JSON.stringify(cuerpo),
        });
      const escribe = Boolean(cuerpo.escribir && Object.keys(cuerpo.escribir).length) || Boolean(cuerpo.borrar?.length);
      if (escribe) return (await escribir("kvLote", "llaves", pedir)).json();
      const r = await pedir();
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
