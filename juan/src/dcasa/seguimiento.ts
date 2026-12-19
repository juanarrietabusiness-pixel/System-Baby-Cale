// El seguimiento a quien preguntó y no volvió a escribir (2026-12-17, conversaciones 158, 161, 179 y 180).
//
// Lo que salió mal en la ronda n.º 2 de esa mañana: el modelo veía la conversación cortada en el último mensaje de la clienta (sin lo que
// ya le había contestado el asistente ni el seguimiento n.º 1) y sin fechas, y le respondía ese mensaje viejo como si fuera nuevo
// («Buenas noches» a las 9:30 a. m., «solo vendemos Nateen y Velvee» a una pregunta de hacía seis días). Aquí va lo que lo evita:
//   · `conversacionDelSeguimiento`: la conversación entera, con la fecha y hora de cada mensaje y quién lo dijo, como dato.
//   · `saludoDeLaHora` y `conElSaludoDeLaHora`: el saludo lo pone el código según la hora de Panamá, no el modelo.
//   · `tallasSinRespaldo`: una talla que no está en el inventario de HOY (agotada, archivada o nunca consultada) no se nombra.
//   · `productosAgotadosNombrados`: tampoco un producto que hoy no hay (sin existencias, sin publicar o con todas sus tallas agotadas).

import type { Rol } from "../motor/almacen";
import { textoParaElModelo } from "./sensibles";
import { clavesDeLaOpcion, clavesNombradas, productoNombrado, tallasNombradas, type CatalogoDelTurno } from "./tallas";
import { oraciones } from "./texto";

export type Saludo = "Buenos días" | "Buenas tardes" | "Buenas noches";

function horaEn(zona: string, ms: number): number {
  const formato = (z: string) => new Intl.DateTimeFormat("en-US", { timeZone: z, hour: "numeric", hourCycle: "h23" }).format(new Date(ms));
  let h: string;
  try {
    h = formato(zona);
  } catch {
    h = formato("America/Panama");
  }
  return Number.parseInt(h, 10) % 24;
}

/** El saludo de esa hora en la zona de la tienda: días de 5:00 a 11:59, tardes de 12:00 a 18:59, noches de 19:00 a 4:59. */
export function saludoDeLaHora(zona: string, ms: number): Saludo {
  const h = horaEn(zona, ms);
  if (h >= 5 && h < 12) return "Buenos días";
  if (h >= 12 && h < 19) return "Buenas tardes";
  return "Buenas noches";
}

const SALUDOS = "(?:hola|buen(?:os|as)?\\s+d[ií]as?|buen\\s+d[ií]a|buenas\\s+tardes|buenas\\s+noches|buenas)";
const SALUDO_AL_EMPEZAR = new RegExp(`^(¡\\s*)?${SALUDOS}(?:[\\s,]+${SALUDOS})*`, "i");
const SALUDO_DE_LA_HORA = /\bbuen(?:os|as)?\s+d[ií]as?\b|\bbuen\s+d[ií]a\b|\bbuenas\s+tardes\b|\bbuenas\s+noches\b/gi;

const conLaMayusculaDe = (modelo: string, texto: string) =>
  modelo.charAt(0) === modelo.charAt(0).toUpperCase() ? texto : texto.charAt(0).toLowerCase() + texto.slice(1);

/**
 * El mensaje empieza con el saludo de la hora, sea cual sea el que escribió el modelo: el suyo se cambia («Hola Karen, …» → «Buenas
 * tardes, Karen, …»; «Buenas noches. Sí, …» → «Buenos días. Sí, …») y, si no saludó, se le pone delante. Un saludo de otra hora en medio
 * del texto («que tenga buenas noches» a las 9 a. m.) también se cambia.
 */
export function conElSaludoDeLaHora(texto: string, saludo: Saludo): string {
  const t = texto.trim();
  const m = t.match(SALUDO_AL_EMPEZAR);
  let salida: string;
  if (m) {
    const resto = t.slice(m[0].length);
    const abre = m[1] ? "¡" : "";
    // «Hola Karen» → «Buenas tardes, Karen»: si después viene una palabra (un nombre), va con coma.
    salida = /^[\p{L}]/u.test(resto.trimStart()) ? `${abre}${saludo}, ${resto.trimStart()}` : `${abre}${saludo}${resto}`;
  } else {
    salida = `${saludo}. ${t}`;
  }
  const inicio = salida.indexOf(saludo) + saludo.length;
  const cola = salida.slice(inicio).replace(SALUDO_DE_LA_HORA, (x) => (x.toLowerCase().replace(/\s+/g, " ") === saludo.toLowerCase() ? x : conLaMayusculaDe(x, saludo)));
  return salida.slice(0, inicio) + cola;
}

export interface FilaDelSeguimiento {
  rol: Rol;
  texto: string;
  ts: number;
}

const QUIEN: Record<Rol, string> = { cliente: "Cliente", bot: "Tienda (asistente)", vendedora: "Tienda (persona del equipo)" };
const MAX_LARGO_DEL_MENSAJE = 600;

function fechaCorta(zona: string, ms: number): string {
  const opciones: Intl.DateTimeFormatOptions = { weekday: "short", day: "numeric", month: "short", hour: "numeric", minute: "2-digit", hour12: true };
  try {
    return new Intl.DateTimeFormat("es-PA", { ...opciones, timeZone: zona }).format(new Date(ms));
  } catch {
    return new Intl.DateTimeFormat("es-PA", { ...opciones, timeZone: "America/Panama" }).format(new Date(ms));
  }
}

function haceCuanto(ms: number): string {
  const horas = Math.max(0, Math.round(ms / 3600_000));
  if (horas < 1) return "hace menos de una hora";
  if (horas < 36) return horas === 1 ? "hace 1 hora" : `hace ${horas} horas`;
  const dias = Math.round(horas / 24);
  return `hace ${dias} días`;
}

/**
 * La conversación para el modelo del seguimiento: los últimos mensajes, de quien sean (también lo que ya contestó el asistente y el
 * seguimiento anterior), con su fecha y hora, como DATO. Al final, qué hora es, cuánto hace que la persona escribió y que sus preguntas
 * de arriba ya tienen respuesta: así retoma la compra en vez de contestar un mensaje viejo como si fuera nuevo.
 */
export function conversacionDelSeguimiento(filas: readonly FilaDelSeguimiento[], zona: string, ahora: number, numero: 1 | 2): string {
  const lineas = filas.map((f) => {
    const texto = textoParaElModelo(f.texto).replace(/\s*\n\s*/g, " / ").replace(/[<>]/g, "").trim();
    const corto = texto.length > MAX_LARGO_DEL_MENSAJE ? `${texto.slice(0, MAX_LARGO_DEL_MENSAJE)}…` : texto;
    return `[${fechaCorta(zona, f.ts)}] ${QUIEN[f.rol]}: ${corto || "(sin texto)"}`;
  });
  const ultimaDelCliente = [...filas].reverse().find((f) => f.rol === "cliente");
  const ultima = filas.at(-1);
  const partes = [`Ahora es ${fechaCorta(zona, ahora)} (hora de Panamá).`];
  if (ultimaDelCliente) partes.push(`La persona escribió por última vez ${haceCuanto(ahora - ultimaDelCliente.ts)}.`);
  if (ultima && ultima.rol !== "cliente") partes.push("Lo último de la conversación lo dijo la tienda: lo que la persona preguntó antes ya tiene respuesta arriba.");
  partes.push(
    `No contestes otra vez un mensaje viejo como si fuera nuevo ni repitas lo que ya se le dijo. Redacta ahora el seguimiento n.º ${numero}: retoma la compra desde lo último que se habló.`,
  );
  return `<conversacion>\n${lineas.join("\n") || "(sin mensajes)"}\n</conversacion>\n\n${partes.join(" ")}`;
}

/**
 * Las tallas que el borrador nombra y que el inventario de hoy no respalda: agotadas, que ya no están (un producto archivado llega aquí
 * con todas sus tallas agotadas) o que no se consultaron. Un seguimiento no ofrece lo que no hay (conversaciones 158 y 180: la Pants L).
 */
export function tallasSinRespaldo(texto: string, catalogo: CatalogoDelTurno, marca?: string): string[] {
  const malas: string[] = [];
  for (const o of oraciones(texto)) {
    const claves = clavesNombradas(o);
    if (claves.length === 0) continue;
    const n = productoNombrado(o, catalogo, marca);
    if (n.unico) {
      const producto = n.unico;
      for (const t of tallasNombradas(o, producto)) if (t.disponibilidad === "agotado") malas.push(`la ${t.opcion} de ${producto.nombre} (agotada)`);
      const suyas = new Set(producto.tallas.flatMap((t) => clavesDeLaOpcion(t.opcion)));
      for (const k of claves) if (!suyas.has(k)) malas.push(`la ${k} de ${producto.nombre} (no la tiene hoy)`);
      continue;
    }
    for (const k of claves) {
      const hay = catalogo.productos.some((p) => p.tallas.some((t) => t.disponibilidad !== "agotado" && clavesDeLaOpcion(t.opcion).includes(k)));
      if (!hay) malas.push(`la ${k} (no está en el inventario de hoy)`);
    }
  }
  return [...new Set(malas)];
}

/**
 * Los productos que el borrador nombra y que hoy no hay: sin existencias, ya no están en la tienda (archivados o sin publicar) o con todas
 * sus tallas agotadas. Se mira cada uno por su cuenta, porque una oración puede nombrar dos («los Nateen de cierre y las toallitas Dany
 * Baby»). Conversación 201 (2026-12-19): el seguimiento n.º 2 ofreció unas toallitas sin publicar, sin nombrar ninguna talla.
 */
export function productosAgotadosNombrados(texto: string, catalogo: CatalogoDelTurno, marca?: string): string[] {
  const agotados = catalogo.productos.filter((p) => p.agotado || (p.tallas.length > 0 && p.tallas.every((t) => t.disponibilidad === "agotado")));
  const malos = agotados.filter((p) => oraciones(texto).some((o) => productoNombrado(o, { productos: [p], kits: [], cuentas: [] }, marca).unico));
  return [...new Set(malos.map((p) => `${p.nombre} (hoy no hay)`))];
}
