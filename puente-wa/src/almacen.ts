// El almacén del puente: todo lo que vive en el SQLite del Durable Object.
//
// En el CRM de origen la sesión de WhatsApp iba a una base D1 aparte. Aquí vive en el
// propio Durable Object (SQLite integrado): no se crea ningún recurso extra en
// Cloudflare, la sesión y el vigilante comparten dueño, y un solo escritor (el DO) la
// toca. Tablas:
//
//   wa_auth        la sesión de Baileys, CIFRADA (cifrado.ts)
//   wa_copias      copias diarias de la sesión (las mismas filas cifradas)
//   wa_envios      cada burbuja enviada: para los topes por minuto / día / destinatario
//   wa_enviados    ids de lo que mandó el puente (para no confundir su eco con la dueña)
//   wa_contactos   cuándo escribió cada cliente por última vez (¿es un envío «frío»?)
//   wa_pendientes  mensajes entrantes que Juan no pudo recibir (se reintentan)
//   wa_actividad   qué escribió la sesión, minuto a minuto (solo CUENTAS, nunca llaves): la señal
//                  de «está trabajando» contra «da vueltas reponiendo pre-keys» (caída del 24-nov)
//   wa_prekeys_podadas  respaldo (cifrado) de las pre-keys que se podaron; se puede deshacer
//   wa_lectura     mensajes que llegaron y NO se pudieron abrir, y los entregados a Juan, minuto a
//                  minuto (solo cuentas): el detector de «conectado pero sordo» (src/sordera.ts)
//   wa_apartados   pendientes que fallaron tantas veces que se apartaron para no tapar la cola (se
//                  devuelven a la cola solo a mano: `POST /api/apartados/reintentar`)
//   wa_envios_hechos  el resultado de cada `id_envio` reciente: el mismo pedido repetido no se reenvía
//
// El acceso al SQL va por una interfaz mínima (`SqlLike`) para poder probarlo con el
// SQLite de Node sin Cloudflare.

import type { Cifrador } from "./cifrado";
import type { Envio } from "../contenedor/lib/ritmo.mjs";
import { PREFIJO_PRE_KEY } from "../contenedor/lib/llaves.mjs";

/** Lo mínimo que se usa de `SqlStorage` de Cloudflare. */
export interface SqlLike {
  exec(consulta: string, ...enlaces: unknown[]): { toArray(): Record<string, any>[] };
}

export interface DepsAlmacen {
  sql: SqlLike;
  /** `ctx.storage.transactionSync`: o todo, o nada. */
  transaccion<T>(fn: () => T): T;
  cifrador: Cifrador;
  ahora(): number;
}

/** Copias de la sesión que se conservan en el Durable Object. */
export const COPIAS_A_CONSERVAR = 7;
/**
 * Cuántas pre-keys se conservan al podar (las de número más alto). Ver `/api/podar` y src/poda.ts.
 *
 * Mil, como la limpieza que destrabó el CRM de Baby Caleb el 24-nov-2026 (de 15.934 dejó 1.005):
 * Baileys sube 812 al vincular y repone de 5 en 5, así que las que todavía pueden estar en los
 * servidores de WhatsApp —o en un mensaje atrasado— son siempre de las más nuevas.
 */
export const PRE_KEYS_A_CONSERVAR = 1000;
/** Cuántos días se guarda el respaldo de lo podado (el CRM de origen lo borró a la semana de confirmar). */
export const RESPALDO_PODA_DIAS = 14;
/** Cuánto se guarda la actividad minuto a minuto. */
export const ACTIVIDAD_MS = 48 * 60 * 60 * 1000;
/** Filas por consulta al leer/escribir en lote (no pasarse de los límites de SQLite). */
export const FILAS_POR_IDA = 90;

const DIA_MS = 24 * 60 * 60 * 1000;
/** Cuánto se recuerda lo enviado: lo que tarda en volver un eco tras un reinicio. */
const ENVIADOS_MS = 2 * 60 * 60 * 1000;
/** Un cliente que no ha escrito en tanto tiempo se considera «nuevo» para los topes. */
export const CONTACTO_VIGENTE_MS = 30 * DIA_MS;
/** Cuánto se guardan los entrantes que Juan no pudo recibir. */
export const PENDIENTE_MAX_MS = 48 * 60 * 60 * 1000;
export const PENDIENTES_MAX = 500;
/**
 * Cuánto se recuerda el resultado de un `id_envio` (2026-12-10). Juan repite un envío fallido enseguida (dentro del
 * mismo turno) y Odoo, a lo más, al minuto: 15 min cubre los dos con holgura, y pasado eso un pedido igual ya es
 * otro pedido (la vendedora lo volvió a mandar a propósito).
 */
export const ENVIO_HECHO_MS = 15 * 60_000;

/** Un mensaje apartado tal como se puede mostrar: sin el mensaje ni quién lo mandó (ver `listarApartados`). */
export interface ApartadoVisible {
  id: number;
  llego_hace_min: number;
  apartado_hace_min: number;
  intentos: number;
  /** Llegó hace más de 48 h: ya no vuelve a la cola (y la poda lo borra). */
  vencido: boolean;
}

export interface FilaCruda {
  clave: string;
  valor: string;
  actualizado_en: number;
}

export interface EstadoSesion {
  total: number;
  preKeys: number;
  appState: number;
  lidMapping: number;
  credsActualizadaEn: string | null;
  vinculado: boolean;
  /** `nextPreKeyId` de las credenciales (solo el número). */
  siguiente: number | null;
  /** `firstUnuploadedPreKeyId` de las credenciales (solo el número). */
  sinSubir: number | null;
  /**
   * La señal que de verdad dice que el dispositivo TERMINÓ de instalarse: si
   * `sinSubir == siguiente`, no queda ninguna llave por subir. Las otras (creds
   * presente, filas lid-mapping) salen en verde con el dispositivo a medio
   * instalar — fue lo que hizo pasar por buena una prueba rota en el CRM de origen.
   */
  instalacionCompleta: boolean | null;
}

/** Cuentas de lo que escribió la sesión (y de los mensajes de clientas entregados) en un rato. */
export interface ConteoActividad {
  preKeysNuevas: number;
  preKeysUsadas: number;
  trafico: number;
  lotesSoloPreKeys: number;
  creds: number;
  entrantes: number;
}

export interface ResumenActividad extends ConteoActividad {
  /** El último momento con trabajo real (tráfico de llaves o un mensaje entregado), o null. */
  ultimoProgresoEn: number | null;
}

export function iniciarEsquema(sql: SqlLike): void {
  const sentencias = [
    `CREATE TABLE IF NOT EXISTS wa_auth (
       clave TEXT PRIMARY KEY, valor TEXT NOT NULL, actualizado_en INTEGER NOT NULL)`,
    `CREATE INDEX IF NOT EXISTS idx_wa_auth_actualizado ON wa_auth (actualizado_en)`,
    `CREATE TABLE IF NOT EXISTS wa_copias (
       copia TEXT NOT NULL, clave TEXT NOT NULL, valor TEXT NOT NULL, actualizado_en INTEGER NOT NULL,
       PRIMARY KEY (copia, clave))`,
    `CREATE TABLE IF NOT EXISTS wa_copias_meta (
       copia TEXT PRIMARY KEY, creada_en INTEGER NOT NULL, filas INTEGER NOT NULL)`,
    `CREATE TABLE IF NOT EXISTS wa_envios (
       id INTEGER PRIMARY KEY AUTOINCREMENT, ts INTEGER NOT NULL, para TEXT NOT NULL, frio INTEGER NOT NULL DEFAULT 0)`,
    `CREATE INDEX IF NOT EXISTS idx_wa_envios_ts ON wa_envios (ts)`,
    `CREATE TABLE IF NOT EXISTS wa_enviados (id TEXT PRIMARY KEY, ts INTEGER NOT NULL)`,
    `CREATE TABLE IF NOT EXISTS wa_contactos (celular TEXT PRIMARY KEY, ultimo_entrante INTEGER NOT NULL)`,
    `CREATE TABLE IF NOT EXISTS wa_pendientes (
       id INTEGER PRIMARY KEY AUTOINCREMENT, creado_en INTEGER NOT NULL,
       intentos INTEGER NOT NULL DEFAULT 0, cuerpo TEXT NOT NULL)`,
    `CREATE TABLE IF NOT EXISTS wa_actividad (
       minuto INTEGER PRIMARY KEY,
       prekeys_nuevas INTEGER NOT NULL DEFAULT 0, prekeys_usadas INTEGER NOT NULL DEFAULT 0,
       trafico INTEGER NOT NULL DEFAULT 0, lotes_solo_prekeys INTEGER NOT NULL DEFAULT 0,
       creds INTEGER NOT NULL DEFAULT 0, entrantes INTEGER NOT NULL DEFAULT 0,
       ultimo_progreso_en INTEGER)`,
    `CREATE TABLE IF NOT EXISTS wa_prekeys_podadas (
       clave TEXT PRIMARY KEY, valor TEXT NOT NULL, actualizado_en INTEGER NOT NULL, podada_en INTEGER NOT NULL)`,
    `CREATE INDEX IF NOT EXISTS idx_wa_prekeys_podadas_en ON wa_prekeys_podadas (podada_en)`,
    // 2026-12-10, «conectado pero sordo». Tablas nuevas, no columnas nuevas: `CREATE TABLE IF NOT EXISTS` basta en
    // un Durable Object que ya tiene datos (no hace falta migrar nada).
    `CREATE TABLE IF NOT EXISTS wa_lectura (
       minuto INTEGER PRIMARY KEY, ilegibles INTEGER NOT NULL DEFAULT 0, entregados INTEGER NOT NULL DEFAULT 0)`,
    `CREATE TABLE IF NOT EXISTS wa_apartados (
       id INTEGER PRIMARY KEY, creado_en INTEGER NOT NULL, intentos INTEGER NOT NULL,
       cuerpo TEXT NOT NULL, apartado_en INTEGER NOT NULL)`,
    `CREATE TABLE IF NOT EXISTS wa_envios_hechos (
       id_envio TEXT PRIMARY KEY, ts INTEGER NOT NULL, status INTEGER NOT NULL, cuerpo TEXT NOT NULL)`,
  ];
  // Una sentencia por llamada: no se depende de que `exec` admita varias.
  for (const s of sentencias) sql.exec(s);
}

function pedazos<T>(lista: T[], tamano: number): T[][] {
  const salida: T[][] = [];
  for (let i = 0; i < lista.length; i += tamano) salida.push(lista.slice(i, i + tamano));
  return salida;
}

export type Almacen = ReturnType<typeof crearAlmacen>;

export function crearAlmacen({ sql, transaccion, cifrador, ahora }: DepsAlmacen) {
  const filas = <T = Record<string, any>>(consulta: string, ...enlaces: unknown[]) =>
    sql.exec(consulta, ...enlaces).toArray() as T[];

  // ── La sesión (cifrada) ──────────────────────────────────────────────────

  async function get(clave: string): Promise<string | null> {
    const [fila] = filas<{ valor: string }>("SELECT valor FROM wa_auth WHERE clave = ?", clave);
    return fila ? cifrador.descifrar(clave, fila.valor) : null;
  }

  async function set(clave: string, valor: string): Promise<void> {
    const cifrado = await cifrador.cifrar(clave, valor);
    const t = ahora();
    sql.exec(
      `INSERT INTO wa_auth (clave, valor, actualizado_en) VALUES (?, ?, ?)
       ON CONFLICT(clave) DO UPDATE SET valor = excluded.valor, actualizado_en = excluded.actualizado_en`,
      clave,
      cifrado,
      t,
    );
  }

  async function del(clave: string): Promise<void> {
    sql.exec("DELETE FROM wa_auth WHERE clave = ?", clave);
  }

  /**
   * Lee y escribe MUCHAS claves en una sola petición. Es lo que hace que el canal se
   * pueda vincular: al emparejar, WhatsApp exige subir 812 llaves en menos de 30 s y
   * Baileys las entrega todas de una vez (ver contenedor/lib/auth-remoto.mjs).
   *
   * Los valores son texto JSON ya serializado por Baileys; aquí no se interpretan.
   * Todo el cifrado se hace ANTES de abrir la transacción (WebCrypto es asíncrono y
   * `transactionSync` no admite esperas), y la escritura entera es atómica.
   */
  async function lote(cuerpo: {
    leer?: string[];
    escribir?: Record<string, string>;
    borrar?: string[];
  }): Promise<{ ok: true; leidas: number; escritas: number; borradas: number; valores: Record<string, string | null> }> {
    const valores: Record<string, string | null> = {};

    if (cuerpo.leer?.length) {
      for (const grupo of pedazos(cuerpo.leer, FILAS_POR_IDA)) {
        const huecos = grupo.map(() => "?").join(",");
        const encontradas = filas<{ clave: string; valor: string }>(
          `SELECT clave, valor FROM wa_auth WHERE clave IN (${huecos})`,
          ...grupo,
        );
        const claros = await Promise.all(encontradas.map((f) => cifrador.descifrar(f.clave, f.valor)));
        encontradas.forEach((f, i) => {
          valores[f.clave] = claros[i];
        });
      }
      // Las que no existen se devuelven como null EXPLÍCITO. Baileys distingue «no la
      // tengo» de «no pregunté», y omitirlas confundiría las dos.
      for (const clave of cuerpo.leer) if (!(clave in valores)) valores[clave] = null;
    }

    const pares = Object.entries(cuerpo.escribir ?? {});
    const cifradas = await Promise.all(pares.map(([clave, valor]) => cifrador.cifrar(clave, valor)));
    const borrar = cuerpo.borrar ?? [];
    const t = ahora();

    if (pares.length || borrar.length) {
      transaccion(() => {
        pares.forEach(([clave], i) => {
          sql.exec(
            `INSERT INTO wa_auth (clave, valor, actualizado_en) VALUES (?, ?, ?)
             ON CONFLICT(clave) DO UPDATE SET valor = excluded.valor, actualizado_en = excluded.actualizado_en`,
            clave,
            cifradas[i],
            t,
          );
        });
        for (const grupo of pedazos(borrar, FILAS_POR_IDA)) {
          sql.exec(`DELETE FROM wa_auth WHERE clave IN (${grupo.map(() => "?").join(",")})`, ...grupo);
        }
      });
    }

    return {
      ok: true,
      leidas: Object.keys(valores).length,
      escritas: pares.length,
      borradas: borrar.length,
      valores,
    };
  }

  /** ¿Hay sesión guardada? (Sin descifrar nada: es una sola consulta barata.) */
  function hayCreds(): boolean {
    return filas("SELECT 1 AS x FROM wa_auth WHERE clave = 'creds'").length > 0;
  }

  /**
   * Cuántas credenciales hay y de cuándo. Es el mejor testigo de que el canal está
   * vivo y de que terminó de instalarse. Solo se exponen NÚMEROS, nunca material.
   */
  async function estadoSesion(): Promise<EstadoSesion> {
    const [r] = filas<{ total: number; preKeys: number; appState: number; lidMapping: number; credsEn: number | null }>(
      `SELECT COUNT(*) AS total,
              COALESCE(SUM(CASE WHEN clave LIKE 'pre-key-%' THEN 1 ELSE 0 END), 0) AS preKeys,
              COALESCE(SUM(CASE WHEN clave LIKE 'app-state-sync-key-%' THEN 1 ELSE 0 END), 0) AS appState,
              COALESCE(SUM(CASE WHEN clave LIKE 'lid-mapping%' THEN 1 ELSE 0 END), 0) AS lidMapping,
              MAX(CASE WHEN clave = 'creds' THEN actualizado_en END) AS credsEn
         FROM wa_auth`,
    );
    let siguiente: number | null = null;
    let sinSubir: number | null = null;
    if (r.credsEn) {
      try {
        const claro = await get("creds");
        const c = claro ? (JSON.parse(claro) as { nextPreKeyId?: unknown; firstUnuploadedPreKeyId?: unknown }) : null;
        if (typeof c?.nextPreKeyId === "number") siguiente = c.nextPreKeyId;
        if (typeof c?.firstUnuploadedPreKeyId === "number") sinSubir = c.firstUnuploadedPreKeyId;
      } catch {
        // Si no se puede leer (clave equivocada) los números quedan en null y se nota.
      }
    }
    return {
      total: r.total,
      preKeys: r.preKeys,
      appState: r.appState,
      lidMapping: r.lidMapping,
      credsActualizadaEn: r.credsEn ? new Date(r.credsEn).toISOString() : null,
      vinculado: Boolean(r.credsEn),
      siguiente,
      sinSubir,
      instalacionCompleta: siguiente === null || sinSubir === null ? null : siguiente === sinSubir,
    };
  }

  /** Cuántas pre-keys hay guardadas. */
  function contarPreKeys(): number {
    return filas<{ n: number }>(`SELECT COUNT(*) AS n FROM wa_auth WHERE clave LIKE '${PREFIJO_PRE_KEY}%'`)[0].n;
  }

  /**
   * Poda las pre-keys viejas y conserva las `conservar` de NÚMERO más alto (las más nuevas).
   *
   * Por número y no por fecha: Baileys las numera en orden y las 812 del vínculo llevan todas la
   * misma hora, así que la fecha no dice cuál es más nueva. Las que se borran quedan antes en
   * `wa_prekeys_podadas` (las MISMAS filas cifradas) y se pueden devolver con `deshacerUltimaPoda()`.
   *
   * NUNCA toca `creds` (la identidad del dispositivo: tocarla obligaría a escanear el QR) ni ninguna
   * otra llave: solo filas `pre-key-*`. Todo en una transacción: o se respalda y se borra, o nada.
   * Devuelve cuántas se borraron.
   */
  function podarPreKeys(conservar = PRE_KEYS_A_CONSERVAR): number {
    const antes = contarPreKeys();
    if (antes <= conservar) return 0;
    const t = ahora();
    // Las que sobran: todas menos las `conservar` de número más alto. «pre-key-» son 8 caracteres.
    const sobrantes = `SELECT clave FROM wa_auth WHERE clave LIKE '${PREFIJO_PRE_KEY}%'
                        ORDER BY CAST(SUBSTR(clave, 9) AS INTEGER) DESC LIMIT -1 OFFSET ?`;
    transaccion(() => {
      sql.exec(
        `INSERT INTO wa_prekeys_podadas (clave, valor, actualizado_en, podada_en)
           SELECT clave, valor, actualizado_en, ? FROM wa_auth WHERE clave IN (${sobrantes})
           ON CONFLICT(clave) DO UPDATE SET valor = excluded.valor, actualizado_en = excluded.actualizado_en,
                                            podada_en = excluded.podada_en`,
        t,
        conservar,
      );
      sql.exec(`DELETE FROM wa_auth WHERE clave IN (${sobrantes})`, conservar);
    });
    return antes - contarPreKeys();
  }

  /**
   * Devuelve a la sesión las pre-keys de la ÚLTIMA poda (por si alguna hacía falta). No pisa una
   * llave que exista. Saca esas filas del respaldo. Devuelve cuántas volvieron.
   */
  function deshacerUltimaPoda(): { restauradas: number; podadaEn: string | null } {
    const [r] = filas<{ t: number | null }>("SELECT MAX(podada_en) AS t FROM wa_prekeys_podadas");
    if (!r?.t) return { restauradas: 0, podadaEn: null };
    const antes = contarPreKeys();
    transaccion(() => {
      sql.exec(
        `INSERT INTO wa_auth (clave, valor, actualizado_en)
           SELECT clave, valor, actualizado_en FROM wa_prekeys_podadas WHERE podada_en = ?
           ON CONFLICT(clave) DO NOTHING`,
        r.t,
      );
      sql.exec("DELETE FROM wa_prekeys_podadas WHERE podada_en = ?", r.t);
    });
    return { restauradas: contarPreKeys() - antes, podadaEn: new Date(r.t).toISOString() };
  }

  /** Cuántas pre-keys hay en el respaldo de la poda y de cuándo es la última. */
  function respaldoDePoda(): { llaves: number; ultimaPodaEn: string | null } {
    const [r] = filas<{ n: number; t: number | null }>("SELECT COUNT(*) AS n, MAX(podada_en) AS t FROM wa_prekeys_podadas");
    return { llaves: r.n, ultimaPodaEn: r.t ? new Date(r.t).toISOString() : null };
  }

  /** Borra del respaldo lo podado hace más de `RESPALDO_PODA_DIAS` (para entonces, si algo faltaba, ya se notó). */
  function purgarRespaldoDePoda(): number {
    const limite = ahora() - RESPALDO_PODA_DIAS * DIA_MS;
    const [r] = filas<{ n: number }>("SELECT COUNT(*) AS n FROM wa_prekeys_podadas WHERE podada_en < ?", limite);
    if (r.n) sql.exec("DELETE FROM wa_prekeys_podadas WHERE podada_en < ?", limite);
    return r.n;
  }

  // ── Actividad de la sesión (solo cuentas) ────────────────────────────────

  /**
   * Suma a la cuenta del minuto actual. `progreso` = hubo trabajo real (tráfico de llaves, pre-keys
   * usadas o un mensaje entregado): se anota la hora exacta para saber «desde cuándo no avanza».
   */
  function anotarActividad(c: Partial<ConteoActividad>, progreso: boolean): void {
    const t = ahora();
    sql.exec(
      `INSERT INTO wa_actividad (minuto, prekeys_nuevas, prekeys_usadas, trafico, lotes_solo_prekeys, creds, entrantes, ultimo_progreso_en)
       VALUES (?, ?, ?, ?, ?, ?, ?, ?)
       ON CONFLICT(minuto) DO UPDATE SET
         prekeys_nuevas = prekeys_nuevas + excluded.prekeys_nuevas,
         prekeys_usadas = prekeys_usadas + excluded.prekeys_usadas,
         trafico = trafico + excluded.trafico,
         lotes_solo_prekeys = lotes_solo_prekeys + excluded.lotes_solo_prekeys,
         creds = creds + excluded.creds,
         entrantes = entrantes + excluded.entrantes,
         ultimo_progreso_en = NULLIF(MAX(COALESCE(ultimo_progreso_en, 0), COALESCE(excluded.ultimo_progreso_en, 0)), 0)`,
      Math.floor(t / 60_000),
      c.preKeysNuevas ?? 0,
      c.preKeysUsadas ?? 0,
      c.trafico ?? 0,
      c.lotesSoloPreKeys ?? 0,
      c.creds ?? 0,
      c.entrantes ?? 0,
      progreso ? t : null,
    );
  }

  /** Lo que se escribió desde `desde` (ms), sumado. */
  function actividadDesde(desde: number): ResumenActividad {
    const [r] = filas<Record<string, number | null>>(
      `SELECT COALESCE(SUM(prekeys_nuevas), 0) AS preKeysNuevas, COALESCE(SUM(prekeys_usadas), 0) AS preKeysUsadas,
              COALESCE(SUM(trafico), 0) AS trafico, COALESCE(SUM(lotes_solo_prekeys), 0) AS lotesSoloPreKeys,
              COALESCE(SUM(creds), 0) AS creds, COALESCE(SUM(entrantes), 0) AS entrantes,
              MAX(ultimo_progreso_en) AS ultimoProgresoEn
         FROM wa_actividad WHERE minuto >= ?`,
      Math.floor(desde / 60_000),
    );
    return {
      preKeysNuevas: Number(r.preKeysNuevas),
      preKeysUsadas: Number(r.preKeysUsadas),
      trafico: Number(r.trafico),
      lotesSoloPreKeys: Number(r.lotesSoloPreKeys),
      creds: Number(r.creds),
      entrantes: Number(r.entrantes),
      ultimoProgresoEn: r.ultimoProgresoEn ?? null,
    };
  }

  /**
   * El último momento con trabajo real desde `desde` (por defecto, todo lo guardado: 48 h), o null.
   * La vigilancia mira solo las últimas horas: un progreso más viejo ya no cambia ninguna decisión.
   */
  function ultimoProgresoEn(desde = 0): number | null {
    const [r] = filas<{ t: number | null }>(
      "SELECT MAX(ultimo_progreso_en) AS t FROM wa_actividad WHERE minuto >= ?",
      Math.floor(desde / 60_000),
    );
    return r?.t ?? null;
  }

  /**
   * Hora por hora desde `desde`: la misma lectura que destapó la caída del CRM de origen (si una
   * hora solo tiene pre-keys nuevas y nada más, el puente estaba en bucle).
   */
  function actividadPorHora(desde: number): (ConteoActividad & { hora: string })[] {
    return filas<Record<string, number>>(
      `SELECT minuto / 60 AS h, SUM(prekeys_nuevas) AS preKeysNuevas, SUM(prekeys_usadas) AS preKeysUsadas,
              SUM(trafico) AS trafico, SUM(lotes_solo_prekeys) AS lotesSoloPreKeys, SUM(creds) AS creds,
              SUM(entrantes) AS entrantes
         FROM wa_actividad WHERE minuto >= ? GROUP BY h ORDER BY h`,
      Math.floor(desde / 60_000),
    ).map((f) => ({
      hora: new Date(Number(f.h) * 3_600_000).toISOString(),
      preKeysNuevas: Number(f.preKeysNuevas),
      preKeysUsadas: Number(f.preKeysUsadas),
      trafico: Number(f.trafico),
      lotesSoloPreKeys: Number(f.lotesSoloPreKeys),
      creds: Number(f.creds),
      entrantes: Number(f.entrantes),
    }));
  }

  /** Olvida la actividad (y la lectura, y los apartados) de hace más de 48 h: nada crece sin límite. */
  function podarActividad(): void {
    const minuto = Math.floor((ahora() - ACTIVIDAD_MS) / 60_000);
    sql.exec("DELETE FROM wa_actividad WHERE minuto < ?", minuto);
    sql.exec("DELETE FROM wa_lectura WHERE minuto < ?", minuto);
    sql.exec("DELETE FROM wa_apartados WHERE apartado_en < ?", ahora() - PENDIENTE_MAX_MS);
  }

  // ── Lectura: lo que llegó y no se pudo abrir (src/sordera.ts) ────────────

  /** Suma a la cuenta del minuto actual: mensajes ilegibles (los avisa el contenedor) o entregados a Juan. */
  function anotarLectura(c: { ilegibles?: number; entregados?: number }): void {
    sql.exec(
      `INSERT INTO wa_lectura (minuto, ilegibles, entregados) VALUES (?, ?, ?)
       ON CONFLICT(minuto) DO UPDATE SET
         ilegibles = ilegibles + excluded.ilegibles, entregados = entregados + excluded.entregados`,
      Math.floor(ahora() / 60_000),
      c.ilegibles ?? 0,
      c.entregados ?? 0,
    );
  }

  /** Lo que se contó desde `desde` (ms), sumado, y cuándo llegó el último ilegible (minuto, aproximado). */
  function lecturaDesde(desde: number): { ilegibles: number; entregados: number; ultimoIlegibleEn: number | null } {
    const [r] = filas<Record<string, number | null>>(
      `SELECT COALESCE(SUM(ilegibles), 0) AS ilegibles, COALESCE(SUM(entregados), 0) AS entregados,
              MAX(CASE WHEN ilegibles > 0 THEN minuto END) AS ultimo
         FROM wa_lectura WHERE minuto >= ?`,
      Math.floor(desde / 60_000),
    );
    return { ilegibles: Number(r.ilegibles), entregados: Number(r.entregados), ultimoIlegibleEn: r.ultimo === null ? null : Number(r.ultimo) * 60_000 };
  }

  /** Cuándo escribió la última clienta (de `wa_contactos`, que no se borra), o null. */
  function ultimoEntranteEn(): number | null {
    const [r] = filas<{ t: number | null }>("SELECT MAX(ultimo_entrante) AS t FROM wa_contactos");
    return r?.t ?? null;
  }

  /** Vuelve a cifrar con la clave ACTUAL todo lo que esté con la anterior (rotación de clave). */
  async function recifrar(): Promise<{ revisadas: number; recifradas: number }> {
    const todas = filas<FilaCruda>("SELECT clave, valor, actualizado_en FROM wa_auth");
    const pendientes = todas.filter((f) => !cifrador.esActual(f.valor));
    const nuevas: { clave: string; valor: string }[] = [];
    for (const f of pendientes) {
      nuevas.push({ clave: f.clave, valor: await cifrador.cifrar(f.clave, await cifrador.descifrar(f.clave, f.valor)) });
    }
    transaccion(() => {
      for (const n of nuevas) sql.exec("UPDATE wa_auth SET valor = ? WHERE clave = ?", n.valor, n.clave);
    });
    return { revisadas: todas.length, recifradas: nuevas.length };
  }

  // ── Copias de la sesión ──────────────────────────────────────────────────

  /** `2026-10-09T03-17-00Z`: ordenable y sin caracteres que estorben en un nombre de archivo. */
  function idDeCopia(t: number): string {
    return new Date(t).toISOString().replace(/\.\d+Z$/, "Z").replace(/:/g, "-");
  }

  /**
   * Copia de la sesión: las MISMAS filas cifradas (nada en claro). Es atómica y se
   * hace dentro del propio SQLite. Conserva las últimas `COPIAS_A_CONSERVAR`.
   * Si ya existe una copia con ese id (mismo segundo) la reemplaza.
   */
  function copiar(): { copia: string; filas: number } {
    const t = ahora();
    const copia = idDeCopia(t);
    let n = 0;
    transaccion(() => {
      sql.exec("DELETE FROM wa_copias WHERE copia = ?", copia);
      sql.exec(
        "INSERT INTO wa_copias (copia, clave, valor, actualizado_en) SELECT ?, clave, valor, actualizado_en FROM wa_auth",
        copia,
      );
      n = filas<{ n: number }>("SELECT COUNT(*) AS n FROM wa_copias WHERE copia = ?", copia)[0].n;
      sql.exec(
        "INSERT INTO wa_copias_meta (copia, creada_en, filas) VALUES (?, ?, ?) ON CONFLICT(copia) DO UPDATE SET creada_en = excluded.creada_en, filas = excluded.filas",
        copia,
        t,
        n,
      );
      const sobrantes = filas<{ copia: string }>(
        "SELECT copia FROM wa_copias_meta ORDER BY creada_en DESC LIMIT -1 OFFSET ?",
        COPIAS_A_CONSERVAR,
      );
      for (const s of sobrantes) {
        sql.exec("DELETE FROM wa_copias WHERE copia = ?", s.copia);
        sql.exec("DELETE FROM wa_copias_meta WHERE copia = ?", s.copia);
      }
    });
    return { copia, filas: n };
  }

  function listarCopias(): { copia: string; creada: string; filas: number }[] {
    return filas<{ copia: string; creada_en: number; filas: number }>(
      "SELECT copia, creada_en, filas FROM wa_copias_meta ORDER BY creada_en DESC",
    ).map((c) => ({ copia: c.copia, creada: new Date(c.creada_en).toISOString(), filas: c.filas }));
  }

  function ultimaCopiaEn(): number | null {
    const [r] = filas<{ t: number | null }>("SELECT MAX(creada_en) AS t FROM wa_copias_meta");
    return r?.t ?? null;
  }

  /** Las filas (cifradas) de una copia; para exportarla a R2. */
  function filasDeCopia(copia: string): FilaCruda[] {
    return filas<FilaCruda>("SELECT clave, valor, actualizado_en FROM wa_copias WHERE copia = ? ORDER BY clave", copia);
  }

  /**
   * Restaura la sesión desde unas filas (de una copia propia o importadas de R2).
   *
   * Antes de tocar nada comprueba que haya una fila `creds` Y que se pueda
   * descifrar con la clave actual: restaurar una copia hecha con otra clave dejaría
   * la sesión ilegible y peor que como estaba. Reemplaza TODO `wa_auth` de forma
   * atómica. Quien llama debe tener el contenedor APAGADO (si no, volvería a
   * escribir encima).
   */
  async function restaurar(entrada: FilaCruda[]): Promise<{ filas: number }> {
    const creds = entrada.find((f) => f.clave === "creds");
    if (!creds) throw new Error("La copia no trae las credenciales (fila «creds»): no se restaura.");
    await cifrador.descifrar("creds", creds.valor); // lanza si es de otra clave o está alterada
    transaccion(() => {
      sql.exec("DELETE FROM wa_auth");
      for (const f of entrada) {
        sql.exec(
          "INSERT INTO wa_auth (clave, valor, actualizado_en) VALUES (?, ?, ?)",
          f.clave,
          f.valor,
          f.actualizado_en,
        );
      }
    });
    return { filas: entrada.length };
  }

  /**
   * Borra la sesión ENTERA (al desvincular): credenciales, llaves de Signal, pre-keys, estado de la app y el respaldo
   * de la poda. Antes se borraban solo las credenciales y lo demás de la identidad vieja se quedaba; al volver a
   * vincular, la poda (que conserva las pre-keys de número más alto) podía quedarse justo con las viejas, y «deshacer
   * la poda» devolvía llaves de otra identidad. Primero se hace una copia (las mismas filas cifradas): se puede volver
   * atrás con `/api/restaurar`. Todo en una transacción.
   */
  function borrarSesion(): { borradas: number; copia: string | null } {
    const n = filas<{ n: number }>("SELECT COUNT(*) AS n FROM wa_auth")[0].n;
    const copia = n > 0 ? copiar().copia : null;
    transaccion(() => {
      sql.exec("DELETE FROM wa_auth");
      sql.exec("DELETE FROM wa_prekeys_podadas");
    });
    return { borradas: n, copia };
  }

  // ── Envíos y topes ───────────────────────────────────────────────────────

  function enviosRecientes(): Envio[] {
    const desde = ahora() - DIA_MS;
    sql.exec("DELETE FROM wa_envios WHERE ts < ?", desde);
    return filas<{ ts: number; para: string; frio: number }>(
      "SELECT ts, para, frio FROM wa_envios WHERE ts >= ?",
      desde,
    ).map((e) => ({ ts: e.ts, para: e.para, frio: e.frio === 1 }));
  }

  /** Reserva `cantidad` envíos; devuelve los ids de las filas para poder devolver el sobrante. */
  function reservarEnvios(para: string, cantidad: number, frio: boolean): number[] {
    const t = ahora();
    const ids: number[] = [];
    transaccion(() => {
      for (let i = 0; i < cantidad; i++) {
        sql.exec("INSERT INTO wa_envios (ts, para, frio) VALUES (?, ?, ?)", t, para, frio ? 1 : 0);
        ids.push(filas<{ id: number }>("SELECT last_insert_rowid() AS id")[0].id);
      }
    });
    return ids;
  }

  function liberarEnvios(ids: number[]): void {
    transaccion(() => {
      for (const id of ids) sql.exec("DELETE FROM wa_envios WHERE id = ?", id);
    });
  }

  function marcarEntrante(celular: string): void {
    sql.exec(
      `INSERT INTO wa_contactos (celular, ultimo_entrante) VALUES (?, ?)
       ON CONFLICT(celular) DO UPDATE SET ultimo_entrante = excluded.ultimo_entrante`,
      celular,
      ahora(),
    );
  }

  /** ¿Es alguien a quien se le escribe SIN que haya escrito primero (en los últimos 30 días)? */
  function esFrio(celular: string): boolean {
    const [r] = filas<{ ultimo_entrante: number }>(
      "SELECT ultimo_entrante FROM wa_contactos WHERE celular = ?",
      celular,
    );
    return !r || ahora() - r.ultimo_entrante > CONTACTO_VIGENTE_MS;
  }

  function anotarEnviados(ids: string[]): void {
    const t = ahora();
    transaccion(() => {
      sql.exec("DELETE FROM wa_enviados WHERE ts < ?", t - ENVIADOS_MS);
      for (const id of ids) {
        sql.exec("INSERT INTO wa_enviados (id, ts) VALUES (?, ?) ON CONFLICT(id) DO UPDATE SET ts = excluded.ts", id, t);
      }
    });
  }

  function enviadosRecientes(): { id: string; ts: number }[] {
    return filas<{ id: string; ts: number }>(
      "SELECT id, ts FROM wa_enviados WHERE ts >= ? ORDER BY ts",
      ahora() - ENVIADOS_MS,
    );
  }

  // ── Entrantes que Juan no pudo recibir ───────────────────────────────────

  async function encolarPendiente(cuerpo: string): Promise<number> {
    const cifrado = await cifrador.cifrar("pendiente", cuerpo);
    const t = ahora();
    let id = 0;
    transaccion(() => {
      sql.exec("DELETE FROM wa_pendientes WHERE creado_en < ?", t - PENDIENTE_MAX_MS);
      const [{ n }] = filas<{ n: number }>("SELECT COUNT(*) AS n FROM wa_pendientes");
      if (n >= PENDIENTES_MAX) {
        // Tope: se descarta el más viejo antes que crecer sin límite.
        sql.exec("DELETE FROM wa_pendientes WHERE id = (SELECT MIN(id) FROM wa_pendientes)");
      }
      sql.exec("INSERT INTO wa_pendientes (creado_en, cuerpo) VALUES (?, ?)", t, cifrado);
      id = filas<{ id: number }>("SELECT last_insert_rowid() AS id")[0].id;
    });
    return id;
  }

  async function pendientes(limite: number): Promise<{ id: number; intentos: number; cuerpo: string }[]> {
    const lista = filas<{ id: number; intentos: number; cuerpo: string }>(
      "SELECT id, intentos, cuerpo FROM wa_pendientes ORDER BY id LIMIT ?",
      limite,
    );
    return Promise.all(lista.map(async (p) => ({ ...p, cuerpo: await cifrador.descifrar("pendiente", p.cuerpo) })));
  }

  function contarPendientes(): number {
    return filas<{ n: number }>("SELECT COUNT(*) AS n FROM wa_pendientes")[0].n;
  }

  function borrarPendiente(id: number): void {
    sql.exec("DELETE FROM wa_pendientes WHERE id = ?", id);
  }

  function fallarPendiente(id: number): void {
    sql.exec("UPDATE wa_pendientes SET intentos = intentos + 1 WHERE id = ?", id);
  }

  /**
   * Aparta pendientes que ya fallaron muchas veces mientras otros SÍ entraban (2026-12-10): no tapan la cola. Siguen
   * cifrados, se guardan 48 h como los pendientes, y NO se reintentan solos (ver docs/JUAN_PUENTE.md).
   */
  function apartarPendientes(ids: number[]): number {
    if (!ids.length) return 0;
    const t = ahora();
    let movidos = 0;
    transaccion(() => {
      for (const id of ids) {
        const [p] = filas<{ id: number }>("SELECT id FROM wa_pendientes WHERE id = ?", id);
        if (!p) continue;
        sql.exec(
          `INSERT OR REPLACE INTO wa_apartados (id, creado_en, intentos, cuerpo, apartado_en)
             SELECT id, creado_en, intentos, cuerpo, ? FROM wa_pendientes WHERE id = ?`,
          t,
          id,
        );
        sql.exec("DELETE FROM wa_pendientes WHERE id = ?", id);
        movidos += 1;
      }
    });
    return movidos;
  }

  function contarApartados(): number {
    return filas<{ n: number }>("SELECT COUNT(*) AS n FROM wa_apartados")[0].n;
  }

  /**
   * Los apartados como se pueden mostrar (`GET /api/apartados`): solo el id, cuánto hace que llegaron y que se apartaron,
   * cuántas veces fallaron y si ya pasaron las 48 h de la cola. NUNCA el mensaje (sigue cifrado) ni quién lo mandó.
   */
  function listarApartados(): ApartadoVisible[] {
    const t = ahora();
    const minutos = (desde: number) => Math.max(0, Math.floor((t - desde) / 60_000));
    return filas<{ id: number; creado_en: number; intentos: number; apartado_en: number }>(
      "SELECT id, creado_en, intentos, apartado_en FROM wa_apartados ORDER BY id",
    ).map((f) => ({
      id: Number(f.id),
      llego_hace_min: minutos(Number(f.creado_en)),
      apartado_hace_min: minutos(Number(f.apartado_en)),
      intentos: Number(f.intentos),
      vencido: Number(f.creado_en) < t - PENDIENTE_MAX_MS,
    }));
  }

  /**
   * Reintentar a mano (2026-12-10, `POST /api/apartados/reintentar`): los apartados vuelven a la cola de pendientes con su
   * MISMO id —así van primero, en el orden en que llegaron— y con los intentos en cero; la vigilancia se los entrega a Juan
   * como a cualquier pendiente. Siguen cifrados: aquí no se abre nada. Los que llegaron hace más de 48 h no vuelven (la cola
   * tampoco los guardaría) y se quedan hasta la poda; si la cola está llena, los que no caben se quedan apartados.
   * Idempotente: otra llamada ya no encuentra nada que devolver.
   */
  function devolverApartados(): { devueltos: number; vencidos: number; sinLugar: number } {
    const t = ahora();
    let devueltos = 0;
    let vencidos = 0;
    let sinLugar = 0;
    transaccion(() => {
      let lugar = Math.max(0, PENDIENTES_MAX - contarPendientes());
      for (const a of filas<{ id: number; creado_en: number }>("SELECT id, creado_en FROM wa_apartados ORDER BY id")) {
        if (Number(a.creado_en) < t - PENDIENTE_MAX_MS) {
          vencidos += 1;
          continue;
        }
        if (lugar <= 0) {
          sinLugar += 1;
          continue;
        }
        // Los ids de wa_pendientes no se reusan (AUTOINCREMENT): uno igual en la cola sería este mismo mensaje.
        if (!filas("SELECT id FROM wa_pendientes WHERE id = ?", a.id).length) {
          sql.exec(
            `INSERT INTO wa_pendientes (id, creado_en, intentos, cuerpo)
               SELECT id, creado_en, 0, cuerpo FROM wa_apartados WHERE id = ?`,
            a.id,
          );
          lugar -= 1;
        }
        sql.exec("DELETE FROM wa_apartados WHERE id = ?", a.id);
        devueltos += 1;
      }
    });
    return { devueltos, vencidos, sinLugar };
  }

  // ── Envíos ya hechos (idempotencia por `id_envio`) ───────────────────────

  /** El resultado guardado de ese `id_envio`, si es de hace menos de `ENVIO_HECHO_MS`. */
  function envioHecho(idEnvio: string): { status: number; cuerpo: unknown } | null {
    const [r] = filas<{ status: number; cuerpo: string }>(
      "SELECT status, cuerpo FROM wa_envios_hechos WHERE id_envio = ? AND ts >= ?",
      idEnvio,
      ahora() - ENVIO_HECHO_MS,
    );
    return r ? { status: Number(r.status), cuerpo: JSON.parse(r.cuerpo) } : null;
  }

  function anotarEnvioHecho(idEnvio: string, status: number, cuerpo: unknown): void {
    const t = ahora();
    transaccion(() => {
      sql.exec("DELETE FROM wa_envios_hechos WHERE ts < ?", t - ENVIO_HECHO_MS);
      sql.exec(
        `INSERT INTO wa_envios_hechos (id_envio, ts, status, cuerpo) VALUES (?, ?, ?, ?)
         ON CONFLICT(id_envio) DO UPDATE SET ts = excluded.ts, status = excluded.status, cuerpo = excluded.cuerpo`,
        idEnvio,
        t,
        status,
        JSON.stringify(cuerpo ?? null),
      );
    });
  }

  return {
    get,
    set,
    del,
    lote,
    hayCreds,
    estadoSesion,
    contarPreKeys,
    podarPreKeys,
    deshacerUltimaPoda,
    respaldoDePoda,
    purgarRespaldoDePoda,
    anotarActividad,
    actividadDesde,
    ultimoProgresoEn,
    actividadPorHora,
    podarActividad,
    ultimoEntranteEn,
    recifrar,
    copiar,
    listarCopias,
    ultimaCopiaEn,
    filasDeCopia,
    restaurar,
    borrarSesion,
    enviosRecientes,
    reservarEnvios,
    liberarEnvios,
    marcarEntrante,
    esFrio,
    anotarEnviados,
    enviadosRecientes,
    encolarPendiente,
    pendientes,
    contarPendientes,
    borrarPendiente,
    fallarPendiente,
    apartarPendientes,
    contarApartados,
    listarApartados,
    devolverApartados,
    anotarLectura,
    lecturaDesde,
    envioHecho,
    anotarEnvioHecho,
  };
}
