// Utilidades de texto compartidas por las reglas de Juan (y de Andrés).

/** Minúsculas y sin acentos (la ñ se conserva: «año» no es «ano»). */
export function sinAcentos(t: string): string {
  return t
    .replace(/ñ/gi, (m) => (m === "ñ" ? "\u0001" : "\u0002"))
    .normalize("NFD")
    .replace(/[̀-ͯ]/g, "")
    .replace(/\u0001/g, "ñ")
    .replace(/\u0002/g, "Ñ")
    .toLowerCase();
}

/** Para comparar frases: sin acentos, sin signos, espacios simples. */
export function normalizar(t: string): string {
  return sinAcentos(t)
    .replace(/[^\p{L}\p{N}\s]/gu, " ")
    .replace(/\s+/g, " ")
    .trim();
}

/**
 * Parte en oraciones conservando cada una tal cual (incluida su puntuación). La hora «1:00 p. m.» o «8 a. m.» no corta la oración (así
 * «si el pago entra antes de la 1:00 p. m., sale hoy» se revisa entera: la condición va con lo que promete). Tampoco el balboa «B/. 7.95»
 * (conversación 396, 2026-12-17): partido ahí, la cifra quedaba en una oración sin su moneda y la guardia ya no la veía como dinero.
 */
export function oraciones(t: string): string[] {
  return t
    .split(/(?<=[.!?…])(?<![ap]\. ?m\.)(?<!\bB\/\.)\s+(?!m\.)|\n+/i)
    .map((s) => s.trim())
    .filter(Boolean);
}

/** Escapa un texto para usarlo dentro de una expresión regular. */
export function escaparRegex(t: string): string {
  return t.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
}

/** Los números seguidos de «%» de un texto («5% de descuento», «10 %»). */
export function porcentajesDeTexto(texto: string): number[] {
  return [...texto.matchAll(/(\d+(?:[.,]\d+)?)\s*%/g)].map((m) => Number(m[1].replace(",", "."))).filter((n) => Number.isFinite(n));
}

/** Quita las mitades de emoji sueltas (un par sustituto partido por un recorte). Un emoji entero no se toca. */
export function sinMitadesDeEmoji(t: string): string {
  return t.replace(/\p{Surrogate}/gu, "");
}

/** Las primeras `max` letras sin partir un emoji por la mitad: el que no cabe entero se queda fuera. */
export function recortar(t: string, max: number): string {
  if (t.length <= max) return t;
  const corte = t.slice(0, max);
  return /[\ud800-\udbff]$/.test(corte) ? corte.slice(0, -1) : corte;
}
