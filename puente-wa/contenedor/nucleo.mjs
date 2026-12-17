// @ts-check
// El núcleo del puente: sostiene el socket de WhatsApp (Baileys) y habla con el
// Worker. Todo llega INYECTADO (Baileys, la conexión con el Worker, el generador
// de QR, el reloj, el azar), así que se prueba entero con un doble de Baileys sin
// tocar WhatsApp. `servidor.mjs` es solo el cableado real (HTTP + Baileys de verdad).
//
// Cada `try` de este archivo tiene un incidente detrás. Ver la bitácora del CRM de
// origen (docs/bitacora-whatsapp-qr.md de crm-baby-caleb) y docs/JUAN_PUENTE.md
// antes de «simplificar» alguno. Los más caros:
//
//   · programarReconexion() encadena SIEMPRE el siguiente intento. Sin eso, un
//     fallo al leer las credenciales dejaba el canal mudo para siempre (16-sep).
//   · cerrarAnterior() + generaciones: dos sockets sobre el mismo número se
//     expulsan en ciclo.
//   · un error no capturado mata Node 22; el contenedor entraba en ciclo de caídas.
//   · un QR vencido (o de un socket ya cerrado) hace que el teléfono diga «revisa tu conexión»: el QR
//     vale lo que Baileys lo deja vivo (60 s el primero, 20 s los demás) y se olvida al cerrarse el socket.
//   · la carrera del 515 (2026-12-02): tras escanear, WhatsApp pide reconectar; reconectar sin esperar a que se
//     guarden las credenciales recién vinculadas leía las viejas y el vínculo fallaba. `conectar()` espera las
//     escrituras pendientes (y si hace falta usa las credenciales de memoria: lib/auth-remoto.mjs).
//   · QR a pedido (2026-12-02): cuando se acaban los códigos de una tanda, solo se abre otra si alguien pidió el QR
//     en los últimos 5 min; si no, queda quieto en «esperando-qr» hasta que el panel lo pida.
//   · el QR no se sirve con la sesión activa: cualquiera con acceso vincularía OTRO teléfono.
//   · PACIENCIA (caída del CRM de Baby Caleb, 24-nov-2026): al volver de un rato desconectado,
//     WhatsApp entrega de golpe todo lo atrasado y el puente tarda en procesarlo. Un vigilante
//     que lo recicla porque «tarda» lo corta a la mitad, y la vuelta siguiente encuentra todavía
//     más pendiente: así una caída de un rato se volvió un bucle de 14 horas. Aquí cada intento
//     de conexión vivo tiene su margen, y `/reconectar` NO interrumpe un intento en curso.
//   · «conectado pero sordo» (2026-12-10): una escritura de llaves que no se guardó dejaba la memoria y lo
//     guardado distintos, y a los minutos ningún mensaje se podía abrir. Ahora: si un lote de llaves no se guarda
//     (o el Worker dice que este contenedor ya no es el vigente), el contenedor sale con su propio código
//     (lib/salida.mjs) y el Durable Object lo levanta con la sesión guardada. Los mensajes que llegan y no se pueden
//     abrir se cuentan aparte (`ilegible`, lib/ilegibles.mjs) y se le avisan al Worker, que decide si reiniciar.
//   · memoria (2026-12-10): las descargas entrantes tienen tope de bytes y de tiempo, y si la memoria pasa el
//     umbral el contenedor se reinicia SOLO, en un momento sin envíos y con las llaves guardadas antes.

import { crearClienteKv, crearEstadoRemoto } from "./lib/auth-remoto.mjs";
import { ColaLlena, EsperaAgotada, crearCola } from "./lib/cola.mjs";
import { validarEnviar } from "./lib/contrato.mjs";
import { armarEntrante, descargarConTope } from "./lib/entrante.mjs";
import { enviarSecuencia } from "./lib/envio.mjs";
import { crearFiltroDeHistorial } from "./lib/historial.mjs";
import { vigilarDescifrado } from "./lib/ilegibles.mjs";
import { clasificarLlaves } from "./lib/llaves.mjs";
import { LIMITE_SALIENTE, MIMES_SALIENTES, nombreSeguro } from "./lib/medios.mjs";
import { VENTANA_MS, crearMedidor, crearSerie } from "./lib/metricas.mjs";
import { enmascarar, esChatDeUnaPersona, resolverDestino, sinDispositivo } from "./lib/numeros.mjs";
import { ATRASADO_VIGENTE_MS, crearRegistroDeEnvios, decidirUpsert } from "./lib/propios.mjs";
import { RITMO_POR_DEFECTO } from "./lib/ritmo.mjs";
import { SALIDA_LLAVES, SALIDA_MEMORIA } from "./lib/salida.mjs";

/** Cada cuánto se revisa a sí mismo. Mismo valor que VIGILANTE_MS en src/comun.ts. */
export const VIGILANTE_MS = 30_000;

/**
 * Cuánto se le deja a un intento de conexión cuya conexión sigue VIVA (abriendo o abierta)
 * antes de que el vigilante lo dé por perdido y abra otro.
 *
 * Antes eran 30 s (`VIGILANTE_MS`). En el `lite` (1/16 de procesador) el inicio de sesión,
 * reponer pre-keys y empezar a recibir lo atrasado puede tomar más que eso, y reciclar un
 * intento sano a la mitad es exactamente lo que armó el bucle del 24-nov. Un intento cuya
 * conexión ya MURIÓ (se cerró sin avisar) sigue teniendo solo `VIGILANTE_MS`: ahí no hay nada
 * que esperar. Baileys corta por su cuenta un intento colgado (latido de 30 s), así que esto
 * es solo la red de seguridad.
 */
export const GRACIA_INTENTO_MS = 2 * 60_000;

/**
 * De a cuántos mensajes se atiende un paquete grande. Baileys junta lo que llega al conectar
 * y lo entrega de una sola vez (cientos de mensajes en un evento); repartirlo en tandas y
 * ceder el turno entre una y otra deja que el proceso conteste su /estado y siga vivo para
 * el vigilante del Durable Object.
 */
export const LOTE_ENTRANTES = 25;

/**
 * Si WhatsApp nunca dice «ya te entregué todo lo atrasado», a los tantos minutos se deja de
 * considerar que el puente está «sincronizando» (solo afecta lo que se informa).
 */
export const SINCRONIZACION_MAXIMA_MS = 15 * 60_000;

const HORA_MS = 60 * 60_000;

/**
 * Cuánto vale cada QR: lo que Baileys lo deja vivo antes de mostrar el siguiente (`qrTimeout` por defecto de
 * Baileys 7: 60 s el primero de la tanda y 20 s cada uno de los demás; lib/Socket/socket.js).
 *
 * Servir uno vencido no da error: el teléfono lo lee, intenta emparejar contra un `ref` que ya no existe y muestra
 * «Revisa tu conexión y vuelve a intentarlo» —un mensaje que culpa a la red del dueño cuando el problema está de
 * este lado—. Antes se servía 45 s (más que los 20 s de los siguientes) y seguía saliendo después de cerrarse el
 * socket: hasta 25 s de un código muerto en la pantalla por cada tanda.
 */
export const QR_PRIMERO_MS = 60_000;
export const QR_SIGUIENTE_MS = 20_000;

/**
 * Mientras alguien pidió el QR hace menos que esto (el panel lo pide cada 2 s mientras lo muestra), al acabarse una
 * tanda de códigos se abre otra enseguida. Sin nadie mirando, el puente queda quieto en «esperando-qr»: no abre una
 * conexión tras otra con WhatsApp para generar códigos que nadie va a escanear.
 * También es la ventana de «vinculando»: tras un QR mostrado, la vigilancia no recicla nada (esperando a una persona).
 */
export const PEDIDO_QR_VIGENTE_MS = 5 * 60_000;

/**
 * Una tanda de códigos dura ~160 s (60 + 5 × 20). Si se cierra antes de esto no es que «se acabaron los códigos»:
 * algo falla, y se reintenta con la espera creciente de siempre (nunca un bucle apretado).
 */
export const TANDA_QR_MINIMA_MS = 30_000;

/** Cuánto se esperan las escrituras de la sesión antes de reconectar (la carrera del 515). */
export const ESPERA_ESCRITURAS_MS = 10_000;

/**
 * La versión de WhatsApp Web se consulta UNA vez por proceso y con este tope. Antes se consultaba en cada conexión
 * (también en el reinicio 515 de justo después de escanear) y sin tope: GitHub lento = vínculo lento.
 * Si no contesta, se usa la que trae Baileys (fija con la versión del paquete, package-lock.json).
 */
export const VERSION_TOPE_MS = 3_000;

/**
 * «Escribiendo…» mientras Juan piensa (2026-12-02): WhatsApp lo borra solo a los ~25 s, así que se repite cada
 * `PRESENCIA_REFRESCO_MS` mientras Juan siga trabajando, con un tope de `PRESENCIA_MAX_MS` desde el último pedido (si
 * Juan se cae a mitad, no queda «escribiendo» para siempre). Se corta al empezar a enviar o con «paused».
 */
export const PRESENCIA_REFRESCO_MS = 10_000;
export const PRESENCIA_MAX_MS = 90_000;
/** Un «escribiendo» que llega durante un envío a esa persona, o justo después, se ignora (saldría tras la respuesta). */
export const PRESENCIA_TRAS_ENVIO_MS = 5_000;
/** Cuántas conversaciones pueden estar «escribiendo» a la vez. */
export const PRESENCIAS_MAX = 30;
/**
 * La autolimpieza de memoria (2026-12-10). El contenedor `lite` tiene 256 MiB y la plataforma lo mata (137) al pasarse:
 * a mitad de un envío, sin guardar lo último de la sesión. Al 85 % del tope (≈ 218 MB en `lite`) quedan ~38 MB, lo
 * que ocupa un archivo de 12 MB pasando dos o tres veces por memoria (cifrado, descifrado, base64): se reinicia ANTES,
 * con orden. Dos muestras seguidas de la vigilancia (cada 30 s): un solo pico de una descarga no basta.
 */
export const MEMORIA_UMBRAL_FRACCION = 0.85;
export const MEMORIA_MUESTRAS_ALTAS = 2;
/**
 * Cuánto se espera, como mucho, un momento sin envíos ni entregas en curso para reiniciarse por memoria. Pasado eso se
 * sale igual: si no, lo que llega es el 137 de la plataforma, que es peor (a mitad de todo y sin guardar).
 */
export const SALIDA_ESPERA_MAX_MS = 2 * 60_000;
/** Lo que se espera a que terminen de guardarse las llaves antes de salir (SIGTERM o salida propia). */
export const CIERRE_ESPERA_ESCRITURAS_MS = 8_000;
/** Cuántos ids de mensajes ilegibles se recuerdan (para contar cada uno una vez aunque llegue por dos lados). */
const ILEGIBLES_RECORDADOS = 500;

/** Cómo aparece el puente en «Dispositivos vinculados» del teléfono del negocio (Baby Caleb, 2026-11-24). */
export const NAVEGADOR_POR_DEFECTO = ["Baby Caleb Panama", "Chrome", "1.0.0"];

// ── Reconectar sin que WhatsApp lo tome por un robot (traído de D'CASA, auditoría del 2026-12-03) ──────────────────
//
// Antes la cuenta de fallas volvía a 0 al ABRIR la conexión, y cada 515 también: una conexión que abre y se cae a los
// segundos, en ciclo, reintentaba cada 3 s para siempre. Ese patrón (y reintentar contra una cuenta restringida) es
// justo por lo que WhatsApp bloquea un número. Ahora la cuenta solo vuelve a 0 cuando la conexión DURÓ, cada espera
// lleva azar, y los cierres que dicen «cuenta restringida» dejan el puente quieto hasta que una persona decida.

/** Una conexión que duró abierta al menos esto fue buena: la próxima caída vuelve a esperar poco. */
export const ESTABLE_MS = 60_000;
/** Para olvidar los «otra sesión tomó el número» (440) hace falta bastante más. */
export const MUY_ESTABLE_MS = 30 * 60_000;
/** La reconexión que no es una falla (el primer 515 tras vincular, otra tanda de QR pedida). */
export const RECONEXION_RAPIDA_MS = 1000;
/** Variación al azar de cada espera (±): un puente que cae en ciclo no late con una firma exacta de máquina. */
export const AZAR_DE_ESPERA = 0.2;
/** Cuánto puede tardar en salir UN mensaje (texto / archivo) antes de dar la conexión por enferma. */
export const PLAZOS_DE_ENVIO = Object.freeze({ textoMs: 45_000, medioMs: 120_000, adornoMs: 10_000 });
/** Lo que puede tardar en bajar el video de un producto (hasta 16 MB) antes de mandarlo (2026-12-17). */
export const TIMEOUT_DESCARGA_VIDEO_MS = 45_000;
/** Tope para cerrar la sesión en WhatsApp al desvincular: si no contesta, la sesión se borra igual. */
export const LOGOUT_PLAZO_MS = 5000;
/** Tope para pedir la foto de perfil (un adorno: pasado esto, «sin foto»). */
export const FOTO_PLAZO_MS = 8000;
/** Tope para preguntarle a WhatsApp si un número existe, y cuánto se recuerda la respuesta. */
export const VERIFICAR_PLAZO_MS = 10_000;
export const VERIFICADO_VALE_MS = 24 * 60 * 60_000;

/** Códigos de cierre de WhatsApp que importan (DisconnectReason de Baileys y los de «Connection Failure»). */
const CIERRE = {
  loggedOut: 401,
  temporalmenteBloqueado: 402,
  prohibido: 403,
  clienteViejo: 405,
  cuentaCerrada: 406,
  timedOut: 408,
  connectionReplaced: 440,
  restartRequired: 515,
};

/**
 * Cierres que NO se arreglan reconectando y que insistir empeora: WhatsApp restringió o cerró la cuenta (402 temporal,
 * 403 y 406). El puente se queda quieto en «bloqueada» hasta que una persona decida («Reiniciar» o «Desvincular»).
 */
const CIERRES_DE_BLOQUEO = new Set([CIERRE.temporalmenteBloqueado, CIERRE.prohibido, CIERRE.cuentaCerrada]);

/** Qué quiere decir cada cierre, en palabras (sale en `ultimoError`, que se ve en /api/estado, el panel y Brian). */
const EXPLICACION_DEL_CIERRE = /** @type {Record<number, string>} */ ({
  401: "el teléfono desvinculó este dispositivo",
  402: "WhatsApp restringió la cuenta por un tiempo",
  403: "WhatsApp no deja entrar a esta cuenta",
  405: "WhatsApp pide una versión más nueva del cliente",
  406: "WhatsApp cerró la cuenta",
  408: "se perdió la conexión o se acabó el tiempo",
  428: "la conexión se cerró",
  440: "otra sesión tomó el número",
  500: "error de la sesión o del servidor",
  503: "WhatsApp no está disponible",
  515: "WhatsApp pidió reiniciar la conexión",
});

/**
 * Una promesa con tope de tiempo: si no termina, rechaza. Lo que se colgaba sin tope (cerrar sesión, la foto de perfil,
 * preguntar si un número existe) colgaba todo lo que venía detrás.
 * @template T
 * @param {Promise<T> | T} promesa @param {number} ms @param {string} que
 * @returns {Promise<T>}
 */
export function conPlazo(promesa, ms, que) {
  /** @type {ReturnType<typeof setTimeout> | undefined} */
  let reloj;
  const p = Promise.resolve(promesa);
  p.catch(() => {}); // si gana el tope, que su fallo tardío no quede «sin capturar»
  const tope = new Promise((_, rechazar) => {
    reloj = setTimeout(() => rechazar(new Error(`${que}: no contestó en ${Math.round(ms / 1000)} s`)), ms);
  });
  return /** @type {Promise<T>} */ (Promise.race([p, tope]).finally(() => clearTimeout(reloj)));
}

/**
 * Cuánto esperar con `n` fallas seguidas: 3 s, 6 s, 12 s… hasta 60 s; si pasan de diez, hasta 5 min.
 * @param {number} n
 */
export function esperaCreciente(n) {
  const tope = n > 10 ? 5 * 60_000 : 60_000;
  return Math.min(3000 * 2 ** (n - 1), tope);
}

/** Cuántos ids de mensajes entrantes se recuerdan para no entregar dos veces el mismo. */
const VISTOS_MAX = 1000;

/**
 * @typedef {{
 *   baileys: any,
 *   puente: import("./lib/auth-remoto.mjs").Puente,
 *   qr: { toDataURL(texto: string, opciones?: any): Promise<string> },
 *   logger: any,
 *   descargar: (url: string, opciones: any) => Promise<any>,
 *   config?: {
 *     ritmo?: import("./lib/ritmo.mjs").Ritmo,
 *     hostsPermitidos?: string[],
 *     navegador?: [string, string, string],
 *     vigilanteMs?: number,
 *     graciaIntentoMs?: number,
 *     verificarFrios?: boolean,
 *   },
 *   dormir?: (ms: number) => Promise<void>,
 *   ceder?: () => Promise<void>,
 *   azar?: () => number,
 *   log?: { log: (...a: any[]) => void, error: (...a: any[]) => void },
 *   medidor?: ReturnType<typeof crearMedidor>,
 *   salir?: (codigo: number, motivo: string) => void,
 * }} Dependencias
 *
 * `salir`: apagar el proceso con ese código (servidor.mjs: guarda lo pendiente y llama a `process.exit`). El núcleo
 * nunca sale por su cuenta: lo pide, y en las pruebas es un doble.
 */

/** @param {Dependencias} deps */
export function crearNucleo(deps) {
  const { baileys, puente, qr: generadorQr, logger, descargar } = deps;
  const ritmo = deps.config?.ritmo ?? RITMO_POR_DEFECTO;
  const hostsPermitidos = deps.config?.hostsPermitidos ?? [];
  const navegador = deps.config?.navegador ?? NAVEGADOR_POR_DEFECTO;
  const vigilanteMs = deps.config?.vigilanteMs ?? VIGILANTE_MS;
  const graciaIntentoMs = deps.config?.graciaIntentoMs ?? GRACIA_INTENTO_MS;
  /** Antes de escribirle PRIMERO a alguien, comprobar que su número tenga WhatsApp (el Worker lo apaga con VERIFICAR_NUMERO_FRIO=off). */
  const verificarFrios = deps.config?.verificarFrios !== false;
  const dormir = deps.dormir ?? ((/** @type {number} */ ms) => new Promise((r) => setTimeout(r, ms)));
  /** Ceder el turno al bucle de eventos entre tandas (deja contestar /estado en medio de una avalancha). */
  const ceder = deps.ceder ?? (() => new Promise((r) => setImmediate(r)));
  const azar = deps.azar ?? Math.random;
  const log = deps.log ?? console;
  const medidor = deps.medidor ?? crearMedidor();
  /** Qué historial de WhatsApp se baja al conectar: solo lo chico y necesario (ver lib/historial.mjs). */
  const historialQueSirve = crearFiltroDeHistorial(baileys.proto);

  const kv = crearClienteKv(puente, baileys.BufferJSON, {
    dormir,
    // 2026-12-10: una escritura de la sesión que no se guardó (ver lib/auth-remoto.mjs).
    alFallarEscritura: (e, { obsoleto, tipo }) => {
      anotarError(obsoleto ? "sesión (otro contenedor es el vigente)" : `sesión (${tipo} sin guardar)`, e);
      // Las credenciales se guardan enteras cada vez (la próxima escritura lo arregla) y borrar la sesión al
      // desvincular descarta lo de memoria igual: solo un lote de LLAVES perdido, o un 409, dejan memoria y guardado
      // distintos para siempre.
      if (obsoleto) pedirSalida(SALIDA_LLAVES, "el Worker dice que este contenedor ya no es el escritor vigente (409)");
      else if (tipo === "llaves") pedirSalida(SALIDA_LLAVES, "un lote de llaves no se pudo guardar tras reintentar");
    },
  });
  /** El logger que ve Baileys: igual al de siempre, pero cuenta los «failed to decrypt message» (lib/ilegibles.mjs). */
  const loggerBaileys = vigilarDescifrado(logger, (llave) => alIlegible(llave));

  // ── Contadores por ventana (últimos 15 min) para /estado ─────────────────
  const series = {
    llaves: crearSerie(),
    preKeysNuevas: crearSerie(),
    preKeysUsadas: crearSerie(),
    trafico: crearSerie(),
    lotesSoloPreKeys: crearSerie(),
    mensajes: crearSerie(),
    ilegibles: crearSerie(),
  };

  /**
   * Cada lote que la sesión guarda: solo se cuentan CLAVES por clase (nunca valores).
   * @param {string[]} escritas @param {string[]} borradas
   */
  function alEscribirLlaves(escritas, borradas) {
    const c = clasificarLlaves(escritas, borradas);
    series.llaves.sumar(escritas.length + borradas.length);
    series.preKeysNuevas.sumar(c.preKeysNuevas);
    series.preKeysUsadas.sumar(c.preKeysUsadas);
    series.trafico.sumar(c.trafico);
    if (c.soloPreKeys) series.lotesSoloPreKeys.sumar(1);
  }

  /**
   * Las reconexiones de la última hora: muchas seguidas es un bucle (lo avisa el Durable Object).
   * @type {number[]}
   */
  const reconexionesRecientes = [];

  // ── Estado observable ────────────────────────────────────────────────────

  const estado = {
    /** arrancando | esperando-qr | conectada | cerrada | desvinculada | bloqueada */
    conexion: "arrancando",
    // Desde cuándo lleva en ese estado. El vigilante lo necesita para no pisarle el
    // trabajo a una reconexión que ya está en marcha.
    conexionDesde: Date.now(),
    arrancadoEn: new Date().toISOString(),
    /** El número vinculado, ENMASCARADO: el estado sale por /api/estado. */
    vinculadoComo: /** @type {string | null} */ (null),
    reconexiones: 0,
    // Lo que el vigilante tuvo que rescatar. Si crece, algo de fondo está mal.
    rescatesDelVigilante: 0,
    ultimaVigilancia: /** @type {string | null} */ (null),
    proximoIntentoEn: /** @type {string | null} */ (null),
    mensajesRecibidos: 0,
    mensajesEnviados: 0,
    /** Mensajes que salieron del número SIN que los mandara el bot: una persona desde el teléfono. */
    respuestasDelTelefono: 0,
    /** Notas de voz, imágenes, documentos y videos descargados y reenviados. */
    archivosRecibidos: 0,
    /** Mensajes que no se entregaron a Juan tras reintentar. */
    entregasFallidas: 0,
    /** Qué se ignoró y por qué (estados, grupos, historial, ecos…). */
    ignorados: /** @type {Record<string, number>} */ ({}),
    ultimoError: /** @type {string | null} */ (null),
    /** El código del último cierre de WhatsApp (401, 408, 515…), o null. */
    ultimoCierre: /** @type {number | null} */ (null),
    /**
     * WhatsApp restringió o cerró la cuenta (cierres 402, 403, 406): el puente NO reintenta hasta que una persona decida
     * («Reiniciar» o «Desvincular»). null = no.
     */
    bloqueo: /** @type {null | { codigo: number, desde: string, explicacion: string }} */ (null),
    /** Primeros contactos que no se enviaron porque el número no tiene WhatsApp. */
    sinWhatsApp: 0,
    credencialesVenianDeAlmacen: false,
    qrGenerados: 0,
    avisoVersion: /** @type {string | null} */ (null),
    /**
     * Conectada, pero WhatsApp todavía está entregando lo que se acumuló mientras estuvo
     * desconectada. Es trabajo, no una falla: nadie debe reiniciar al puente por eso.
     */
    sincronizando: false,
    /** Mensajes de clientas que el Worker recibió (entregados de verdad, no solo llegados). */
    mensajesProcesados: 0,
    /**
     * Mensajes de clientas que LLEGARON pero no se pudieron abrir (descifrar). Pocos y sueltos es normal (alguien que
     * reinstaló WhatsApp); muchos seguidos es un puente sordo: el Worker lo vigila (src/sordera.ts).
     */
    mensajesIlegibles: 0,
    ultimoIlegibleEn: /** @type {string | null} */ (null),
    /** Envíos que fallaron DESPUÉS de salir (al guardar sus llaves): no se reintentan (lib/envio.mjs). */
    enviosDudosos: 0,
    /** Por qué se va a reiniciar solo, si ya lo decidió (lib/salida.mjs); null = no. */
    saliendo: /** @type {string | null} */ (null),
    /** Cuándo llegó el último mensaje de una clienta (ISO). */
    ultimoMensajeEn: /** @type {string | null} */ (null),
    /**
     * Lo atrasado de la ÚLTIMA reconexión: lo reciente se atiende; lo viejo se cuenta para que
     * la dueña lo conteste a mano (el Durable Object le avisa). `id` = cuándo empezó ese intento de conexión.
     */
    ultimaReconexion: /** @type {null | { id: string, terminada: boolean, atendidos: number, sinContestar: number, conversacionesSinContestar: number }} */ (null),
  };

  /** Las conversaciones (jid) con mensajes atrasados viejos en la última reconexión; solo se cuentan. */
  let chatsSinContestar = new Set();

  /** @param {string} valor */
  function ponerConexion(valor) {
    if (estado.conexion === valor) return;
    estado.conexion = valor;
    estado.conexionDesde = Date.now();
  }

  /** @param {string} prefijo @param {unknown} e */
  function anotarError(prefijo, e) {
    const msg = e instanceof Error ? e.message : String(e);
    estado.ultimoError = enmascarar(`${prefijo}: ${msg}`).slice(0, 300);
    log.error(`${prefijo}:`, enmascarar(msg));
  }

  /** @param {string} motivo */
  function ignorar(motivo) {
    estado.ignorados[motivo] = (estado.ignorados[motivo] ?? 0) + 1;
  }

  // ── Mensajes que llegaron y no se pudieron abrir (2026-12-10) ──────────────

  /** Los ids ya contados: el mismo mensaje puede llegar por el logger y por `messages.upsert`. */
  const ilegiblesVistos = new Set();
  /** Cuántos faltan por avisarle al Worker, y si hay un aviso viajando (se juntan: nunca uno por mensaje en una avalancha). */
  let ilegiblesPorAvisar = 0;
  let avisandoIlegibles = false;

  /**
   * Un mensaje de una clienta que no se pudo descifrar. Solo chats de una persona y solo lo que escribe otra persona
   * (un grupo o un estado que no se abre no dice nada de las llaves del negocio).
   * @param {{ id?: string, remoteJid?: string, fromMe?: boolean } | null | undefined} llave
   */
  function alIlegible(llave) {
    const id = llave?.id;
    if (!id || llave?.fromMe || !esChatDeUnaPersona(llave?.remoteJid)) return;
    if (ilegiblesVistos.has(id)) return;
    ilegiblesVistos.add(id);
    if (ilegiblesVistos.size > ILEGIBLES_RECORDADOS) ilegiblesVistos.delete(ilegiblesVistos.values().next().value);
    estado.mensajesIlegibles += 1;
    estado.ultimoIlegibleEn = new Date().toISOString();
    series.ilegibles.sumar(1);
    ilegiblesPorAvisar += 1;
    if (!avisandoIlegibles) avisarIlegibles().catch(() => {});
  }

  /**
   * Le cuenta al Worker cuántos llegaron ilegibles (`POST /puente/ilegibles`). Es el Worker quien guarda la cuenta (la
   * del contenedor muere con él) y decide si reiniciar o avisar. Un aviso que no llega se pierde: es una cuenta.
   */
  async function avisarIlegibles() {
    avisandoIlegibles = true;
    try {
      while (ilegiblesPorAvisar > 0) {
        const n = ilegiblesPorAvisar;
        ilegiblesPorAvisar = 0;
        try {
          await puente("/puente/ilegibles", { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ n }) });
        } catch {
          /* la cuenta del contenedor sigue en /estado */
        }
      }
    } finally {
      avisandoIlegibles = false;
    }
  }

  // ── Salir a propósito (lib/salida.mjs) ───────────────────────────────────

  /** @type {null | { codigo: number, motivo: string, desde: number, esperarTrabajo: boolean }} */
  let salida = null;
  let salidaPedida = false;

  /** Envíos o entregas a Juan en curso (o esperando turno): cortarlos a la mitad es peor que esperar un poco. */
  function hayTrabajoEnCurso() {
    return colaEnvios.pendientes > 0 || colaEntrantes.pendientes > 0;
  }

  /**
   * Decide salir. Por llaves sin guardar se sale ya (cada minuto así es un minuto sordo); por memoria se espera un
   * momento sin envíos ni entregas (`esperarTrabajo`), como mucho `SALIDA_ESPERA_MAX_MS`. Desde ahí no se aceptan
   * envíos nuevos (503: Juan lo reintenta después, cuando ya volvió).
   * @param {number} codigo @param {string} motivo @param {{ esperarTrabajo?: boolean }} [o]
   */
  function pedirSalida(codigo, motivo, { esperarTrabajo = false } = {}) {
    if (salida) return;
    salida = { codigo, motivo, desde: Date.now(), esperarTrabajo };
    estado.saliendo = motivo;
    log.error(`El contenedor se va a reiniciar solo (código ${codigo}): ${motivo}.`);
    intentarSalir();
  }

  function intentarSalir() {
    if (!salida || salidaPedida) return;
    if (salida.esperarTrabajo && hayTrabajoEnCurso() && Date.now() - salida.desde < SALIDA_ESPERA_MAX_MS) return;
    salidaPedida = true;
    try {
      deps.salir?.(salida.codigo, salida.motivo);
    } catch (e) {
      anotarError("salir", e);
    }
  }

  /** Dos muestras seguidas sobre el umbral de memoria (ver `MEMORIA_UMBRAL_FRACCION`). */
  let muestrasDeMemoriaAlta = 0;

  /**
   * El tope de memoria es el del contenedor (cgroup) o, si no se puede leer, la memoria de la máquina: en Cloudflare
   * cada contenedor es su propia máquina. Sin ninguno de los dos no se sabe el tope y no se hace nada.
   */
  function revisarMemoria() {
    const foto = medidor.leer();
    const m = foto?.memoria;
    const tope = m?.limiteMB ?? foto?.sistema?.memoriaTotalMB ?? null;
    if (!m || typeof m.rssMB !== "number" || typeof tope !== "number" || !(tope > 0)) return;
    muestrasDeMemoriaAlta = m.rssMB >= tope * MEMORIA_UMBRAL_FRACCION ? muestrasDeMemoriaAlta + 1 : 0;
    if (muestrasDeMemoriaAlta >= MEMORIA_MUESTRAS_ALTAS) {
      pedirSalida(SALIDA_MEMORIA, `memoria ${m.rssMB} MB de ${tope} MB (umbral ${Math.round(MEMORIA_UMBRAL_FRACCION * 100)} %)`, { esperarTrabajo: true });
    }
  }

  /**
   * Para salir (SIGTERM o salida propia): se deja de vigilar y de reconectar, se cierra el socket y se espera a que se
   * guarde lo que ya iba en camino (antes, SIGTERM cortaba a los 500 ms con escrituras viajando). `true` = todo guardado.
   * @param {number} [maxMs]
   */
  async function cerrarConOrden(maxMs = CIERRE_ESPERA_ESCRITURAS_MS) {
    detener();
    const auth = estadoAuth;
    return auth ? auth.esperarEscrituras(maxMs) : true;
  }

  // ── QR ───────────────────────────────────────────────────────────────────

  /** @type {string | null} */
  let qrActual = null;
  let qrEn = 0;
  /** Hasta cuándo sirve el QR actual (cuando Baileys muestra el siguiente). */
  let qrVence = 0;
  let qrGenerados = 0;
  /** Cuántos QR van en el socket actual (el primero dura 60 s; los demás, 20 s). */
  let qrDelSocket = 0;
  /** El último QR mostrado (de cualquier socket): «vinculando» y la paciencia de la vigilancia salen de aquí. */
  let ultimoQrEn = 0;
  /** La última vez que alguien pidió el QR (el panel, cada 2 s mientras lo muestra). */
  let ultimoPedidoQr = 0;
  /** Se acabó una tanda de códigos y nadie los estaba mirando: quieto, sin socket, hasta que el panel pida uno. */
  let qrEnPausa = false;

  /** El QR solo si todavía sirve, y nunca con la sesión conectada. Uno vencido es peor que ninguno. */
  function qrVigente() {
    if (!qrActual) return null;
    if (estado.conexion === "conectada" || Date.now() >= qrVence) {
      qrActual = null;
      return null;
    }
    return qrActual;
  }

  /** ¿La sesión en memoria ya está vinculada a un teléfono? (`creds.me` lo escribe el emparejamiento.) */
  function registrado() {
    return Boolean(estadoAuth?.state?.creds?.me?.id);
  }

  /** ¿Alguien pidió el QR hace poco? */
  function alguienMiraElQr() {
    return ultimoPedidoQr > 0 && Date.now() - ultimoPedidoQr < PEDIDO_QR_VIGENTE_MS;
  }

  /**
   * Se está vinculando (o esperando a que alguien escanee): sin sesión vinculada, o con un QR mostrado hace poco.
   * Para la vigilancia del Durable Object esto es «esperando a una persona»: ni pedir reconectar ni reiniciar (le
   * tumbaría el QR que se está mirando, o la instalación que sigue a un escaneo).
   */
  function vinculando() {
    if (estado.conexion === "conectada") return false;
    if (ultimoQrEn > 0 && Date.now() - ultimoQrEn < PEDIDO_QR_VIGENTE_MS) return true;
    return estadoAuth !== null && !registrado();
  }

  /**
   * Qué decirle al panel junto al QR: `esperando-qr` (hay código), `vinculando` (ya se escaneó y se está terminando de
   * instalar), `generando` (preparando un código nuevo) o el estado de la conexión tal cual.
   * @param {string | null} vigente
   */
  function estadoDelQr(vigente) {
    if (estado.conexion === "conectada") return "conectada";
    if (vigente) return "esperando-qr";
    if (registrado() && ultimoQrEn > 0 && Date.now() - ultimoQrEn < PEDIDO_QR_VIGENTE_MS) return "vinculando";
    if (estado.conexion === "desvinculada") return "desvinculada";
    if (qrEnPausa || conectando || (estadoAuth !== null && !registrado())) return "generando";
    return estado.conexion;
  }

  // ── El socket ────────────────────────────────────────────────────────────

  /** @type {any} */
  let socket = null;
  let generacion = 0;
  /**
   * La sesión (credenciales y llaves) del socket actual: la siguiente conexión espera sus escrituras y, si hace falta,
   * reusa sus credenciales (la carrera del 515). `null` al desvincular: ahí se empieza de cero.
   * @type {import("./lib/auth-remoto.mjs").EstadoRemoto | null}
   */
  let estadoAuth = null;
  /** Hay un `conectar()` en camino (leyendo la sesión, antes de tener socket): nadie abre otro encima. */
  let conectando = false;
  let reconexionProgramada = false;
  /** @type {ReturnType<typeof setTimeout> | null} */
  let temporizadorReconexion = null;
  /** Fallas seguidas: de aquí sale cuánto espera la siguiente. Solo vuelve a 0 con una conexión que DURÓ (`ESTABLE_MS`). */
  let intentosReconexion = 0;
  /** «Otra sesión tomó el número» seguidos: cada uno duplica la espera (1, 2, 4, 8 min; tope 15). */
  let seguidos440 = 0;
  /** Pedidos de reinicio (515) seguidos sin que la conexión llegue a durar: el primero es rápido, los demás son fallas. */
  let seguidos515 = 0;
  /** Desde cuándo está abierta la conexión actual (0 = no lo está). */
  let abiertaDesde = 0;
  /** Verdadero mientras el arranque inicial siga reintentando por su cuenta. */
  let arrancando = true;
  /** Cuándo se abrió el último socket: cada intento nuevo tiene su margen para conectar antes de que el vigilante lo recicle. */
  let intentoDesde = 0;
  /** El socket vigente ya emitió su `close`: ese intento terminó (aunque el objeto siga ahí). */
  let intentoCerrado = false;
  /** WhatsApp ya avisó que terminó de entregar lo atrasado en ESTE socket (puede llegar antes del `open`). */
  let pendientesEntregados = false;
  /** Desde cuándo está sincronizando (para el tope de `SINCRONIZACION_MAXIMA_MS`). */
  let sincronizandoDesde = 0;

  // Lo que mandó el bot contra lo que mandó una persona.
  const enviadosPorElBot = crearRegistroDeEnvios();
  /** Textos enviados, para `getMessage` (Baileys los pide si el cliente reclama un reenvío). */
  const textosEnviados = new Map();
  /** Último mensaje de cada cliente: para marcarlo leído justo antes de contestar. */
  const ultimosEntrantes = new Map();
  /** Ids de entrantes ya vistos (WhatsApp a veces entrega dos veces tras reconectar). */
  const vistos = new Set();

  /**
   * Cierra el socket anterior ANTES de abrir otro.
   *
   * Sin esto se arma una tormenta que se alimenta sola: WhatsApp admite una sola
   * conexión por dispositivo vinculado, así que el socket nuevo expulsa al viejo,
   * el viejo dispara su `close`, ese `close` programa otra reconexión, y la
   * siguiente expulsa a la nueva. Quitarle los listeners es igual de importante:
   * un socket muerto sigue emitiendo eventos que pisan el estado compartido.
   */
  function cerrarAnterior() {
    abiertaDesde = 0;
    if (!socket) return;
    try {
      socket.ev.removeAllListeners();
    } catch {
      /* ya estaba cerrado */
    }
    try {
      socket.end(undefined);
    } catch {
      /* ya estaba cerrado */
    }
    socket = null;
  }

  /** Los ids que el Worker recuerda haber enviado: sobreviven a un reinicio del contenedor. */
  async function precargarEnviados() {
    try {
      const r = await puente("/puente/enviados");
      if (!r.ok) return;
      const cuerpo = await r.json();
      if (Array.isArray(cuerpo?.ids)) enviadosPorElBot.cargar(cuerpo.ids);
    } catch {
      // Una ayuda, no un requisito: sin esto solo se pierde la memoria de ecos viejos.
    }
  }

  /**
   * La versión de WhatsApp Web, UNA vez por proceso y con tope (`VERSION_TOPE_MS`). Consultarla es una comodidad, NO
   * un requisito: si no contesta, `undefined` = la que trae Baileys. Sin el `try` sería un punto único de fallo.
   * @type {Promise<any> | null}
   */
  let versionCacheada = null;
  function versionDeWhatsapp() {
    if (!versionCacheada) {
      versionCacheada = (async () => {
        /** @type {ReturnType<typeof setTimeout> | undefined} */
        let reloj;
        try {
          const consulta = Promise.resolve().then(() => baileys.fetchLatestBaileysVersion());
          consulta.catch(() => {}); // si gana el tope, que su fallo tardío no quede «sin capturar»
          const tope = new Promise((_, rechazar) => {
            reloj = setTimeout(() => rechazar(new Error(`sin respuesta en ${VERSION_TOPE_MS / 1000} s`)), VERSION_TOPE_MS);
          });
          const { version } = /** @type {any} */ (await Promise.race([consulta, tope]));
          estado.avisoVersion = null;
          return version;
        } catch (e) {
          estado.avisoVersion = `sin consultar (${e instanceof Error ? e.message : String(e)}): se usa la que trae Baileys`;
          return undefined;
        } finally {
          clearTimeout(reloj);
        }
      })();
    }
    return versionCacheada;
  }

  async function conectar() {
    cerrarAnterior();
    const mia = ++generacion;
    conectando = true;
    qrActual = null;
    qrDelSocket = 0;
    try {
      await abrirSocket(mia);
    } finally {
      if (mia === generacion) conectando = false;
    }
  }

  /** @param {number} mia */
  async function abrirSocket(mia) {
    // La carrera del 515: antes de releer la sesión, que termine de guardarse lo que el socket anterior escribió.
    const anterior = estadoAuth;
    if (anterior && !(await anterior.esperarEscrituras(ESPERA_ESCRITURAS_MS))) {
      log.error("Se reconecta con escrituras de la sesión todavía en camino (se usan las credenciales de memoria si hace falta).");
    }
    if (mia !== generacion) return;
    const auth = await crearEstadoRemoto(kv, baileys, { alEscribir: alEscribirLlaves, credsEnMemoria: anterior?.state?.creds });
    if (mia !== generacion) return;
    estadoAuth = auth;
    const { state, saveCreds, veniaGuardada } = auth;
    estado.credencialesVenianDeAlmacen = veniaGuardada;
    if (auth.deMemoria) log.log("Las credenciales guardadas no estaban al día: se usan las de memoria y se vuelven a guardar.");
    await precargarEnviados();

    const version = await versionDeWhatsapp();

    // Otro conectar() más nuevo nos adelantó mientras esperábamos: gana el último.
    if (mia !== generacion) return;
    cerrarAnterior();

    const s = baileys.makeWASocket({
      version,
      // Las llaves de Signal pasan por una caché en memoria (5 min, la de Baileys) cuando la
      // librería la trae: cada mensaje lee varias veces la misma sesión, y sin caché cada lectura
      // es un viaje HTTPS al Worker. Al volver con cientos de mensajes atrasados, eso es la
      // diferencia entre minutos y horas. Las escrituras siguen yendo TODAS al Worker.
      auth: baileys.makeCacheableSignalKeyStore
        ? { creds: state.creds, keys: baileys.makeCacheableSignalKeyStore(state.keys, loggerBaileys) }
        : state,
      // El de siempre, pero cuenta los mensajes que no se pudieron descifrar (lib/ilegibles.mjs).
      logger: loggerBaileys,
      browser: navegador,
      // Reconexión LIVIANA: nada de historial viejo (ver lib/historial.mjs).
      syncFullHistory: false,
      shouldSyncHistoryMessage: historialQueSirve,
      // No marcarse «en línea» al conectar: si el puente se anuncia en línea, el
      // teléfono de la dueña deja de sonar con los mensajes nuevos.
      markOnlineOnConnect: false,
      getMessage: async (/** @type {any} */ key) => textosEnviados.get(key?.id),
    });
    socket = s;
    intentoDesde = Date.now();
    intentoCerrado = false;
    pendientesEntregados = false;
    // Lo atrasado se cuenta por socket: lo que WhatsApp guardó llega después de iniciar sesión
    // en ESTE socket (a veces incluso antes del `open`).
    chatsSinContestar = new Set();
    estado.ultimaReconexion = { id: new Date(intentoDesde).toISOString(), terminada: false, atendidos: 0, sinContestar: 0, conversacionesSinContestar: 0 };

    /** Un socket viejo que todavía emite eventos no tiene voz. */
    const vigente = () => mia === generacion;

    s.ev.on("creds.update", (/** @type {any} */ cambio) => {
      if (!vigente()) return;
      // Baileys ya las mezcló en `state.creds` (su oyente va primero); repetirlo no cambia nada y deja al doble de
      // pruebas comportarse igual.
      if (cambio && typeof cambio === "object") Object.assign(state.creds, cambio);
      saveCreds().catch((/** @type {unknown} */ e) => anotarError("saveCreds", e));
    });

    s.ev.on("connection.update", async (/** @type {any} */ u) => {
      if (!vigente()) return;
      const { connection, lastDisconnect, qr } = u;

      // WhatsApp terminó de entregar lo atrasado. Puede llegar ANTES del `open` (Baileys termina
      // de iniciar sesión mientras ya entran los mensajes guardados): por eso se anota aparte.
      if (u.receivedPendingNotifications === true) {
        pendientesEntregados = true;
        if (estado.sincronizando) log.log("Terminó de recibir lo atrasado.");
        estado.sincronizando = false;
        if (estado.ultimaReconexion) estado.ultimaReconexion.terminada = true;
      }

      if (qr) {
        // Baileys arranca el reloj de este código al emitirlo: el primero vive 60 s, los demás 20 s.
        qrDelSocket += 1;
        const vence = Date.now() + (qrDelSocket === 1 ? QR_PRIMERO_MS : QR_SIGUIENTE_MS);
        qrEnPausa = false;
        ponerConexion("esperando-qr");
        try {
          const imagen = await generadorQr.toDataURL(qr, { width: 512, margin: 2 });
          if (!vigente()) return; // el socket se cerró mientras se dibujaba: ese código ya no sirve
          qrActual = imagen;
          qrEn = Date.now();
          qrVence = vence;
          ultimoQrEn = qrEn;
          qrGenerados += 1;
          estado.qrGenerados = qrGenerados;
          // Solo el número de orden: el contenido del QR NUNCA va a los logs.
          log.log(`QR nuevo disponible (#${qrGenerados}).`);
        } catch (e) {
          anotarError("qr", e);
        }
      }

      if (connection === "open") {
        ponerConexion("conectada");
        abiertaDesde = Date.now();
        estado.vinculadoComo = enmascarar(s.user?.id ?? "") || null;
        estado.ultimoError = null;
        estado.bloqueo = null;
        // OJO: `intentosReconexion` NO vuelve a 0 aquí. Una conexión que abre y se cae a los segundos, en ciclo,
        // reconectaría cada 3 s para siempre: justo el patrón por el que WhatsApp bloquea un número. Vuelve a 0 al
        // cerrarse, y solo si duró abierta (`ESTABLE_MS`).
        qrActual = null; // ya no sirve, y servirlo sería un riesgo
        // Desde aquí y hasta que WhatsApp diga «eso es todo», entra lo que se acumuló.
        estado.sincronizando = !pendientesEntregados;
        sincronizandoDesde = Date.now();
        log.log("Conectada.");
      }

      if (connection === "close") {
        // Sin `instanceof Boom`: Baileys y esta app pueden traer versiones distintas
        // de la librería y el instanceof fallaría en silencio. Se lee el código a pelo.
        const causa = Number(lastDisconnect?.error?.output?.statusCode ?? 0);
        const llegoAAbrir = abiertaDesde > 0;
        const duroAbierta = llegoAAbrir ? Date.now() - abiertaDesde : 0;
        const duroElIntento = Date.now() - intentoDesde;
        abiertaDesde = 0;
        intentoCerrado = true;
        estado.sincronizando = false;
        // Un QR de un socket cerrado ya no sirve: el teléfono diría «revisa tu conexión».
        qrActual = null;
        const eraTandaDeQr = qrDelSocket > 0 && !registrado();
        // Solo una conexión que DURÓ borra la cuenta de fallas (ver el comentario en «open»).
        if (duroAbierta >= ESTABLE_MS) {
          intentosReconexion = 0;
          seguidos515 = 0;
        }
        if (duroAbierta >= MUY_ESTABLE_MS) seguidos440 = 0;
        ponerConexion("cerrada");
        estado.ultimoCierre = causa;
        estado.ultimoError = `cierre ${causa}${EXPLICACION_DEL_CIERRE[causa] ? ` (${EXPLICACION_DEL_CIERRE[causa]})` : ""}`;

        if (causa === CIERRE.loggedOut) {
          // El teléfono desvinculó el dispositivo. Las credenciales ya no valen, y NO
          // se reconecta: sin sesión, insistir solo genera un QR tras otro.
          log.log("Sesión cerrada desde el teléfono. Se borra la sesión guardada (queda una copia).");
          // Un intento de emparejar que WhatsApp rechazó enseguida cuenta como falla: el próximo código espera más
          // (si no, la pantalla que pide el QR cada 2 s armaría un bucle de intentos rechazados).
          if (!llegoAAbrir && duroElIntento < TANDA_QR_MINIMA_MS) intentosReconexion += 1;
          estadoAuth = null; // lo de memoria es justo lo que hay que olvidar
          await borrarSesionGuardada();
          estado.vinculadoComo = null;
          ponerConexion("desvinculada");
          return;
        }
        if (CIERRES_DE_BLOQUEO.has(causa)) {
          // WhatsApp restringió o cerró la cuenta. Insistir es lo peor que se puede hacer: ni un intento más hasta que
          // una persona lo decida («Reiniciar» o «Desvincular»). La sesión NO se borra.
          log.error(`WhatsApp no deja entrar (cierre ${causa}). El puente se queda quieto hasta que una persona lo decida.`);
          cancelarReconexion();
          cerrarAnterior();
          estado.bloqueo = { codigo: causa, desde: new Date().toISOString(), explicacion: EXPLICACION_DEL_CIERRE[causa] ?? "" };
          ponerConexion("bloqueada");
          return;
        }
        if (causa === CIERRE.clienteViejo) versionCacheada = null; // que la próxima conexión la consulte otra vez
        if (eraTandaDeQr && causa !== CIERRE.restartRequired) {
          // Una tanda normal (los ~160 s de códigos) no es una falla; una que muere enseguida, sí.
          if (duroElIntento >= TANDA_QR_MINIMA_MS) intentosReconexion = 0;
          finDeTandaDeQr(causa);
          return;
        }
        if (causa === CIERRE.restartRequired) {
          // El reinicio que WhatsApp pide tras vincular: es esperado y se atiende enseguida… la primera vez. Si se
          // repite sin que la conexión llegue a durar, es una falla como cualquier otra (antes: un 515 en bucle cada 1 s).
          seguidos515 += 1;
          if (seguidos515 === 1) {
            intentosReconexion = 0;
            programarReconexion(causa, { rapida: true });
            return;
          }
        }
        if (causa === CIERRE.connectionReplaced) seguidos440 += 1;
        programarReconexion(causa);
      }
    });

    // Los mensajes entrantes se reenvían al Worker, que los pasa a Juan. El
    // contenedor no conoce a Juan: así el token de Juan no viaja hasta aquí.
    s.ev.on("messages.upsert", (/** @type {any} */ u) => {
      if (!vigente()) return;
      alLlegarMensajes(s, u.messages ?? [], u.type, vigente);
    });
  }

  /**
   * Programa UNA reconexión, y garantiza que la cadena NO se corte.
   *
   * El 16-sep-2026 el canal del CRM de origen se quedó mudo una noche entera porque
   * si `conectar()` rechazaba —y puede: lo primero que hace es leer las credenciales
   * por HTTPS— el error se anotaba y nadie volvía a intentarlo. El `catch` que
   * vuelve a llamar a `programarReconexion` es lo que cierra ese agujero.
   *
   * `otraTanda`: se acabaron los códigos de una tanda de QR y alguien los está mirando. Se abre otra sin sumar al
   * retroceso ni contarla como reconexión (no es una caída: la alarma «bucle» no debe sonar mientras alguien vincula).
   * `rapida`: no es una falla (el primer 515 tras vincular, un código pedido tras desvincular): no suma a la cuenta.
   * En los dos casos, si la cuenta está en cero espera solo un segundo; si no, lo que diga la cuenta.
   *
   * @param {number} causa
   * @param {{ otraTanda?: boolean, rapida?: boolean }} [opciones]
   */
  function programarReconexion(causa, { otraTanda = false, rapida = false } = {}) {
    if (reconexionProgramada) return;
    // Estos dos estados necesitan a una persona: ningún reintento automático los toca.
    if (estado.conexion === "desvinculada" || estado.conexion === "bloqueada") return;
    reconexionProgramada = true;
    if (!otraTanda) {
      estado.reconexiones += 1;
      const ahora = Date.now();
      reconexionesRecientes.push(ahora);
      while (reconexionesRecientes.length && ahora - reconexionesRecientes[0] > HORA_MS) reconexionesRecientes.shift();
      if (!rapida) intentosReconexion += 1;
    }
    let espera = RECONEXION_RAPIDA_MS;
    if (intentosReconexion > 0) {
      espera = esperaCreciente(intentosReconexion);
      // 440: OTRA sesión tomó el número (otro contenedor, o la dueña vinculó en otro sitio). Reconectar enseguida arma
      // el pleito de «dos escritores»; cada vez que se repite se espera el doble (1, 2, 4, 8 min; tope 15): dos puentes
      // peleando no pueden turnarse el número cada minuto para siempre.
      if (causa === CIERRE.connectionReplaced) {
        espera = Math.max(espera, Math.min(60_000 * 2 ** Math.max(0, seguidos440 - 1), 15 * 60_000));
      }
      if (causa === CIERRE.clienteViejo) espera = Math.max(espera, 60_000);
      // Con azar: una espera exacta y repetida es una firma de máquina.
      espera = Math.round(espera * (1 + (azar() * 2 - 1) * AZAR_DE_ESPERA));
    }
    estado.proximoIntentoEn = new Date(Date.now() + espera).toISOString();
    log.log(`Reconectando en ${espera} ms (cierre ${causa}).`);

    temporizadorReconexion = setTimeout(() => {
      temporizadorReconexion = null;
      reconexionProgramada = false;
      if (estado.conexion === "desvinculada" || estado.conexion === "bloqueada") return;
      // Si mientras esperaba el socket ya se conectó (un intento lento que por fin abrió),
      // reconectar ahora tumbaría una conexión sana.
      if (estado.conexion === "conectada" && socketAbierto()) return;
      conectar().catch((e) => {
        anotarError("reconectar", e);
        // LA línea del arreglo. Sin ella la cadena termina aquí y el canal se queda
        // mudo para siempre sin que nada lo note.
        programarReconexion(causa);
      });
    }, espera);
  }

  /** Cancela una reconexión que estaba esperando su turno (al desvincular: se empieza de cero). */
  function cancelarReconexion() {
    if (temporizadorReconexion) clearTimeout(temporizadorReconexion);
    temporizadorReconexion = null;
    reconexionProgramada = false;
    estado.proximoIntentoEn = null;
  }

  /**
   * Se acabaron los códigos de una tanda de QR sin que nadie escaneara (WhatsApp cierra con 408 «QR refs attempts
   * ended», ~160 s después de abrir). Si alguien está mirando el QR, otra tanda enseguida; si no, quieto en
   * «esperando-qr» hasta que el panel lo pida. Una tanda que duró demasiado poco es una falla: espera creciente.
   * @param {number} causa
   */
  function finDeTandaDeQr(causa) {
    if (!alguienMiraElQr()) {
      qrEnPausa = true;
      ponerConexion("esperando-qr");
      estado.proximoIntentoEn = null;
      log.log("Se acabaron los códigos QR y nadie los estaba mirando: se espera a que el panel pida uno.");
      return;
    }
    if (Date.now() - intentoDesde < TANDA_QR_MINIMA_MS) {
      programarReconexion(causa);
      return;
    }
    programarReconexion(causa, { otraTanda: true });
  }

  /**
   * Borra la sesión guardada entera (con copia, del lado del Worker). Si esa ruta falla, al menos las credenciales:
   * sin ellas no se reconecta con la identidad vieja. Devuelve si quedó borrada.
   */
  async function borrarSesionGuardada() {
    try {
      await kv.sesionNueva();
      return true;
    } catch (e) {
      anotarError("borrar la sesión", e);
      try {
        await kv.del("creds");
        return true;
      } catch {
        return false;
      }
    }
  }

  /**
   * El panel pidió el QR y el puente estaba quieto (tanda terminada sin nadie mirando, o desvinculado desde el
   * teléfono): se abre una conexión nueva y en segundos sale un código. Desvinculado, primero se asegura de que la
   * sesión vieja no siga guardada (si no, se reconectaría con ella y WhatsApp volvería a cerrarla).
   */
  function despertarQr() {
    const desvinculada = estado.conexion === "desvinculada";
    qrEnPausa = false;
    ponerConexion("arrancando");
    conectando = true; // nadie abre otro mientras tanto (el próximo /qr llega en 2 s)
    (async () => {
      if (desvinculada && !(await borrarSesionGuardada())) {
        conectando = false;
        ponerConexion("desvinculada");
        return;
      }
      if (intentosReconexion > 0) {
        // Los últimos intentos murieron enseguida (WhatsApp rechazó el emparejamiento, o la tanda no dio códigos): el
        // siguiente espera lo que diga la cuenta. Sin esto, la pantalla que pide el QR cada 2 s armaba un bucle.
        conectando = false;
        programarReconexion(0, { rapida: true });
        return;
      }
      await conectar();
    })().catch((e) => {
      conectando = false;
      anotarError("qr", e);
      programarReconexion(0);
    });
  }

  /**
   * ¿El WebSocket sigue de verdad abierto?
   *
   * Conservador a propósito: si no se puede medir, se devuelve `true`. Declarar
   * muerto un socket sano cuesta una reconexión innecesaria; equivocarse al revés
   * solo retrasa el rescate hasta que el latido del Worker lo note.
   */
  function socketAbierto() {
    try {
      const ws = socket?.ws;
      if (!ws) return false;
      if (typeof ws.isOpen === "boolean") return ws.isOpen;
      const cual = ws.readyState ?? ws.socket?.readyState;
      if (typeof cual === "number") return cual === 1; // 1 = OPEN
      return true;
    } catch {
      return true;
    }
  }

  /**
   * ¿La conexión del intento vigente sigue VIVA (abriendo o abierta)? Una que ya se cerró
   * (o que nunca existió) no tiene nada que esperar.
   */
  function intentoVivo() {
    if (!socket || intentoCerrado) return false;
    try {
      const ws = socket.ws;
      if (!ws) return false;
      if (ws.isConnecting === true || ws.isOpen === true) return true;
      if (typeof ws.isOpen === "boolean") return false;
      const cual = ws.readyState ?? ws.socket?.readyState;
      if (typeof cual === "number") return cual === 0 || cual === 1; // 0 = CONNECTING, 1 = OPEN
      return true;
    } catch {
      return true;
    }
  }

  /**
   * ¿Hay un intento de conexión en curso que todavía merece paciencia? Mientras lo haya, ni el
   * vigilante ni un `/reconectar` lo interrumpen: cortarlo a la mitad es empezar de cero.
   */
  function intentoEnCurso() {
    if (estado.conexion === "conectada") return false;
    // Un conectar() todavía leyendo la sesión (antes de tener socket) también está en curso: si /reconectar abriera
    // otro encima, el segundo cerraría el socket del primero… con el QR que alguien está escaneando.
    if (conectando) return true;
    return intentoVivo() && Date.now() - intentoDesde < graciaIntentoMs;
  }

  /**
   * El vigilante: la red de seguridad de última instancia. Cubre los casos en los
   * que el camino normal (`connection.update`) no llega a ejecutarse: una promesa
   * que rechazó, un socket que murió sin emitir `close`, un `setTimeout` perdido.
   *
   * `esperando-qr`, `desvinculada` y `bloqueada` se dejan en paz a propósito: no son fallos, son
   * estados que esperan a una persona. Reconectar ahí solo genera un código nuevo y
   * le tumba al dueño el que está mirando en la pantalla.
   *
   * Paciente: un intento cuya conexión sigue viva tiene `graciaIntentoMs` (2 min); solo uno
   * cuya conexión ya murió se recicla a los `vigilanteMs` (30 s).
   */
  function vigilar() {
    estado.ultimaVigilancia = new Date().toISOString();
    medidor.muestrear();
    revisarMemoria();
    intentarSalir();
    if (estado.sincronizando && Date.now() - sincronizandoDesde > SINCRONIZACION_MAXIMA_MS) {
      estado.sincronizando = false;
      log.log("Lleva demasiado «sincronizando»: se deja de informar así (no se toca la conexión).");
    }

    if (estado.conexion === "desvinculada" || estado.conexion === "esperando-qr" || estado.conexion === "bloqueada") return;

    if (estado.conexion === "conectada") {
      if (socketAbierto()) return;
      // Dice estar conectada y el socket no está abierto: es un zombi.
      log.error("El socket dice conectada pero no está abierto. Rescatando.");
      estado.ultimoError = "socket zombi: conectada sin socket abierto";
      estado.rescatesDelVigilante += 1;
      abiertaDesde = 0;
      ponerConexion("cerrada");
      programarReconexion(0);
      return;
    }

    // `cerrada` o `arrancando`. Si ya hay algo en camino, no se pisa.
    if (reconexionProgramada || arrancando || conectando) return;
    // Y se le da al camino normal el tiempo de hacer su trabajo antes de meterse: desde que se
    // cayó, y desde que se abrió el último intento de conexión. Si ese intento sigue vivo, el
    // margen es el largo (ver GRACIA_INTENTO_MS).
    const margen = intentoVivo() ? graciaIntentoMs : vigilanteMs;
    if (Date.now() - Math.max(estado.conexionDesde, intentoDesde) < margen) return;

    // Sin sesión vinculada y sin nadie pidiendo el código no hay nada que rescatar: queda quieto (QR a pedido).
    // Reciclar aquí sería abrir conexiones contra WhatsApp para generar códigos que nadie va a escanear.
    if (estadoAuth !== null && !registrado() && !alguienMiraElQr()) {
      cerrarAnterior();
      qrEnPausa = true;
      estado.proximoIntentoEn = null;
      ponerConexion("esperando-qr");
      log.log("Sin vincular y nadie pide el código: el puente queda quieto hasta que el panel lo pida.");
      return;
    }
    log.error(`Nadie está reconectando y lleva caída. Rescatando (${estado.conexion}).`);
    estado.rescatesDelVigilante += 1;
    programarReconexion(0);
  }

  // ── Lo que llega ─────────────────────────────────────────────────────────

  /** Una a la vez: el contenedor `lite` tiene 256 MiB y un archivo de 12 MB pasa varias veces por memoria. */
  const colaEntrantes = crearCola({ maxPendientes: 500, esperaMaxMs: 10 * 60_000 });

  /**
   * Los nombres del chat que conocemos. WhatsApp está pasando a identificadores LID,
   * y el mismo chat puede venir como `507…@s.whatsapp.net` o como `…@lid`.
   * @param {any} s @param {any} msg
   */
  async function nombresDelChat(s, msg) {
    /** @type {string[]} */
    const nombres = [msg.key?.remoteJid, msg.key?.remoteJidAlt].filter(Boolean);
    const mapa = s.signalRepository?.lidMapping;
    for (const jid of [...nombres]) {
      try {
        if (jid.endsWith("@lid") && mapa?.getPNForLID) nombres.push(await mapa.getPNForLID(jid));
        else if (jid.endsWith("@s.whatsapp.net") && mapa?.getLIDForPN) nombres.push(await mapa.getLIDForPN(jid));
      } catch {
        // El mapa es una ayuda, no un requisito: con el jid original alcanza casi siempre.
      }
    }
    return [...new Set(nombres.filter(Boolean).map((j) => /** @type {string} */ (sinDispositivo(j))))];
  }

  /**
   * Un paquete de mensajes de Baileys. Los paquetes chicos (lo normal: uno o dos mensajes) se
   * atienden enseguida; uno grande —lo que se acumuló mientras el puente estaba desconectado—
   * se atiende de a `LOTE_ENTRANTES`, cediendo el turno entre tandas para que el proceso siga
   * contestando su /estado y nadie lo crea muerto.
   *
   * @param {any} s
   * @param {any[]} mensajes
   * @param {string} type
   * @param {() => boolean} [vigente]  Si el socket dejó de ser el vigente, las tandas que faltan se descartan.
   */
  function alLlegarMensajes(s, mensajes, type, vigente = () => true) {
    atenderTanda(s, mensajes.slice(0, LOTE_ENTRANTES), type);
    if (mensajes.length <= LOTE_ENTRANTES) return;
    (async () => {
      for (let i = LOTE_ENTRANTES; i < mensajes.length; i += LOTE_ENTRANTES) {
        await ceder();
        if (!vigente()) return;
        atenderTanda(s, mensajes.slice(i, i + LOTE_ENTRANTES), type);
      }
    })().catch((e) => anotarError("entrantes en tandas", e));
  }

  /**
   * @param {any} s
   * @param {any[]} mensajes
   * @param {string} type
   */
  function atenderTanda(s, mensajes, type) {
    for (const msg of mensajes) {
      const decision = decidirUpsert(msg, type, {
        enviados: enviadosPorElBot,
        yo: [s.user?.id, s.user?.lid],
      });
      if (decision.accion === "ignorar") {
        ignorar(decision.motivo);
        // «Conectado pero sordo»: el mensaje llegó y no se pudo abrir (lib/ilegibles.mjs).
        if (decision.motivo === "ilegible") alIlegible(msg.key);
        // Lo que una clienta escribió mientras el puente estaba caído y ya es viejo para contestarlo
        // solo: se cuenta, para que la dueña sepa cuántas conversaciones revisar a mano.
        if (decision.motivo === "historial" && type !== "notify" && !msg.key?.fromMe && estado.ultimaReconexion) {
          estado.ultimaReconexion.sinContestar += 1;
          chatsSinContestar.add(sinDispositivo(msg.key?.remoteJid ?? ""));
          estado.ultimaReconexion.conversacionesSinContestar = chatsSinContestar.size;
        }
        continue;
      }
      if (decision.accion === "entrante" && decision.atrasado && estado.ultimaReconexion) estado.ultimaReconexion.atendidos += 1;
      const id = msg.key.id;
      if (vistos.has(id)) {
        ignorar("duplicado");
        continue;
      }
      vistos.add(id);
      if (vistos.size > VISTOS_MAX) vistos.delete(vistos.values().next().value);

      const propio = decision.accion === "propio";
      if (propio) estado.respuestasDelTelefono += 1;
      else {
        estado.mensajesRecibidos += 1;
        estado.ultimoMensajeEn = new Date().toISOString();
        series.mensajes.sumar(1);
        ultimosEntrantes.set(sinDispositivo(msg.key.remoteJid), { key: msg.key, ts: Date.now() });
        if (ultimosEntrantes.size > 200) ultimosEntrantes.delete(ultimosEntrantes.keys().next().value);
      }

      colaEntrantes
        .ejecutar(() => entregar(s, msg, propio))
        .catch((e) => {
          // Si no llegó a Juan, que una re-entrega de WhatsApp pueda volver a intentarlo.
          vistos.delete(id);
          anotarError("entregar", e);
        })
        // Una salida por memoria espera a que terminen las entregas en curso.
        .finally(intentarSalir);
    }
  }

  /**
   * Arma el JSON del contrato y lo entrega al Worker, con reintentos. Juan es
   * idempotente por `id_mensaje`, así que repetir es seguro.
   * @param {any} s @param {any} msg @param {boolean} propio
   */
  async function entregar(s, msg, propio) {
    const armado = await armarEntrante(msg, {
      propio,
      candidatos: await nombresDelChat(s, msg),
      // En tramos y con tope (lib/entrante.mjs): un video de 200 MB ya no se baja entero antes de descartarlo.
      descargarMedio: (m, { maxBytes }) =>
        descargarConTope(
          () => baileys.downloadMediaMessage(m, "stream", {}, { logger: loggerBaileys, reuploadRequest: s.updateMediaMessage }),
          { maxBytes },
        ),
    });
    if (!armado) {
      ignorar("sin_contenido");
      return;
    }
    // Para marcar como leído al contestar: también bajo el número real si el chat llegó como @lid.
    if (!propio && typeof armado.payload.jid === "string") {
      ultimosEntrantes.set(armado.payload.jid, { key: msg.key, ts: Date.now() });
    }
    if (armado.payload.medio) estado.archivosRecibidos += 1;
    else if (armado.sinMedio) estado.ultimoError = `archivo no adjuntado (${JSON.stringify(armado.payload.medio_omitido)})`;

    const cuerpo = JSON.stringify(armado.payload);
    const esperas = [0, 2000, 6000];
    /** @type {unknown} */
    let ultimo = null;
    for (const espera of esperas) {
      if (espera) await dormir(espera);
      try {
        const r = await puente("/puente/entrante", {
          method: "POST",
          headers: { "content-type": "application/json" },
          body: cuerpo,
        });
        if (r.ok) {
          if (!propio) estado.mensajesProcesados += 1;
          return;
        }
        const detalle = (await r.text().catch(() => "")).replace(/\s+/g, " ").slice(0, 200);
        ultimo = new Error(`entrante → ${r.status} · ${detalle}`);
        // Un 4xx es definitivo (cuerpo mal formado, token): repetir no lo arregla.
        if (r.status >= 400 && r.status < 500) break;
      } catch (e) {
        ultimo = e;
      }
    }
    estado.entregasFallidas += 1;
    throw ultimo instanceof Error ? ultimo : new Error("no se pudo entregar el mensaje");
  }

  // ── Lo que sale ──────────────────────────────────────────────────────────

  const colaEnvios = crearCola({ maxPendientes: ritmo.colaMax, esperaMaxMs: ritmo.colaEsperaMaxMs });

  /** Lo que WhatsApp contestó sobre cada número (¿existe?), para no preguntarlo dos veces. @type {Map<string, { existe: boolean, hasta: number }>} */
  const verificados = new Map();

  /**
   * ¿Ese número tiene WhatsApp? `null` = no se pudo saber. Solo se pregunta antes de escribirle PRIMERO a alguien:
   * mandar mensajes a números que no existen es de lo que más delata a un número que escribe en frío, y además el
   * mensaje quedaba como «enviado» sin que nadie lo recibiera (traído de D'CASA, auditoría del 2026-12-03).
   * @param {string} e164
   * @returns {Promise<boolean | null>}
   */
  async function tieneWhatsApp(e164) {
    const ahora = Date.now();
    const visto = verificados.get(e164);
    if (visto && visto.hasta > ahora) return visto.existe;
    /** @type {unknown} */
    let lista;
    try {
      lista = await conPlazo(socket.onWhatsApp(e164), VERIFICAR_PLAZO_MS, "comprobar el número");
    } catch (e) {
      anotarError("comprobar el número", e);
      return null;
    }
    if (!Array.isArray(lista)) return null;
    const existe = lista.some((x) => x && x.exists === true);
    verificados.delete(e164);
    verificados.set(e164, { existe, hasta: ahora + VERIFICADO_VALE_MS });
    if (verificados.size > 500) verificados.delete(/** @type {string} */ (verificados.keys().next().value));
    return existe;
  }

  /**
   * Un envío que no termina es un socket enfermo: se suelta YA (lo que quedó a medias muere con él, no sale después
   * por sorpresa) y se reconecta por el camino de siempre.
   * @param {string} motivo
   */
  function reciclarSocket(motivo) {
    if (estado.conexion !== "conectada") return;
    log.error(`${motivo}. Se recicla la conexión.`);
    estado.rescatesDelVigilante += 1;
    detenerTodasLasPresencias();
    cerrarAnterior();
    ponerConexion("cerrada");
    estado.ultimoError = motivo;
    programarReconexion(0);
  }

  /**
   * `POST /enviar`: { para, chunks, medios? } → texto, imágenes con pie y documentos.
   * `frio`: lo dice el Worker (cabecera `x-wa-frio`) cuando esa persona no nos ha escrito: antes de mandar se comprueba
   * que el número tenga WhatsApp.
   * @param {string} cuerpoTexto
   * @param {{ frio?: boolean }} [opciones]
   * @returns {Promise<{ status: number, cuerpo: any }>}
   */
  async function enviar(cuerpoTexto, { frio = false } = {}) {
    /** @type {unknown} */
    let crudo;
    try {
      crudo = JSON.parse(cuerpoTexto);
    } catch {
      return { status: 400, cuerpo: { error: "El cuerpo no es JSON." } };
    }
    const v = validarEnviar(crudo, { hostsPermitidos });
    if (!v.ok) return { status: v.status, cuerpo: { error: v.error } };
    const plan = v.plan;

    if (estado.conexion !== "conectada" || !socket) {
      return { status: 409, cuerpo: { error: "No hay conexión con WhatsApp.", estado: estado.conexion } };
    }
    // El contenedor se va a reiniciar: lo que entre ahora quedaría cortado a la mitad. Juan reintenta después.
    if (salida) {
      return { status: 503, cuerpo: { error: "El puente se está reiniciando; reintentar en un momento.", reintentar_en_s: 30 } };
    }

    try {
      const res = await colaEnvios.ejecutar(async () => {
        if (estado.conexion !== "conectada" || !socket) {
          return { fallo: { status: 409, cuerpo: { error: "No hay conexión con WhatsApp.", estado: estado.conexion } } };
        }
        if (frio && verificarFrios && plan.para.e164 && typeof socket.onWhatsApp === "function") {
          const existe = await tieneWhatsApp(plan.para.e164);
          if (existe === false) {
            estado.sinWhatsApp += 1;
            // 422 y con estas palabras: quien llama no debe reintentarlo (el número no va a aparecer).
            return { fallo: { status: 422, cuerpo: { ok: false, error: "Ese número no tiene WhatsApp: no se le escribió.", motivo: "sin_whatsapp" } } };
          }
          if (existe === null) {
            // No se pudo saber: mejor no escribirle a ciegas a alguien que nunca nos escribió. Seguro no salió: se reintenta.
            return {
              fallo: {
                status: 503,
                cuerpo: { ok: false, error: "No se pudo comprobar si ese número tiene WhatsApp; se reintenta en un momento.", motivo: "sin_comprobar", reintentar_en_s: 60 },
              },
            };
          }
        }
        // Los archivos se bajan DENTRO del turno (uno a la vez, la memoria es poca) y
        // ANTES del primer mensaje: si uno no sirve, no sale una respuesta a medias.
        /** @type {import("./lib/envio.mjs").MedioListo[]} */
        const medios = [];
        for (const [i, m] of plan.medios.entries()) {
          const r = await descargar(m.url, {
            tipo: m.tipo,
            mimesPermitidos: MIMES_SALIENTES[m.tipo],
            maxBytes: LIMITE_SALIENTE[m.tipo],
            hostsPermitidos,
            mimeDeclarado: m.mime,
            // Un video de hasta 16 MB necesita más que los 20 s de una foto o un PDF.
            ...(m.tipo === "video" ? { timeoutMs: TIMEOUT_DESCARGA_VIDEO_MS } : {}),
          });
          if (!r.ok) {
            return { fallo: { status: r.estado === 422 ? 422 : 502, cuerpo: { error: `medios[${i}]: ${r.motivo}.` } } };
          }
          medios.push({
            tipo: m.tipo,
            bytes: r.bytes,
            mime: r.mime,
            nombre: nombreSeguro(m.nombre, r.mime, m.tipo === "documento" ? "documento" : m.tipo),
            pie: m.pie,
            restoPie: m.restoPie,
          });
        }
        // Desde aquí el «escribiendo…» lo pone el envío mismo (antes de cada burbuja): se apaga el de Juan.
        detenerPresencia(plan.para.jid, false);
        enviandoA.add(plan.para.jid);
        const envio = await enviarSecuencia({
          sock: socket,
          jid: plan.para.jid,
          burbujas: plan.burbujas,
          medios,
          generarId: baileys.generateMessageIDV2,
          registro: enviadosPorElBot,
          ritmo,
          dormir,
          azar,
          ultimoEntrante: ultimosEntrantes.get(plan.para.jid) ?? null,
          plazos: PLAZOS_DE_ENVIO,
          fallosDeLlaves: () => kv.fallosDeLlaves,
          alEnviar: (id, contenido) => {
            if (contenido?.text) {
              textosEnviados.set(id, { conversation: contenido.text });
              if (textosEnviados.size > 300) textosEnviados.delete(textosEnviados.keys().next().value);
            }
          },
        });
        estado.mensajesEnviados += envio.ids.length;
        return { envio };
      }).finally(() => {
        enviandoA.delete(plan.para.jid);
        ultimoEnvioA.set(plan.para.jid, Date.now());
        const masViejo = ultimoEnvioA.keys().next().value;
        if (ultimoEnvioA.size > 200 && masViejo !== undefined) ultimoEnvioA.delete(masViejo);
        // Una salida por memoria espera a que termine el envío en curso.
        queueMicrotask(intentarSalir);
      });

      if ("fallo" in res && res.fallo) return res.fallo;
      const envio = /** @type {NonNullable<typeof res.envio>} */ (res.envio);
      if (envio.ok) {
        return {
          status: 200,
          cuerpo: { ok: true, id_mensaje: envio.ids[envio.ids.length - 1], ids: envio.ids, enviados: envio.enviados },
        };
      }
      anotarError("enviar", envio.error);
      if (envio.colgado) reciclarSocket("un envío no terminó a tiempo");
      if (envio.dudoso) {
        // El mensaje salió y lo que falló fue guardar sus llaves (lib/envio.mjs), o se colgó a medio salir: reintentarlo
        // podría duplicarlo en el teléfono de la clienta. `dudoso` le dice a Juan que NO repita (EnvioDudosoError).
        estado.enviosDudosos += 1;
        return {
          status: 502,
          cuerpo: {
            ok: false,
            dudoso: true,
            id_dudoso: envio.dudoso,
            error: envio.error,
            ids: envio.ids,
            enviados: envio.enviados,
            parcial: envio.ids.length > 0,
          },
        };
      }
      return {
        status: 502,
        cuerpo: { ok: false, error: envio.error, ids: envio.ids, enviados: envio.enviados, parcial: envio.ids.length > 0 },
      };
    } catch (e) {
      if (e instanceof ColaLlena || e instanceof EsperaAgotada) {
        return { status: 503, cuerpo: { error: e.message, reintentar_en_s: 30 } };
      }
      anotarError("enviar", e);
      return { status: 500, cuerpo: { error: e instanceof Error ? e.message : String(e) } };
    }
  }

  // ── «Escribiendo…» mientras Juan piensa ───────────────────────────────────

  /** jid → el «escribiendo» que se repite mientras Juan trabaja. */
  const presencias = new Map();
  /** A quién se le está enviando ahora, y cuándo terminó el último envío a cada uno. */
  const enviandoA = new Set();
  /** @type {Map<string, number>} */
  const ultimoEnvioA = new Map();

  /** @param {string} jid @param {"composing" | "paused"} tipo */
  async function mandarPresencia(jid, tipo) {
    try {
      await socket?.sendPresenceUpdate(tipo, jid);
    } catch {
      /* la presencia es un adorno: nunca rompe nada */
    }
  }

  /** @param {string} jid @param {boolean} conPausa */
  function detenerPresencia(jid, conPausa) {
    const p = presencias.get(jid);
    if (!p) return;
    clearInterval(p.reloj);
    presencias.delete(jid);
    if (conPausa) void mandarPresencia(jid, "paused");
  }

  function detenerTodasLasPresencias() {
    for (const jid of [...presencias.keys()]) detenerPresencia(jid, false);
  }

  /** @param {string} jid */
  function refrescarPresencia(jid) {
    const p = presencias.get(jid);
    if (!p) return;
    if (Date.now() >= p.hasta || estado.conexion !== "conectada" || !socket) {
      detenerPresencia(jid, estado.conexion === "conectada");
      return;
    }
    p.ultimoEn = Date.now();
    void mandarPresencia(jid, "composing");
  }

  /**
   * `POST /presencia`: { para, estado: "composing" | "paused" }. Juan lo pide al empezar a pensar (y en cada
   * herramienta); el puente lo repite cada `PRESENCIA_REFRESCO_MS` hasta que empiece el envío, llegue «paused» o pasen
   * `PRESENCIA_MAX_MS` sin otro pedido. Nunca escribe un mensaje ni cuenta para los topes de mensajes.
   * @param {string} cuerpoTexto
   * @returns {Promise<{ status: number, cuerpo: any }>}
   */
  async function presencia(cuerpoTexto) {
    /** @type {any} */
    let crudo;
    try {
      crudo = JSON.parse(cuerpoTexto);
    } catch {
      return { status: 400, cuerpo: { error: "El cuerpo no es JSON." } };
    }
    const destino = resolverDestino(crudo?.para);
    if (!destino.ok) return { status: 400, cuerpo: { error: destino.motivo } };
    const tipo = crudo?.estado;
    if (tipo !== "composing" && tipo !== "paused") return { status: 400, cuerpo: { error: "estado: composing o paused." } };
    if (estado.conexion !== "conectada" || !socket) {
      return { status: 409, cuerpo: { error: "No hay conexión con WhatsApp.", estado: estado.conexion } };
    }
    const jid = /** @type {string} */ (destino.jid);
    if (tipo === "paused") {
      detenerPresencia(jid, true);
      return { status: 200, cuerpo: { ok: true } };
    }
    // Llegó tarde: ya se está enviando (o se acaba de enviar) la respuesta. Ponerlo ahora sería «escribiendo»
    // DESPUÉS de contestar.
    if (enviandoA.has(jid) || Date.now() - (ultimoEnvioA.get(jid) ?? 0) < PRESENCIA_TRAS_ENVIO_MS) {
      return { status: 200, cuerpo: { ok: true, ignorada: "se está enviando la respuesta" } };
    }
    let p = presencias.get(jid);
    if (!p) {
      if (presencias.size >= PRESENCIAS_MAX) return { status: 429, cuerpo: { error: "Demasiadas conversaciones con «escribiendo» a la vez." } };
      p = { reloj: setInterval(() => refrescarPresencia(jid), PRESENCIA_REFRESCO_MS), hasta: 0, ultimoEn: 0 };
      presencias.set(jid, p);
    }
    p.hasta = Date.now() + PRESENCIA_MAX_MS;
    // Pedidos seguidos (Juan avisa en cada herramienta) no se convierten en una ráfaga hacia WhatsApp.
    if (Date.now() - p.ultimoEn >= PRESENCIA_REFRESCO_MS / 2) {
      p.ultimoEn = Date.now();
      await mandarPresencia(jid, "composing");
    }
    return { status: 200, cuerpo: { ok: true } };
  }

  // ── Foto de perfil ───────────────────────────────────────────────────────

  /** De dónde sirve WhatsApp las fotos de perfil: solo ahí se baja (la descarga segura rechaza cualquier otro nombre). */
  const HOSTS_FOTO_DE_PERFIL = ["pps.whatsapp.net", "mmg.whatsapp.net"];
  const MAX_FOTO_DE_PERFIL = 300 * 1024;

  /**
   * `POST /foto-perfil`: { para } → { ok, mime, base64 } con la foto pequeña de quien escribe.
   * 404 si no tiene foto o no deja verla (es lo normal, no un error). No pasa por la cola de envíos: no escribe nada.
   * @param {string} cuerpoTexto
   * @returns {Promise<{ status: number, cuerpo: any }>}
   */
  async function fotoDePerfil(cuerpoTexto) {
    /** @type {any} */
    let crudo;
    try {
      crudo = JSON.parse(cuerpoTexto);
    } catch {
      return { status: 400, cuerpo: { error: "El cuerpo no es JSON." } };
    }
    const destino = resolverDestino(crudo?.para);
    if (!destino.ok) return { status: 400, cuerpo: { error: destino.motivo } };
    if (estado.conexion !== "conectada" || !socket) {
      return { status: 409, cuerpo: { error: "No hay conexión con WhatsApp.", estado: estado.conexion } };
    }
    /** @type {unknown} */
    let url;
    try {
      url = await conPlazo(socket.profilePictureUrl(destino.jid, "preview"), FOTO_PLAZO_MS, "la foto de perfil");
    } catch {
      return { status: 404, cuerpo: { ok: false, error: "sin foto de perfil" } };
    }
    if (typeof url !== "string" || !url) return { status: 404, cuerpo: { ok: false, error: "sin foto de perfil" } };
    const r = await descargar(url, {
      tipo: "imagen",
      mimesPermitidos: ["image/jpeg", "image/png", "image/webp"],
      maxBytes: MAX_FOTO_DE_PERFIL,
      hostsPermitidos: HOSTS_FOTO_DE_PERFIL,
      mimeDeclarado: "image/jpeg",
    });
    if (!r.ok) return { status: 502, cuerpo: { ok: false, error: `no se pudo bajar la foto: ${r.motivo}` } };
    return { status: 200, cuerpo: { ok: true, mime: r.mime, base64: Buffer.from(r.bytes).toString("base64") } };
  }

  // ── Métricas para /estado ────────────────────────────────────────────────

  /**
   * Lo que se necesitó y no se tuvo el 24-nov: memoria y procesador por dentro, cuántas llaves
   * escribe y de qué clase, cuántos mensajes procesa, qué hay en cola y desde cuándo no entra nada.
   * Solo números: nunca un texto, un número de teléfono ni una llave.
   */
  function metricas() {
    const ahora = Date.now();
    while (reconexionesRecientes.length && ahora - reconexionesRecientes[0] > HORA_MS) reconexionesRecientes.shift();
    const ultimo = estado.ultimoMensajeEn ? Date.parse(estado.ultimoMensajeEn) : null;
    return {
      ...medidor.leer(),
      ventanaMin: Math.round(VENTANA_MS / 60_000),
      llaves: {
        escritas: series.llaves.total(),
        preKeysNuevas: series.preKeysNuevas.total(),
        preKeysUsadas: series.preKeysUsadas.total(),
        trafico: series.trafico.total(),
        lotesSoloPreKeys: series.lotesSoloPreKeys.total(),
      },
      mensajes: {
        recibidos: estado.mensajesRecibidos,
        procesados: estado.mensajesProcesados,
        enLaVentana: series.mensajes.total(),
        // Los que llegaron y no se pudieron abrir (lib/ilegibles.mjs): si suben y los de arriba no, está sordo.
        ilegibles: estado.mensajesIlegibles,
        ilegiblesEnLaVentana: series.ilegibles.total(),
        ultimoIlegibleEn: estado.ultimoIlegibleEn,
        minutosDesdeElUltimo: ultimo === null ? null : Math.floor((ahora - ultimo) / 60_000),
      },
      colas: { entrantes: colaEntrantes.pendientes, envios: colaEnvios.pendientes },
      reconexionesUltimaHora: reconexionesRecientes.length,
      atrasadoVigenteMin: Math.round(ATRASADO_VIGENTE_MS / 60_000),
    };
  }

  // ── HTTP interno: lo que el Worker consulta ──────────────────────────────

  /**
   * @param {{ metodo: string, ruta: string, cuerpo?: string, frio?: boolean }} peticion
   * @returns {Promise<{ status: number, cuerpo: any }>}
   */
  async function manejar({ metodo, ruta, cuerpo = "", frio = false }) {
    if (ruta === "/estado") {
      const vigente = qrVigente();
      return {
        status: 200,
        cuerpo: {
          ...estado,
          enviosEnCola: colaEnvios.pendientes,
          // Un intento de conexión en curso que todavía merece paciencia (el Durable Object no le
          // pide reconectar ni lo reinicia por eso).
          intentoEnCurso: intentoEnCurso(),
          // Sin vincular, o con un QR mostrado hace poco: el Durable Object lo trata como «esperando a una persona».
          vinculando: vinculando(),
          // Solo números: el QR mismo nunca sale por aquí.
          qr: {
            generados: qrGenerados,
            edadS: qrEn ? Math.round((Date.now() - qrEn) / 1000) : null,
            venceEnS: vigente ? Math.max(0, Math.ceil((qrVence - Date.now()) / 1000)) : null,
            enPausa: qrEnPausa,
          },
          metricas: metricas(),
        },
      };
    }

    // El error va incluido a propósito: cuando no hay QR ni conexión, el error ES la
    // información, y obligar a abrir otra ruta para verlo es esconderlo justo cuando importa.
    if (ruta === "/qr") {
      // Alguien está mirando el QR: mientras pida, al acabarse una tanda se abre otra; si estaba quieto, se despierta.
      ultimoPedidoQr = Date.now();
      if ((qrEnPausa || estado.conexion === "desvinculada") && !conectando && !reconexionProgramada) despertarQr();
      const vigente = qrVigente();
      return {
        status: 200,
        cuerpo: {
          qr: vigente,
          // La edad es el diagnóstico: un QR viejo explica por qué el teléfono dice
          // «Revisa tu conexión» sin que nada más falle.
          edadMs: vigente ? Date.now() - qrEn : null,
          // Cuánto le queda a este código (el panel lo muestra como cuenta atrás).
          venceEnMs: vigente ? Math.max(0, qrVence - Date.now()) : null,
          generados: qrGenerados,
          estado: estadoDelQr(vigente),
          ultimoError: estado.ultimoError,
        },
      };
    }

    if (ruta === "/enviar" && metodo === "POST") return enviar(cuerpo, { frio });
    if (ruta === "/presencia" && metodo === "POST") return presencia(cuerpo);
    if (ruta === "/foto-perfil" && metodo === "POST") return fotoDePerfil(cuerpo);

    // La empuja el latido del Durable Object cuando ve el contenedor prendido pero
    // WhatsApp desconectado. Es idempotente: si ya hay una reconexión en camino, no
    // hace nada. Lo barato antes que el martillo de destruir el contenedor entero.
    // Y es PACIENTE: si ya está conectada, o hay un intento de conexión vivo y reciente, no
    // se toca (cortar un intento a la mitad para abrir otro fue parte del bucle del 24-nov).
    if (ruta === "/reconectar" && metodo === "POST") {
      if (estado.conexion === "desvinculada") {
        return {
          status: 409,
          cuerpo: { error: "El número está desvinculado. Hay que escanear un código nuevo.", estado: estado.conexion },
        };
      }
      if (estado.conexion === "bloqueada") {
        return {
          status: 409,
          cuerpo: { error: "WhatsApp restringió o cerró la cuenta. No se reconecta solo: lo decide una persona.", estado: estado.conexion },
        };
      }
      if (estado.conexion === "conectada" && socketAbierto()) {
        return { status: 200, cuerpo: { ok: true, estado: estado.conexion, ignorada: "ya está conectada" } };
      }
      if (!reconexionProgramada && intentoEnCurso()) {
        return {
          status: 200,
          cuerpo: { ok: true, estado: estado.conexion, ignorada: "hay un intento de conexión en curso; se le da tiempo", programada: false },
        };
      }
      programarReconexion(0);
      return {
        status: 200,
        cuerpo: {
          ok: true,
          estado: estado.conexion,
          programada: reconexionProgramada,
          proximoIntentoEn: estado.proximoIntentoEn,
        },
      };
    }

    if (ruta === "/logout" && metodo === "POST") return desvincular();

    return { status: 404, cuerpo: { error: "no existe" } };
  }

  /**
   * `POST /logout` («Desvincular» del panel): cierra la sesión en WhatsApp, borra la sesión guardada ENTERA (con copia:
   * credenciales, llaves y pre-keys de la identidad vieja) y abre enseguida una sesión nueva, así el QR aparece sin
   * tener que «Reiniciar» (2026-12-02: antes quedaba «desvinculada» y el QR solo salía tras reiniciar).
   */
  async function desvincular() {
    const viejo = socket;
    generacion += 1; // los eventos del socket viejo (su cierre 401 incluido) ya no cuentan
    socket = null;
    cancelarReconexion();
    detenerTodasLasPresencias();
    conectando = true; // un /qr que llegue mientras tanto no abre otra conexión encima
    let borrada = false;
    try {
      try {
        if (viejo) await conPlazo(viejo.logout(), LOGOUT_PLAZO_MS, "cerrar la sesión en WhatsApp");
      } catch {
        /* ya estaba cerrado, o WhatsApp no contestó: la sesión se borra igual */
      }
      try {
        viejo?.ev.removeAllListeners();
        viejo?.end(undefined);
      } catch {
        /* ya estaba cerrado */
      }
      const anterior = estadoAuth;
      estadoAuth = null; // al volver se empieza de cero: nada de lo de memoria se reusa
      if (anterior) await anterior.esperarEscrituras(ESPERA_ESCRITURAS_MS);
      borrada = await borrarSesionGuardada();
    } finally {
      conectando = false;
    }
    qrActual = null;
    estado.vinculadoComo = null;
    estado.bloqueo = null; // lo decidió una persona: se empieza de cero
    if (!borrada) {
      ponerConexion("desvinculada");
      return { status: 502, cuerpo: { ok: false, error: "No se pudo borrar la sesión guardada; se reintenta al pedir el QR.", estado: estado.conexion } };
    }
    ultimoPedidoQr = Date.now(); // quien desvinculó va a pedir el QR enseguida
    qrEnPausa = false;
    intentosReconexion = 0;
    ponerConexion("arrancando");
    conectar().catch((e) => {
      anotarError("conectar tras desvincular", e);
      programarReconexion(0);
    });
    return {
      status: 200,
      cuerpo: { ok: true, estado: "generando", mensaje: "Número desvinculado. En unos segundos aparece un código QR nuevo para vincular otra vez." },
    };
  }

  // ── Arranque ─────────────────────────────────────────────────────────────

  /** @type {ReturnType<typeof setInterval> | null} */
  let reloj = null;

  /**
   * Arranque con reintentos y espera creciente. Si el Worker está caído no sirve
   * reintentar cada segundo: se castiga al Worker y no se arregla nada. El proceso
   * SIGUE EN PIE, que es lo que permite leer el error desde fuera.
   */
  async function arrancar() {
    if (!reloj) {
      reloj = setInterval(() => {
        // Dentro de un try: una excepción aquí mataría el intervalo, y un vigilante
        // que se muere en silencio es peor que no tener vigilante.
        try {
          vigilar();
        } catch (e) {
          anotarError("vigilante", e);
        }
      }, vigilanteMs);
    }
    let intentos = 0;
    for (;;) {
      try {
        await conectar();
        // A partir de aquí el vigilante manda: el bucle de arranque ya no reintenta.
        arrancando = false;
        return;
      } catch (e) {
        intentos += 1;
        anotarError(`arranque (intento ${intentos})`, e);
        await dormir(Math.min(2000 * 2 ** (intentos - 1), 60_000));
      }
    }
  }

  function detener() {
    if (reloj) clearInterval(reloj);
    reloj = null;
    cancelarReconexion();
    detenerTodasLasPresencias();
    cerrarAnterior();
  }

  return {
    estado,
    manejar,
    arrancar,
    detener,
    cerrarConOrden,
    vigilar,
    anotarError,
    /** Solo para pruebas. */
    _interno: { programarReconexion, conectar, get socket() { return socket; }, enviadosPorElBot, colaEnvios, colaEntrantes, intentoEnCurso, presencias },
  };
}
