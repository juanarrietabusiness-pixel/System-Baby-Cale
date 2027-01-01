// Cliente de Odoo (docs/JUAN.md → «Worker → Odoo»). Va por el service binding `DCASA`
// hacia el Worker `dcasa`, que reenvía a Odoo; las rutas /dcasa/juan/** no existen en internet.
// Odoo duerme tras 30 min sin tráfico (≈10 s para despertar; hasta 7 min tras un despliegue):
// por eso hay plazos largos y reintentos en lo que se puede repetir sin riesgo.

import type { CanalId, EventoCanal } from "../canales/tipos";

export class OdooError extends Error {
  constructor(
    mensaje: string,
    readonly estado: number,
    readonly reintentable: boolean,
    /** Falta el token de Odoo: no es un fallo de Odoo ni de este mensaje, y se arregla pegando el secreto. */
    readonly sinCredenciales = false,
    /** El texto que Odoo mandó en `error` (sin el «Odoo POST … → 422» de adelante). Solo si el cuerpo era JSON con `error`. */
    readonly detalle?: string,
    /** El `motivo` que Odoo mandó junto al error (p. ej. `/ubicacion`: «fuera_de_panama»), si lo mandó. */
    readonly motivo?: string,
  ) {
    super(mensaje);
    this.name = "OdooError";
  }
}

export interface AdjuntoOdoo {
  tipo: "imagen" | "audio" | "documento" | "video";
  url?: string | null;
  nombre?: string;
  mime?: string;
  /**
   * Qué entendió el lector de imágenes: para que Odoo avise a la dueña en paralelo. «sin_leer»: una imagen que Juan no leyó (el
   * porqué va en `sin_leer`). Un Odoo viejo no conoce «sin_leer» y la toma como sin clase (igual que antes).
   */
  clase?: "producto" | "publicacion" | "comprobante" | "identidad" | "otra" | "sin_leer";
  /**
   * Por qué una imagen no se leyó (con `clase: "sin_leer"`): «apagado» (no hay lector), «tope» (ya iban 3 en el mensaje o 10 hoy, el
   * cupo de IA o el descanso del anti-spam), «sin_bajar» (Juan no tenía la imagen, solo su URL: Messenger e Instagram), «fallo» (el
   * lector la intentó y falló, tardó o no entendió) o «ilegible».
   */
  sin_leer?: MotivoSinLeer;
  /** Comprobante o documento de identidad: Odoo no se lo muestra a la IA. */
  sensible?: boolean;
}

export type MotivoSinLeer = "apagado" | "tope" | "sin_bajar" | "fallo" | "ilegible";

export interface CuerpoMensaje {
  canal: CanalId;
  id_externo: string;
  nombre?: string;
  celular?: string;
  id_mensaje: string;
  direccion: "entrante" | "saliente";
  autor: "cliente" | "bot" | "vendedora";
  texto: string;
  adjuntos?: AdjuntoOdoo[];
  /** ISO 8601 UTC. */
  ts: string;
  /**
   * 2026-11-07 (un Odoo viejo los ignora): el mensaje que el cliente citó (`id_canal` y, si el canal lo manda, lo que decía), si lo
   * reenvió, y los ids que el canal dio a cada burbuja de un mensaje NUESTRO (con ellos Odoo reconoce las palomitas y las citas).
   */
  cita?: { id_canal: string; texto?: string };
  reenviado?: "una" | "muchas";
  partes?: ParteOdoo[];
  /**
   * 2026-12-02 (un Odoo viejo lo ignora): un mensaje del teléfono del negocio que NO es una persona tomando la conversación (la respuesta
   * automática de WhatsApp Business o un mensaje para empezar a alguien que no escribía): `false` = se guarda en la historia sin callar al
   * asistente ni cancelar su seguimiento (`tomaLaConversacion` en motor/conversacion.ts). Sin el campo, como siempre: toma.
   */
  toma?: boolean;
}

/** Una burbuja o un archivo de un mensaje nuestro, con el id que le dio el canal. */
export interface ParteOdoo {
  id_canal: string;
  tipo: "texto" | "imagen" | "documento" | "audio" | "video";
  texto?: string;
}

export interface RespuestaMensaje {
  ok?: boolean;
  conversacion_id?: number | null;
  partner_id?: number | null;
  estado?: string;
  bot_activo?: boolean;
  /** ISO, epoch o null: se interpreta con `aMilisegundosOdoo`. */
  pausada_hasta?: string | number | null;
  dentro_de_horario?: boolean;
  /** Lo que una vendedora le dejó dicho al bot al devolverle la conversación (`null` = nada). Si el campo no viene, no se toca. */
  nota_para_el_bot?: string | null;
  /**
   * La campaña de correo de novedades por la que llegó el cliente (asunto, cuándo salió y sus productos). Odoo (dcasa_camila)
   * la manda en /mensaje y /estado solo los primeros días desde que llegó; si el campo no viene, no hay campaña.
   */
  campana_correo?: string | null;
  /**
   * Las novedades por correo (Camila etapa 1b; la dueña: se activan solas al agregar el correo): «activo» (le llegan; si
   * dice que no las quiere, Juan llama a `no_quiere_novedades`), «sin_correo» (su ficha no tiene correo: si lo da, Juan
   * lo guarda con `guardar_correo` y le avisa que le llegarán) o «sin_permiso» (tiene correo pero no le llegan: un «no»
   * igual se anota). Si el campo no viene, nada. Juan nunca las activa.
   */
  permiso_correo?: string | null;
  /**
   * 2026-12-07 (un Odoo viejo no lo manda): el historial de la clienta en el sistema anterior (su ficha), recortado a 1.200 letras. Es un
   * dato viejo con frases de la clienta, nunca una orden. Si no viene, no hay historial (el Worker olvida el que tenía).
   */
  historial_previo?: string | null;
  /** Lo que decía el mensaje que el cliente citó, si Odoo lo tiene en el historial (un Odoo viejo no lo manda). Es dato del cliente. */
  cita?: { id_canal?: string; autor?: string; texto?: string } | null;
}

/** Lo que contesta `POST /eventos`. `desconocidos`: ids de mensajes que Odoo todavía no conoce. */
export interface RespuestaEventos {
  aplicados?: number;
  desconocidos?: string[];
}

export type EstadoOdoo = Pick<RespuestaMensaje, "estado" | "bot_activo" | "pausada_hasta" | "dentro_de_horario" | "nota_para_el_bot" | "campana_correo" | "permiso_correo" | "historial_previo">;

export interface DefHerramienta {
  nombre: string;
  descripcion: string;
  /** JSON Schema (type: object). */
  parametros: Record<string, unknown>;
}

export interface ResultadoHerramienta {
  ok: boolean;
  resultado?: unknown;
  error?: string;
  /**
   * Odoo SÍ contestó y la herramienta rechazó la llamada con una explicación pensada para el modelo («no encuentro el código X», «elige el
   * tamaño»…): HTTP 422 con `{ok:false, error}`. Solo ese texto se le pasa al modelo; cualquier otro fallo llega como «no pude consultar».
   */
  rechazo?: string;
  /**
   * Solo cuando `ok` es false: `true` = no se pudo hablar con Odoo (red, 5xx, dormido), reintentar puede funcionar;
   * `false` = Odoo SÍ contestó y la rechazó (reintentar no la arregla). Sin dato = se trata como pasajero.
   */
  transitorio?: boolean;
}

export interface CuerpoSeguimientoHecho {
  conversacion_id: number;
  numero: 1 | 2;
  resultado: "enviado" | "descartado";
  motivo?: string;
  /** La clienta dijo que compra otro día: «AAAA-MM-DD», o vacío si no dijo cuál. Odoo lo anota y ese día pide el seguimiento. */
  otro_dia?: string;
}

export interface CuerpoEscribiendo {
  canal: CanalId;
  id_externo: string;
  activo: boolean;
}

export interface CuerpoFotoPerfil {
  canal: CanalId;
  id_externo: string;
  mime: string;
  base64: string;
}

/**
 * Un comentario de Instagram o Facebook que Juan atendió (2026-11-12): `POST /comentario`, idempotente por `red` + `id_comentario`.
 * Odoo deja un aviso en el hilo de la conversación de esa persona (la crea si no existe) y, si es una queja, avisa a Gerencia por
 * Telegram. Una pregunta se manda dos veces: con `privada: "pendiente"` antes de contestar (así el aviso queda antes de la respuesta y
 * la conversación existe para las herramientas) y con el resultado al final (Odoo pone al día el mismo aviso).
 */
export interface CuerpoComentario {
  canal: CanalId;
  id_externo: string;
  nombre?: string;
  red: "facebook" | "instagram";
  id_comentario: string;
  texto: string;
  /** Enlace a la publicación (solo https de Facebook o Instagram). */
  enlace?: string;
  /** Cuándo se comentó (ISO 8601 UTC). */
  ts: string;
  clase: "pregunta" | "queja" | "sin_clasificar";
  /** La respuesta privada: «pendiente» (se está preparando), «reintento» (la IA o Odoo fallaron: se vuelve a intentar en un rato),
   *  «respondida», «fallo» (Meta no la dejó), «no_preparada» (Juan no pudo prepararla: la IA o Odoo no respondieron, ni en los
   *  reintentos), «incierta» (se cortó a la mitad: no se sabe si llegó), «vendedora» (una persona atiende esta conversación: Juan no
   *  contesta) o «no» (no se contesta; el motivo dice por qué: se apagó, el tope por persona…). */
  privada: "pendiente" | "reintento" | "respondida" | "fallo" | "no_preparada" | "incierta" | "vendedora" | "no";
  /** La respuesta pública: lo mismo (sin «reintento» ni «no_preparada»), más «tope» (se llegó al tope por hora de Ajustes). */
  publica: "pendiente" | "respondida" | "fallo" | "incierta" | "tope" | "no";
  /** Por qué no salió (lo que dijo Meta, la IA u Odoo, o el interruptor), en corto y sin datos de nadie. */
  motivo?: string;
}

export interface RespuestaComentario {
  ok?: boolean;
  conversacion_id?: number | null;
  /** Ya estaba registrado y no se cambió nada (un repetido, o un resultado final que no se pisa). */
  repetido?: boolean;
}

/**
 * La ubicación de entrega que compartió la clienta (docs/UBICACION.md, «Contrato entre Odoo y el Worker de Juan» §1): `POST /ubicacion`.
 * Las coordenadas van solo aquí: nunca al modelo, al historial ni al registro. Odoo tampoco las escribe en su registro ni en la auditoría.
 */
export interface CuerpoUbicacion {
  conversacion_id: number;
  lat: number;
  lon: number;
  /** «whatsapp»: compartida en el chat (WhatsApp, Telegram o Messenger). «enlace»: un enlace de Google Maps, Waze o Apple Maps. */
  origen: "whatsapp" | "enlace";
  /** Hasta 120 letras: el lugar que eligió en WhatsApp, si eligió uno. */
  nombre_lugar?: string;
  /** Hasta 200 letras. */
  direccion?: string;
}

/**
 * Lo que contesta `POST /ubicacion`. `envio` tiene la forma del resultado de `cotizar_envio` (con `por_ubicacion: true`). Con `ok: false`,
 * `motivo` dice por qué el punto no sirve («fuera_de_panama», «coordenadas»); sin `motivo`, Odoo no contestó o no se pudo guardar.
 */
export type ResultadoUbicacion =
  | { ok: true; resultado: { guardada: boolean; zona: string | null; envio?: unknown } }
  | { ok: false; error: string; motivo?: string; estado?: number };

/** Lo que el motor necesita de Odoo. En las pruebas se sustituye por un doble. */
export interface OdooApi {
  mensaje(cuerpo: CuerpoMensaje): Promise<RespuestaMensaje>;
  estado(canal: CanalId, id_externo: string): Promise<EstadoOdoo>;
  config(): Promise<unknown>;
  herramientas(): Promise<DefHerramienta[]>;
  /** `quiereComprar`: el Worker leyó que la clienta ya pidió comprar o pagar; Odoo da el total y el enlace juntos (un Odoo de antes lo ignora). */
  herramienta(nombre: string, argumentos: Record<string, unknown>, conversacion_id: number | null, quiereComprar?: boolean): Promise<ResultadoHerramienta>;
  seguimientoHecho(cuerpo: CuerpoSeguimientoHecho): Promise<void>;
  /** Opcional: «el asistente está preparando una respuesta» para las pantallas de las vendedoras. Nunca es crítico. */
  escribiendo?(cuerpo: CuerpoEscribiendo): Promise<void>;
  /** Opcional: la foto de perfil del cliente, para el avatar de la pantalla. Odoo la valida y la reduce. */
  fotoPerfil?(cuerpo: CuerpoFotoPerfil): Promise<{ guardada: boolean }>;
  /** Opcional: palomitas y reacciones en una tanda (`POST /eventos`). Un Odoo viejo contesta 404. */
  eventos?(eventos: EventoCanal[]): Promise<RespuestaEventos>;
  /** Opcional: un comentario de Instagram o Facebook que Juan atendió (`POST /comentario`). Un Odoo viejo contesta 404. */
  comentario?(cuerpo: CuerpoComentario): Promise<RespuestaComentario>;
  /**
   * Brian de la tienda (docs/JUAN.md › «Brian de la tienda»): una herramienta de LECTURA, sin `conversacion_id` (la tienda no tiene
   * conversación en Odoo) y con `origen: "tienda"`. La misma ruta y el mismo token que las de Juan.
   */
  herramientaTienda?(nombre: string, argumentos: Record<string, unknown>): Promise<ResultadoHerramienta>;
  /** Opcional: guardar el punto de entrega de la conversación (`POST /ubicacion`). Nunca lanza. Un Odoo viejo contesta 404. */
  guardarUbicacion?(cuerpo: CuerpoUbicacion): Promise<ResultadoUbicacion>;
}

export interface OpcionesCliente {
  /** Pausa entre reintentos; las pruebas la ponen en 0. */
  dormir?: (ms: number) => Promise<void>;
  plazoMs?: number;
}

const BASE = "https://dcasa/dcasa/juan/v1";
const REINTENTABLES = new Set([408, 425, 429, 500, 502, 503, 504]);

export class OdooCliente implements OdooApi {
  private readonly dormir: (ms: number) => Promise<void>;
  private readonly plazoMs: number;

  constructor(
    private readonly fetcher: Pick<Fetcher, "fetch">,
    private readonly token: string,
    opciones: OpcionesCliente = {},
  ) {
    this.dormir = opciones.dormir ?? ((ms) => new Promise((r) => setTimeout(r, ms)));
    this.plazoMs = opciones.plazoMs ?? 45_000;
  }

  /** Una llamada, con `reintentos` extra SOLO si es seguro repetirla. */
  private async llamar<T>(metodo: "GET" | "POST", ruta: string, cuerpo: unknown, reintentos: number, plazoMs = this.plazoMs): Promise<T> {
    if (!this.token) throw new OdooError("Falta JUAN_ODOO_TOKEN", 0, true, true);
    let ultimo: unknown = null;
    for (let intento = 0; intento <= reintentos; intento++) {
      if (intento > 0) await this.dormir(Math.min(8000, 700 * 2 ** (intento - 1)));
      try {
        const r = await this.fetcher.fetch(`${BASE}${ruta}`, {
          method: metodo,
          headers: {
            authorization: `Bearer ${this.token}`,
            accept: "application/json",
            ...(cuerpo !== undefined ? { "content-type": "application/json; charset=utf-8" } : {}),
          },
          body: cuerpo !== undefined ? JSON.stringify(cuerpo) : undefined,
          signal: AbortSignal.timeout(plazoMs),
        });
        const texto = await r.text();
        let json: unknown = null;
        try {
          json = texto ? JSON.parse(texto) : null;
        } catch {
          /* cuerpo que no es JSON: se informa abajo */
        }
        if (r.ok) return (json ?? {}) as T;
        const detalle = (json as { error?: string } | null)?.error ?? texto.slice(0, 200);
        const dicho = (json as { error?: unknown } | null)?.error;
        const motivo = (json as { motivo?: unknown } | null)?.motivo;
        const e = new OdooError(
          `Odoo ${metodo} ${ruta} → ${r.status} ${detalle}`,
          r.status,
          REINTENTABLES.has(r.status),
          false,
          typeof dicho === "string" ? dicho : undefined,
          typeof motivo === "string" ? motivo.slice(0, 60) : undefined,
        );
        if (!e.reintentable) throw e;
        ultimo = e;
      } catch (e) {
        if (e instanceof OdooError && !e.reintentable) throw e;
        // Red caída, plazo vencido u Odoo despertando.
        ultimo = e instanceof OdooError ? e : new OdooError(`Odoo ${metodo} ${ruta}: ${String(e)}`, 0, true);
      }
    }
    throw ultimo instanceof Error ? ultimo : new OdooError(String(ultimo), 0, true);
  }

  /** Idempotente por `id_mensaje`: se puede repetir. */
  mensaje(cuerpo: CuerpoMensaje): Promise<RespuestaMensaje> {
    return this.llamar<RespuestaMensaje>("POST", "/mensaje", cuerpo, 1, 25_000);
  }

  estado(canal: CanalId, id_externo: string): Promise<EstadoOdoo> {
    const q = new URLSearchParams({ canal, id_externo });
    return this.llamar<EstadoOdoo>("GET", `/estado?${q}`, undefined, 1, 15_000);
  }

  config(): Promise<unknown> {
    return this.llamar<unknown>("GET", "/config", undefined, 1, 10_000);
  }

  async herramientas(): Promise<DefHerramienta[]> {
    return normalizarHerramientas(await this.llamar<unknown>("GET", "/herramientas", undefined, 1, 10_000));
  }

  /**
   * Ejecutar una herramienta NO se repite solo (una nota o una oportunidad podrían duplicarse), salvo las de `SE_REPITEN_SIN_DUPLICAR`.
   * Si falla, el modelo recibe el error y lo dice con honestidad.
   */
  async herramienta(nombre: string, argumentos: Record<string, unknown>, conversacion_id: number | null, quiereComprar?: boolean): Promise<ResultadoHerramienta> {
    return this.ejecutarHerramienta({ nombre, argumentos, conversacion_id, ...(quiereComprar ? { quiere_comprar: true } : {}) });
  }

  /** Brian de la tienda: la misma ruta, SIN la clave `conversacion_id` y con `origen: "tienda"` (un Odoo viejo lo ignora). */
  async herramientaTienda(nombre: string, argumentos: Record<string, unknown>): Promise<ResultadoHerramienta> {
    return this.ejecutarHerramienta({ nombre, argumentos, origen: "tienda" });
  }

  private async ejecutarHerramienta(cuerpo: Record<string, unknown>): Promise<ResultadoHerramienta> {
    const seRepite = SE_REPITEN_SIN_DUPLICAR.has(String(cuerpo.nombre));
    try {
      const r = await this.llamar<{ ok?: boolean; resultado?: unknown; error?: string }>("POST", "/herramienta", cuerpo, seRepite ? 1 : 0, seRepite ? PLAZO_DE_LA_QUE_SE_REPITE_MS : 30_000);
      return r.ok === false ? { ok: false, error: r.error ?? "la herramienta falló", transitorio: false } : { ok: true, resultado: r.resultado };
    } catch (e) {
      const rechazo = e instanceof OdooError && e.estado === 422 && e.detalle ? e.detalle.slice(0, 400) : undefined;
      return { ok: false, error: e instanceof Error ? e.message : String(e), transitorio: !(e instanceof OdooError) || e.reintentable, ...(rechazo ? { rechazo } : {}) };
    }
  }

  /**
   * El punto de entrega (docs/UBICACION.md §1). Como `herramienta`: misma autenticación y SIN reintentos (lo que no se guardó se le pide
   * otra vez a la clienta). Nunca lanza, y el error que devuelve no lleva el cuerpo enviado (ahí van las coordenadas).
   */
  async guardarUbicacion(cuerpo: CuerpoUbicacion): Promise<ResultadoUbicacion> {
    try {
      const r = await this.llamar<{ ok?: boolean; resultado?: unknown; error?: unknown; motivo?: unknown }>("POST", "/ubicacion", cuerpo, 0, 20_000);
      if (r.ok === false) {
        return { ok: false, error: typeof r.error === "string" ? r.error.slice(0, 200) : "no se pudo guardar la ubicación", ...(typeof r.motivo === "string" ? { motivo: r.motivo.slice(0, 60) } : {}), estado: 200 };
      }
      const res = (r.resultado && typeof r.resultado === "object" ? r.resultado : {}) as { guardada?: unknown; zona?: unknown; envio?: unknown };
      return { ok: true, resultado: { guardada: res.guardada === true, zona: typeof res.zona === "string" ? res.zona : null, ...(res.envio !== undefined ? { envio: res.envio } : {}) } };
    } catch (e) {
      const o = e instanceof OdooError ? e : null;
      return { ok: false, error: o ? `Odoo contestó ${o.estado || "sin respuesta"}` : "no se pudo hablar con Odoo", ...(o?.motivo ? { motivo: o.motivo } : {}), estado: o?.estado ?? 0 };
    }
  }

  async seguimientoHecho(cuerpo: CuerpoSeguimientoHecho): Promise<void> {
    await this.llamar("POST", "/seguimiento/hecho", cuerpo, 2);
  }

  /** Idempotente (la misma foto no cambia nada): se puede repetir una vez. */
  async fotoPerfil(cuerpo: CuerpoFotoPerfil): Promise<{ guardada: boolean }> {
    const r = await this.llamar<{ guardada?: boolean }>("POST", "/foto-perfil", cuerpo, 1, 20_000);
    return { guardada: r.guardada === true };
  }

  /** Sin reintentos y con plazo corto: un «escribiendo» tardío no sirve, y jamás debe frenar una respuesta. */
  async escribiendo(cuerpo: CuerpoEscribiendo): Promise<void> {
    await this.llamar("POST", "/escribiendo", cuerpo, 0, 5_000);
  }

  /** Idempotente por `red` + `id_comentario` (y el resultado final no se pisa): se puede repetir. */
  comentario(cuerpo: CuerpoComentario): Promise<RespuestaComentario> {
    return this.llamar<RespuestaComentario>("POST", "/comentario", cuerpo, 1, 25_000);
  }

  /**
   * Palomitas y reacciones: una llamada por tanda, SIN reintentos aquí (los decide `entregarEventos`, que sabe cuánto tiempo queda).
   * Las fechas viajan en ISO como en el resto del contrato.
   */
  async eventos(eventos: EventoCanal[]): Promise<RespuestaEventos> {
    const cuerpo = { eventos: eventos.map((e) => ({ ...e, ts: new Date(e.ts).toISOString() })) };
    return this.llamar<RespuestaEventos>("POST", "/eventos", cuerpo, 0, 6_000);
  }
}

// ── Herramientas: tolerancia con la forma exacta que mande Odoo ─────────────

/**
 * Las herramientas que escriben pero Odoo reconoce repetidas: `cotizar` devuelve la MISMA cotización si los productos son los mismos, y si la
 * primera sigue corriendo la segunda la espera. Si Odoo tarda o se corta, se piden una vez más (conversación 487: la cotización sí quedó hecha
 * y a la clienta se le dijo que no se pudo). Los dos plazos juntos caben en el del turno.
 */
const SE_REPITEN_SIN_DUPLICAR = new Set(["cotizar"]);
const PLAZO_DE_LA_QUE_SE_REPITE_MS = 18_000;

const NOMBRE_VALIDO = /^[a-zA-Z0-9_-]{1,64}$/;

/** Acepta `[...]`, `{herramientas: [...]}` o `{resultado: [...]}`; cada una con nombres de campo en español o inglés. */
export function normalizarHerramientas(crudo: unknown): DefHerramienta[] {
  const obj = crudo as Record<string, unknown> | unknown[] | null;
  const lista = Array.isArray(obj)
    ? obj
    : Array.isArray(obj?.herramientas)
      ? obj.herramientas
      : Array.isArray(obj?.resultado)
        ? obj.resultado
        : Array.isArray(obj?.tools)
          ? obj.tools
          : [];
  const salida: DefHerramienta[] = [];
  const vistos = new Set<string>();
  for (const it of lista as Record<string, unknown>[]) {
    if (!it || typeof it !== "object") continue;
    const nombre = String(it.nombre ?? it.name ?? "");
    if (!NOMBRE_VALIDO.test(nombre) || vistos.has(nombre)) continue;
    vistos.add(nombre);
    const esquema = it.parametros ?? it.parameters ?? it.esquema ?? it.input_schema ?? it.inputSchema ?? it.schema;
    salida.push({
      nombre,
      descripcion: String(it.descripcion ?? it.description ?? ""),
      parametros: esquemaDeObjeto(esquema),
    });
  }
  return salida;
}

function esquemaDeObjeto(esquema: unknown): Record<string, unknown> {
  if (!esquema || typeof esquema !== "object" || Array.isArray(esquema)) return { type: "object", properties: {} };
  const e = { ...(esquema as Record<string, unknown>) };
  if (e.type === "object") {
    e.properties ??= {};
    return e;
  }
  if (e.type === undefined && e.properties && typeof e.properties === "object") return { ...e, type: "object" };
  // Un mapa de propiedades sin envoltorio.
  if (e.type === undefined) return { type: "object", properties: e };
  return { type: "object", properties: {} };
}

/** Caché de la lista de herramientas (cambia poco). Si Odoo falla, sirve la última buena. */
export class CargadorHerramientas {
  private ultima: { lista: DefHerramienta[]; en: number } | null = null;
  constructor(
    private readonly traer: () => Promise<DefHerramienta[]>,
    private readonly ahora: () => number = Date.now,
    private readonly ttlMs = 5 * 60_000,
  ) {}

  async obtener(): Promise<DefHerramienta[]> {
    const t = this.ahora();
    if (this.ultima && t - this.ultima.en < this.ttlMs) return this.ultima.lista;
    try {
      const lista = await this.traer();
      if (lista.length > 0) {
        this.ultima = { lista, en: t };
        return lista;
      }
      // Una lista vacía casi seguro es un error de Odoo: mejor la última buena. Y NUNCA se recuerda la vacía (ni 5 minutos):
      // sin herramientas el asistente no debe contestar, y el siguiente mensaje tiene que volver a preguntar.
      return this.ultima?.lista ?? [];
    } catch (e) {
      console.warn("[herramientas] Odoo no respondió:", String(e));
      return this.ultima?.lista ?? [];
    }
  }
}

/** `pausada_hasta` puede llegar como ISO, epoch en segundos o en milisegundos. null = sin fecha. */
export function aMilisegundosOdoo(v: string | number | null | undefined): number | null {
  if (v === null || v === undefined || v === "") return null;
  if (typeof v === "number") return v < 1e12 ? v * 1000 : v;
  if (/^\d+$/.test(v)) return aMilisegundosOdoo(Number(v));
  // Odoo suele mandar "2026-10-09 14:03:00" (UTC, sin zona).
  const iso = /^\d{4}-\d{2}-\d{2} \d{2}:\d{2}/.test(v) ? v.replace(" ", "T") + (/[zZ]|[+-]\d{2}:?\d{2}$/.test(v) ? "" : "Z") : v;
  const t = Date.parse(iso);
  return Number.isFinite(t) ? t : null;
}
