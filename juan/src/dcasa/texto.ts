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
 * «si el pago entra antes de la 1:00 p. m., sale hoy» se revisa entera: la condición va con lo que promete).
 */
export function oraciones(t: string): string[] {
  return t
    .split(/(?<=[.!?…])(?<![ap]\. ?m\.)\s+(?!m\.)|\n+/i)
    .map((s) => s.trim())
    .filter(Boolean);
}

/** Escapa un texto para usarlo dentro de una expresión regular. */
export function escaparRegex(t: string): string {
  return t.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
}
