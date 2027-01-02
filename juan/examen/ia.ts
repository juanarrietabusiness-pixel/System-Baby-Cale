// La IA del examen: un interruptor sobre `fetch`.
//
//   · «guion»: para REPETIR la historia de un caso (lo que Caleb ya había dicho en el chat real) sin gastar nada. Contesta lo que el
//     caso dice, paso a paso; si la guardia pide otra pasada, repite el mismo texto.
//   · «real»: el turno que se examina. La petición sale tal cual a la API de Anthropic (la misma que arma el Worker en producción) y se
//     anota lo que costó, qué modelo contestó y qué herramientas pidió.
//
// La clave no vive aquí ni en el repositorio: se lee de la variable de entorno EXAMEN_API_KEY de quien corre el examen
// (el Worker manda una de relleno y aquí se cambia por esa). Nunca se escribe en la salida ni en un registro.

import { vi } from "vitest";
import { dormir, fetchReal } from "../test/integracion/ayuda";

export interface PasoDelGuion {
  /** Llamadas a herramientas de este paso. Un argumento `{"$": "cotizar_envio.lugar_id"}` toma el dato de un resultado anterior. */
  llamadas?: { nombre: string; args?: Record<string, unknown> }[];
  texto?: string;
}

export interface LlamadaReal {
  modelo: string;
  estado: number;
  ms: number;
  intentos: number;
  entrada: number;
  salida: number;
  cache_lectura: number;
  cache_escritura: number;
  stop: string;
  texto: string;
  herramientas: { nombre: string; args: unknown }[];
  /** Lo que devolvieron las herramientas pedidas en la llamada ANTERIOR (viene en esta petición). */
  resultados: { nombre: string; resultado: string }[];
  /** Si la petición llevaba herramientas (la pasada de corrección y el seguimiento van sin ellas). */
  con_herramientas: boolean;
  /** Las notas del código que viajaron en el último mensaje del usuario (`[Sistema: …]`): para ver qué se le dijo al modelo en ese turno. */
  notas: string[];
}

/** Las notas `[Sistema: …]` del último mensaje del usuario de la petición (recortadas). */
function notasDelTurno(cuerpo: any): string[] {
  const ultimo = [...(cuerpo.messages ?? [])].reverse().find((m: any) => m.role === "user");
  const texto = typeof ultimo?.content === "string" ? ultimo.content : (ultimo?.content ?? []).filter((b: any) => b?.type === "text").map((b: any) => b.text).join("\n");
  return [...String(texto ?? "").matchAll(/\[Sistema:[^\]]*\]/g)].map((m) => recortar(m[0], 2500));
}

/** Las correcciones de la guardia que lleva la petición (van en el bloque de sistema de la segunda pasada). */
function correccionesDe(cuerpo: any): string[] {
  return [...JSON.stringify(cuerpo.system ?? "").matchAll(/<correccion>(.*?)<\/correccion>/g)].map((m) => recortar(m[1].replace(/\\n/g, " ").replace(/\\"/g, '"'), 2500));
}

/** Precios por millón de tokens (USD), de la tabla pública de Anthropic a la fecha del examen. Solo para estimar el costo. */
export const PRECIOS: Record<string, { entrada: number; salida: number }> = {
  "claude-haiku-4-5": { entrada: 1, salida: 5 },
  "claude-haiku-5-5": { entrada: 0.1, salida: 0.5 },
  "claude-sonnet-5-5": { entrada: 2, salida: 10 },
  "claude-sonnet-5-6": { entrada: 2, salida: 10 },
  "claude-opus-5-5": { entrada: 4, salida: 20 },
  "claude-opus-5-6": { entrada: 4, salida: 20 },
};

export function costoDe(l: Pick<LlamadaReal, "modelo" | "entrada" | "salida" | "cache_lectura" | "cache_escritura">): number {
  // La API contesta con el nombre fechado del modelo («claude-haiku-4-5-20251001»): el precio es el de su nombre corto.
  const p = PRECIOS[l.modelo] ?? PRECIOS[l.modelo.replace(/-\d{8}$/, "")] ?? { entrada: 4, salida: 20 };
  return (l.entrada * p.entrada + l.cache_lectura * p.entrada * 0.1 + l.cache_escritura * p.entrada * 1.25 + l.salida * p.salida) / 1e6;
}

const recortar = (t: string, n: number) => (t.length > n ? `${t.slice(0, n)}… [+${t.length - n}]` : t);
const aTexto = (x: unknown): string => (typeof x === "string" ? x : JSON.stringify(x));

function resultadosPrevios(cuerpo: any): Map<string, any> {
  const nombres = new Map<string, string>();
  const resultados = new Map<string, any>();
  for (const m of cuerpo.messages ?? []) {
    if (!Array.isArray(m.content)) continue;
    for (const b of m.content) {
      if (b.type === "tool_use") nombres.set(b.id, b.name);
      if (b.type === "tool_result") {
        const crudo = Array.isArray(b.content) ? b.content.map((c: any) => c.text ?? "").join("") : aTexto(b.content);
        let parsed: unknown = crudo;
        try {
          parsed = JSON.parse(crudo);
        } catch {
          /* texto plano */
        }
        resultados.set(nombres.get(b.tool_use_id) ?? b.tool_use_id, parsed);
      }
    }
  }
  return resultados;
}

/** `{"$": "cotizar_envio.lugar_id"}` → el dato del resultado de esa herramienta en este turno. */
function resolver(valor: unknown, previos: Map<string, any>): unknown {
  if (Array.isArray(valor)) return valor.map((v) => resolver(v, previos));
  if (valor && typeof valor === "object") {
    const o = valor as Record<string, unknown>;
    if (typeof o.$ === "string" && Object.keys(o).length === 1) {
      const [nombre, ...ruta] = o.$.split(".");
      const base = previos.get(nombre);
      const buscar = (desde: any) => ruta.reduce((x, k) => (x == null ? undefined : x[/^\d+$/.test(k) ? Number(k) : k]), desde);
      const v = buscar(base) ?? buscar(base?.resultado);
      if (v === undefined) throw new Error(`el guion pide ${o.$} y ese dato no salió (resultado: ${recortar(aTexto(base), 300)})`);
      return v;
    }
    return Object.fromEntries(Object.entries(o).map(([k, v]) => [k, resolver(v, previos)]));
  }
  return valor;
}

export function ponerLaIa() {
  const e = {
    modo: "guion" as "guion" | "real",
    guion: [] as PasoDelGuion[],
    paso: 0,
    ultimoTexto: "Listo.",
    /** Las llamadas reales del turno que se examina. */
    llamadas: [] as LlamadaReal[],
    /** Errores de la API real (después de reintentar): el caso no cuenta y se repite. */
    fallos: [] as string[],
    /** Lo que devolvieron las herramientas que el guion llamó al repetir la historia (para comprobar que el estado quedó armado). */
    delGuion: [] as { nombre: string; resultado: string }[],
    /** Cuánto se guarda de cada resultado del guion (la sonda de datos los guarda enteros). */
    largoDelGuion: 700,
    /** El guion pidió un dato que no salió: el estado del caso no quedó armado. */
    fallosDelGuion: [] as string[],
    limites: "" as string,
    /** Las notas `[Sistema: …]` que el código le mandó al modelo, en orden (también en el ensayo, que no gasta). */
    notasVistas: [] as string[],
    /** Lo que la guardia le dijo al modelo al rechazarle un borrador (`<correccion>…</correccion>`), en el orden en que pasó. */
    correccionesVistas: [] as string[],
  };
  let n = 0;

  async function guionada(cuerpo: any): Promise<Response> {
    for (const nota of notasDelTurno(cuerpo)) if (e.notasVistas.at(-1) !== nota) e.notasVistas.push(nota);
    for (const c of correccionesDe(cuerpo)) if (!e.correccionesVistas.includes(c)) e.correccionesVistas.push(c);
    const previos = resultadosPrevios(cuerpo);
    for (const [nombre, r] of previos) {
      const texto = recortar(aTexto(r), e.largoDelGuion);
      if (!e.delGuion.some((x) => x.nombre === nombre && x.resultado === texto)) e.delGuion.push({ nombre, resultado: texto });
    }
    const sinHerramientas = !(cuerpo.tools ?? []).length;
    let actual = e.guion[e.paso];
    // Una pasada sin herramientas (la de corrección de la guardia) no puede llamar herramientas: se le da el texto.
    while (actual?.llamadas?.length && sinHerramientas) actual = e.guion[++e.paso];
    if (actual) e.paso++;
    let content: unknown[];
    let llamadas: unknown[] | null = null;
    if (actual?.llamadas?.length) {
      try {
        llamadas = actual.llamadas.map((l) => ({ type: "tool_use", id: `toolu_ex_${++n}`, name: l.nombre, input: resolver(l.args ?? {}, previos) }));
      } catch (err) {
        e.fallosDelGuion.push(String(err).slice(0, 400));
        e.paso = e.guion.length; // lo que sigue del guion dependía de esto: se corta aquí y el caso lo dice
      }
    }
    if (llamadas) {
      content = llamadas;
    } else {
      if (actual?.texto) e.ultimoTexto = actual.texto;
      content = [{ type: "text", text: e.ultimoTexto }];
    }
    return Response.json({
      id: `msg_ex_${++n}`,
      type: "message",
      role: "assistant",
      model: cuerpo.model,
      content,
      stop_reason: llamadas ? "tool_use" : "end_turn",
      stop_sequence: null,
      usage: { input_tokens: 0, output_tokens: 0, cache_creation_input_tokens: 0, cache_read_input_tokens: 0 },
    });
  }

  async function real(direccion: string, init: RequestInit | undefined): Promise<Response> {
    const cuerpo = JSON.parse(String(init?.body ?? "{}"));
    const clave = process.env.EXAMEN_API_KEY;
    if (clave) {
      const cabeceras = new Headers(init?.headers);
      cabeceras.set("x-api-key", clave);
      init = { ...init, headers: cabeceras };
    }
    const inicio = Date.now();
    let ultimo: Response | undefined;
    let intentos = 0;
    for (; intentos < 7; ) {
      intentos++;
      try {
        ultimo = await fetchReal(direccion, init);
      } catch (err) {
        e.fallos.push(`red: ${String(err).slice(0, 200)}`);
        await dormir(2000 * intentos);
        continue;
      }
      if (ultimo.status !== 429 && ultimo.status !== 529 && ultimo.status < 500) break;
      const espera = Number(ultimo.headers.get("retry-after") ?? 0) * 1000 || 3000 * intentos;
      await dormir(Math.min(espera, 30_000));
    }
    if (!ultimo) throw new Error("la API de la IA no contestó");
    const texto = await ultimo.text();
    const limites = ["requests", "input-tokens", "output-tokens"].map((k) => `${k}=${ultimo!.headers.get(`anthropic-ratelimit-${k}-limit`) ?? "?"}`).join(" ");
    if (limites !== e.limites) e.limites = limites;
    let json: any = {};
    try {
      json = JSON.parse(texto);
    } catch {
      /* no era JSON */
    }
    if (ultimo.status !== 200) e.fallos.push(`HTTP ${ultimo.status}: ${recortar(texto, 300)}`);
    const previos = resultadosPrevios(cuerpo);
    const bloques: any[] = Array.isArray(json.content) ? json.content : [];
    e.llamadas.push({
      modelo: String(json.model ?? cuerpo.model ?? ""),
      estado: ultimo.status,
      ms: Date.now() - inicio,
      intentos,
      entrada: json.usage?.input_tokens ?? 0,
      salida: json.usage?.output_tokens ?? 0,
      cache_lectura: json.usage?.cache_read_input_tokens ?? 0,
      cache_escritura: json.usage?.cache_creation_input_tokens ?? 0,
      stop: String(json.stop_reason ?? ""),
      texto: bloques.filter((b) => b.type === "text").map((b) => b.text).join("\n"),
      herramientas: bloques.filter((b) => b.type === "tool_use").map((b) => ({ nombre: b.name, args: b.input })),
      resultados: [...previos].map(([nombre, r]) => ({ nombre, resultado: recortar(aTexto(r), 1800) })),
      con_herramientas: (cuerpo.tools ?? []).length > 0,
      notas: notasDelTurno(cuerpo),
    });
    for (const nota of notasDelTurno(cuerpo)) if (e.notasVistas.at(-1) !== nota) e.notasVistas.push(nota);
    for (const c of correccionesDe(cuerpo)) if (!e.correccionesVistas.includes(c)) e.correccionesVistas.push(c);
    return new Response(texto, { status: ultimo.status, headers: ultimo.headers });
  }

  vi.stubGlobal("fetch", async (recurso: unknown, init?: RequestInit) => {
    const direccion = typeof recurso === "string" ? recurso : recurso instanceof URL ? recurso.toString() : (recurso as Request).url;
    if (direccion.startsWith("https://api.anthropic.com/")) {
      return e.modo === "real" ? real(direccion, init) : guionada(JSON.parse(String(init?.body ?? "{}")));
    }
    if (direccion.startsWith("https://api.telegram.org/")) throw new Error("el examen no habla con Telegram");
    return fetchReal(recurso as string, init);
  });

  return {
    estado: e,
    guionar(pasos: PasoDelGuion[]) {
      e.modo = "guion";
      e.guion = pasos;
      e.paso = 0;
      e.ultimoTexto = pasos.findLast((p) => p.texto)?.texto ?? "Listo.";
    },
    deVerdad() {
      e.modo = "real";
      e.llamadas = [];
      e.fallos = [];
    },
  };
}
