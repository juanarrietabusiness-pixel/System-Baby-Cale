// El detector de «conectado pero sordo» (2026-12-10).
//
// La falla: el socket de WhatsApp sigue abierto, el contenedor dice «conectada», la vigilancia lo ve sano… y ningún
// mensaje que llega se puede abrir. Pasa cuando las llaves de Signal que el contenedor tiene en memoria y las que
// guardó el Durable Object dejan de coincidir (una escritura que no llegó, un contenedor con la época vieja). Desde
// fuera no se ve nada: ni caída, ni error, solo clientas sin respuesta.
//
// La señal: el contenedor cuenta cada mensaje de una persona que llegó y no se pudo descifrar (lib/ilegibles.mjs) y se
// lo avisa al Durable Object (`/puente/ilegibles`). Si en `minutos` llegaron al menos `ilegibles` así, y MÁS ilegibles
// que legibles, está sordo. «Legibles» son los mensajes de clientas que sí llegaron abiertos al Worker (`entrantes` de
// la actividad, src/almacen.ts): se comparan con esos y no con los entregados a Juan, para que un Juan caído (que no
// recibe nada) no parezca un puente sordo.
//
// Qué se hace, a cualquier hora (no es una alarma de horario: un puente sordo de noche pierde a las clientas de la noche):
//   1. La primera vez: reiniciar el contenedor (época nueva: relee la sesión guardada) y avisar por Telegram que se hizo.
//   2. Si después de reiniciar SIGUE sordo: no se reinicia otra vez (sería un bucle) y se avisa que hace falta vincular
//      con QR de nuevo; el aviso se repite cada `reavisoMinutos` mientras siga.
//   3. Pasados `minutos` sanos desde el reinicio, se vuelve a empezar (y si se había pedido el QR, se avisa que volvió).
//
// Funciones puras, como src/alarmas.ts: dicen qué hacer y cómo queda el estado; quien llama reinicia, envía y guarda.

/** Lo que se recuerda entre vigilancias (vive en el diario). */
export interface EstadoSordera {
  /** Cuándo se reinició por sordera la última vez (ms), mientras no se haya dado por resuelto; null = nada en curso. */
  reinicioEn: number | null;
  /** Cuándo se avisó por última vez que hace falta el QR (ms), o null. */
  avisoQrEn: number | null;
  /** Cuántos reinicios por sordera hubo (para mostrar). */
  reinicios: number;
  /** La última vez que se vio sordo (ms), o null. */
  ultimaVezEn: number | null;
}

export interface ConfigSordera {
  /** Cuántos mensajes ilegibles dentro de la ventana hacen falta (y tienen que ser más que los legibles). */
  ilegibles: number;
  /** La ventana, en minutos. También es cuánto tiene que pasar sano tras un reinicio para darlo por resuelto. */
  minutos: number;
  /** Cada cuánto se repite el aviso de «hace falta el QR» mientras siga. */
  reavisoMinutos: number;
}

/**
 * Por defecto: 5 ilegibles en 10 minutos.
 *
 *  · Un ilegible suelto es normal: el teléfono de una clienta que cambió de aparato, o un mensaje que WhatsApp vuelve a
 *    mandar después (Baileys le pide que lo reenvíe y casi siempre llega bien). Por eso uno solo no dice nada.
 *  · 5 en 10 minutos, y más que los que sí se pudieron leer, ya no es una persona con mala suerte: es que el puente no
 *    puede abrir lo que le llega. En horario, el CRM de origen recibe varios mensajes por minuto en las horas fuertes
 *    (1.200 a 1.800 por semana): en 10 minutos sordo se pierden decenas de clientas.
 *  · Se cambian sin tocar código: `SORDERA_ILEGIBLES` y `SORDERA_MINUTOS` en wrangler.jsonc. El reaviso usa
 *    `ALERTA_REAVISO_MINUTOS`, el de las otras alarmas.
 */
export const SORDERA_POR_DEFECTO = { ilegibles: 5, minutos: 10 } as const;

export function sorderaNueva(): EstadoSordera {
  return { reinicioEn: null, avisoQrEn: null, reinicios: 0, ultimaVezEn: null };
}

export function normalizarSordera(guardado: Partial<EstadoSordera> | null | undefined): EstadoSordera {
  const base = sorderaNueva();
  if (!guardado || typeof guardado !== "object") return base;
  const num = (x: unknown) => (typeof x === "number" && Number.isFinite(x) ? x : null);
  return {
    reinicioEn: num(guardado.reinicioEn),
    avisoQrEn: num(guardado.avisoQrEn),
    reinicios: num(guardado.reinicios) ?? 0,
    ultimaVezEn: num(guardado.ultimaVezEn),
  };
}

export function leerConfigSordera(env: Record<string, unknown>): ConfigSordera {
  const n = (v: unknown, d: number, min: number, max: number) => {
    const x = Number(v);
    return v !== undefined && v !== "" && Number.isFinite(x) ? Math.min(max, Math.max(min, Math.round(x))) : d;
  };
  return {
    // Al menos 2: con 1, un solo mensaje raro reiniciaría el contenedor.
    ilegibles: n(env.SORDERA_ILEGIBLES, SORDERA_POR_DEFECTO.ilegibles, 2, 1000),
    minutos: n(env.SORDERA_MINUTOS, SORDERA_POR_DEFECTO.minutos, 2, 240),
    reavisoMinutos: n(env.ALERTA_REAVISO_MINUTOS, 120, 10, 10080),
  };
}

/**
 * Desde cuándo se cuentan los mensajes: la ventana de `minutos`, pero nunca antes del último reinicio por sordera (lo
 * de antes ya se atendió; lo que importa es si DESPUÉS de reiniciar sigue igual).
 */
export function inicioDeLaVentana(estado: EstadoSordera, ahora: number, cfg: ConfigSordera): number {
  // Las cuentas van por minuto: se empieza en el minuto SIGUIENTE al reinicio, para que los ilegibles que lo causaron
  // (anotados en ese mismo minuto) no se cuenten otra vez como «sigue sordo». Lo que llega en los segundos que faltan
  // de ese minuto, el contenedor nuevo todavía está arrancando.
  const trasElReinicio = estado.reinicioEn === null ? 0 : (Math.floor(estado.reinicioEn / 60_000) + 1) * 60_000;
  return Math.max(ahora - cfg.minutos * 60_000, trasElReinicio);
}

export interface AvisoSordera {
  tipo: "sordera" | "sordera_qr" | "sordera_recuperada";
  texto: string;
}

const CANAL = "WhatsApp por QR (el puente)";

/**
 * @param lectura  Lo contado desde `inicioDeLaVentana(…)`: mensajes ilegibles y legibles (entrantes abiertos).
 * @param vinculado  Hay una sesión vinculada (sin ella, no hay nada que leer y nada que reiniciar).
 */
export function evaluarSordera(
  lectura: { ilegibles: number; legibles: number },
  previo: EstadoSordera,
  ahora: number,
  cfg: ConfigSordera,
  vinculado = true,
): { estado: EstadoSordera; accion: "nada" | "reiniciar"; avisos: AvisoSordera[] } {
  const estado = normalizarSordera(previo);
  const avisos: AvisoSordera[] = [];
  const sordo = vinculado && lectura.ilegibles >= cfg.ilegibles && lectura.ilegibles > lectura.legibles;
  if (sordo) estado.ultimaVezEn = ahora;

  if (estado.reinicioEn === null) {
    if (!sordo) return { estado, accion: "nada", avisos };
    estado.reinicioEn = ahora;
    estado.reinicios += 1;
    avisos.push({
      tipo: "sordera",
      texto:
        `${CANAL} está conectado pero NO puede abrir los mensajes que llegan: ${lectura.ilegibles} ilegibles en ` +
        `${cfg.minutos} min (y ${lectura.legibles} que sí se leyeron). Se reinició solo para releer la sesión guardada; ` +
        "por ahora no hay que hacer nada. Si no se arregla, avisa otra vez.",
    });
    return { estado, accion: "reiniciar", avisos };
  }

  // Ya se reinició: no se vuelve a reiniciar (sería un bucle), se avisa.
  if (sordo) {
    const toca = estado.avisoQrEn === null || ahora - estado.avisoQrEn >= cfg.reavisoMinutos * 60_000;
    if (toca) {
      avisos.push({
        tipo: "sordera_qr",
        texto:
          `${estado.avisoQrEn === null ? "" : "Sigue igual. "}${CANAL} se reinició y SIGUE sin poder abrir los mensajes ` +
          `que llegan (${lectura.ilegibles} ilegibles desde el reinicio). Hace falta vincular con QR de nuevo: en el ` +
          "panel, «Desvincular» y escanear el código nuevo desde el teléfono del negocio. Mientras tanto, contesta desde " +
          "el teléfono: el asistente no está viendo esos mensajes. Detalle: docs/JUAN_PUENTE.md («Conectado pero sordo»).",
      });
      estado.avisoQrEn = ahora;
    }
    return { estado, accion: "nada", avisos };
  }

  // Sano desde el reinicio. Pasado un rato entero así, se da por resuelto.
  if (ahora - estado.reinicioEn >= cfg.minutos * 60_000) {
    if (estado.avisoQrEn !== null) {
      avisos.push({ tipo: "sordera_recuperada", texto: `${CANAL} volvió a leer los mensajes que llegan.` });
    }
    estado.reinicioEn = null;
    estado.avisoQrEn = null;
  }
  return { estado, accion: "nada", avisos };
}
