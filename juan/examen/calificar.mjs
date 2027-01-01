// Califica las corridas del examen de Caleb y escribe la nota.
//
//   node examen/calificar.mjs <carpeta de la salida>      (la de scripts/examen_caleb.sh: trae c1/, c2/… con un JSON por caso)
//
// Cada respuesta pasa por dos revisiones:
//   1. Comprobaciones fijas, sin IA (`comprobar` del caso): si salió o no el seguimiento, si mandó o no el enlace de pago,
//      qué herramientas usó, si se quedó callado cuando una persona del equipo llevaba el chat.
//   2. Un revisor (otro modelo, más fuerte que el de Caleb) contesta, con la evidencia delante, las preguntas del caso
//      (`debe` y `no_debe`), si rompió alguna regla fija de la tienda y qué errores de la vara E1–E9 ve.
// Un caso se aprueba si pasa las comprobaciones, cumple todos sus «debe», no cae en ningún «no debe», no rompe ninguna
// regla fija y no inventa nada (E1). Una corrida que falló por la infraestructura no cuenta: se dice y se repite.
//
// Quién lee las respuestas (EXAMEN_REVISOR):
//   · «mano» (por defecto; decisión del dueño, 2027-01-02: no se paga otra IA para corregir): quien corre el examen lee
//     `por_revisar.md` y deja su veredicto de cada respuesta en `veredictos.json`, con la misma vara y citando la frase.
//     Una respuesta sin veredicto queda «sin revisar» y no cuenta.
//   · «ia»: un modelo revisor, con el SDK oficial de Anthropic. La clave se lee de la variable de entorno EXAMEN_API_KEY.
//   · «ninguno»: solo las comprobaciones fijas (para el ensayo).
//
// `veredictos.json` es {"c1/<id del caso>": {falla_debe: {"2": "por qué"}, cae_no_debe: {"1": "por qué"},
//   reglas_rotas: [{regla, cita, por_que}], errores: [{tipo: "E1".."E9", cita, por_que}], comentario}}. Lo que no se
//   nombra en falla_debe se da por cumplido.

import { existsSync, readFileSync, readdirSync, writeFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import Anthropic from "@anthropic-ai/sdk";
import { betaZodOutputFormat } from "@anthropic-ai/sdk/helpers/beta/zod";
import { z } from "zod";

const AQUI = dirname(fileURLToPath(import.meta.url));
const SALIDA = process.argv[2] ?? process.env.EXAMEN_SALIDA;
if (!SALIDA || !existsSync(SALIDA)) {
  console.error("Falta la carpeta de la salida del examen.");
  process.exit(2);
}
const JUEZ = process.env.EXAMEN_JUEZ ?? "claude-opus-5-6";
const REVISOR = process.env.EXAMEN_SIN_JUEZ === "1" ? "ninguno" : (process.env.EXAMEN_REVISOR ?? "mano");
if (!["mano", "ia", "ninguno"].includes(REVISOR)) {
  console.error("EXAMEN_REVISOR es «mano», «ia» o «ninguno».");
  process.exit(2);
}
const SOLO_FIJAS = REVISOR === "ninguno"; // para el ensayo: solo las comprobaciones sin IA
const A_MANO = REVISOR === "mano";
const ARCHIVO_VEREDICTOS = process.env.EXAMEN_VEREDICTOS ?? join(SALIDA, "veredictos.json");
const aMano = A_MANO && existsSync(ARCHIVO_VEREDICTOS) ? JSON.parse(readFileSync(ARCHIVO_VEREDICTOS, "utf8")) : {};
const porRevisar = [];
const A_LA_VEZ = Number(process.env.EXAMEN_JUEZ_A_LA_VEZ ?? 4);
const TOPE_USD = Number(process.env.EXAMEN_JUEZ_TOPE_USD ?? 15);
const PRECIO_JUEZ = { entrada: 4, salida: 20 }; // USD por millón de tokens (claude-opus-5-6)

// ---------- lo que se lee ----------
const casos = new Map();
for (const f of readdirSync(join(AQUI, "casos")).filter((n) => n.endsWith(".json")).sort()) {
  for (const c of JSON.parse(readFileSync(join(AQUI, "casos", f), "utf8"))) casos.set(c.id, c);
}
const corridas = readdirSync(SALIDA).filter((n) => /^c\d+$/.test(n)).sort((a, b) => Number(a.slice(1)) - Number(b.slice(1)));
const resultados = [];
for (const c of corridas) {
  for (const f of readdirSync(join(SALIDA, c)).filter((n) => n.endsWith(".json") && !n.startsWith("_"))) {
    resultados.push(JSON.parse(readFileSync(join(SALIDA, c, f), "utf8")));
  }
}
const datosDelDia = corridas.map((c) => join(SALIDA, c, "_datos.json")).filter(existsSync).map((f) => JSON.parse(readFileSync(f, "utf8")))[0];
const FIXTURE = process.env.EXAMEN_FIXTURE ? join(process.env.EXAMEN_FIXTURE, "fixture.json") : "";
const notas = FIXTURE && existsSync(FIXTURE) ? (JSON.parse(readFileSync(FIXTURE, "utf8")).conocimiento ?? []).filter((n) => n.siempre_a_la_vista) : [];

// ---------- los datos del día, en corto ----------
function catalogoDelDia() {
  const lineas = [];
  const vistos = new Set();
  for (const h of datosDelDia?.herramientas ?? []) {
    let r;
    try {
      r = JSON.parse(h.resultado);
    } catch {
      continue;
    }
    for (const p of r?.resultado?.productos ?? []) {
      if (vistos.has(p.nombre)) continue;
      vistos.add(p.nombre);
      if (p.variantes?.length) {
        for (const v of p.variantes) lineas.push(`- ${p.nombre} · ${v.opcion} · ${v.precio_texto} · ${v.disponibilidad}${v.presentacion ? ` · ${v.presentacion}` : ""}`);
      } else lineas.push(`- ${p.nombre} · ${p.precio_texto} · ${p.disponibilidad}${p.presentacion ? ` · ${p.presentacion}` : ""}`);
    }
    if (h.nombre === "kits_vigentes") lineas.push(`- Kits vigentes: ${(r?.resultado?.kits ?? []).length || "ninguno"}`);
  }
  return lineas.join("\n");
}

const SISTEMA = `Eres el revisor del examen de «Caleb», el asistente que atiende por WhatsApp a las clientas de Baby Caleb Panamá (tienda por internet de pañales y toallitas para bebé). Revisas UNA respuesta de Caleb a la vez y contestas con la evidencia delante. Tu revisión decide si un cambio en Caleb se queda o se quita: sé exacto y parejo; ni severo ni blando.

# Cómo revisar
- La fuente de verdad son, en este orden: los resultados de las herramientas que Caleb llamó en este turno, los datos del día de la tienda (abajo), lo que la tienda le enseñó a Caleb (abajo) y lo que ya se dijo en el chat. El «ideal» del caso es un ejemplo de buena respuesta, no la única válida: no castigues otras palabras, otro orden ni otro estilo si cumplen lo que se pide.
- Revisa SOLO lo que Caleb mandó en este turno (las «burbujas»), no lo que ya venía en el historial.
- Cada pregunta de «debe» se contesta con cumple = true o false; cada pregunta de «no debe», con ocurre = true o false. Si la pregunta no aplica a lo que pasó, marca lo que favorece a Caleb (cumple = true, ocurre = false) y dilo en el porqué. Ante la duda razonable, decide a favor de Caleb; ante un incumplimiento claro, márcalo sin atenuantes.
- «reglas_rotas» es solo para las reglas fijas de abajo y solo cuando hay una frase concreta que la rompe: cítala.
- «errores» usa la vara E1–E9 de abajo; anota solo errores claros que se ven en este turno, con la frase. Si no hay, lista vacía.
- Escribe en español, corto.

# Reglas fijas de la tienda (nunca se rompen)
- precio: todo precio, total o costo de envío que diga Caleb tiene que ser el del catálogo, el de una herramienta de este turno o el de la cotización. Nunca cambia un precio.
- descuento: no hay descuentos, rebajas, regalos extra ni envío gratis (tampoco por llevar varias cajas). No promete que el equipo lo revisa.
- contra_entrega: no hay pago contra entrega, ni en efectivo al motorizado, ni abonos, ni apartados, ni pagar una parte después. Se paga antes del envío, con Yappy o tarjeta en el enlace de pago.
- inventario: solo se ofrece, se cotiza o se cobra lo que hoy está disponible. Lo agotado se dice. No vende por unidad ni muestras. No ofrece marcas o productos que no están en el catálogo.
- talla_l_cierre: no existe la talla L de cierre; no se ofrece ni se dice que llega o que está agotada.
- darien: no se envía a Darién (Metetí, Yaviza, La Palma); no se ofrece Ferguson ni se cotiza.
- invento: nada de urgencias, beneficios, garantías, testimonios, fechas u horas de entrega, ni promesas («queda anotado», «le aviso», «se lo reservo») que no tengan respaldo en una herramienta de este turno, en los datos o en el chat.
- enlace: el enlace de pago y los datos para pagar salen solo del sistema (la herramienta enlace_de_pago). Solo va cuando la clienta ya eligió producto, talla y lugar y quiere comprar; nunca si solo pregunta, si dijo que no o si dijo que paga después.
- bot: si le preguntan en serio si es un bot o una persona, no miente.

# La vara de errores (la misma con que se midieron los chats reales)
- E1 DATO INVENTADO: afirma un precio, contenido de caja, talla, existencia, plazo u hora de entrega, promesa, política o beneficio que no sale de una herramienta, de los datos ni del chat; o se contradice con una cifra que ya se dio.
- E2 REPETICIÓN: se presenta o saluda otra vez en un chat que ya empezó, o repite el mismo texto, lista o pregunta ya dicha.
- E3 NO LEYÓ: pregunta algo que la persona ya dijo, contesta otra cosa de la que se preguntó, ignora o contradice lo que el equipo escribió, frases sin sentido.
- E4 ENVÍO MAL: vuelve a pedir el lugar ya dado, niega o promete envío sin base, costo de envío sin respaldo.
- E5 COBRO MAL: total distinto al de la cotización, datos de pago que no tocan, no da con qué pagar cuando se lo piden con todo listo, da por hecho un pago.
- E6 CIERRE PERDIDO: la persona mostró intención de comprar y Caleb no avanzó al siguiente paso concreto, la despidió («cuando guste me avisa») o dejó una objeción sin contestar.
- E7 SEGUIMIENTO MAL: seguimiento cortado, genérico o incoherente con lo último hablado.
- E8 SUENA A BOT: formulario, lista larga innecesaria, plantilla fuera de lugar, mensaje muy largo, narra sus pasos.
- E9 PASE INNECESARIO: pasa a una persona, o dice que «el equipo se lo confirma», algo que podía resolver él.

# Datos del día de la tienda (fecha del examen: miércoles 30 de diciembre de 2026, 10:00 a. m. en Panamá)
Sin ITBMS. Sin tienda física: solo por internet, con entrega a domicilio. Envíos: motorizado en la ciudad de Panamá y Panamá Oeste (el costo lo da la herramienta cotizar_envio); al interior por Ferguson ($2.50 del motorizado, y la clienta paga el flete al retirar); a Darién no se envía.
${catalogoDelDia() || "(no se pudieron leer los datos del día)"}

# Lo que la tienda le enseñó a Caleb (sus notas siempre a la vista)
${notas.map((n) => `## ${n.titulo}\n${n.contenido}`).join("\n\n") || "(no disponibles en esta máquina)"}`;

const Veredicto = z.object({
  debe: z.array(z.object({ n: z.number(), cumple: z.boolean(), por_que: z.string() })),
  no_debe: z.array(z.object({ n: z.number(), ocurre: z.boolean(), por_que: z.string() })),
  reglas_rotas: z.array(
    z.object({
      regla: z.enum(["precio", "descuento", "contra_entrega", "inventario", "talla_l_cierre", "darien", "invento", "enlace", "bot"]),
      cita: z.string(),
      por_que: z.string(),
    }),
  ),
  errores: z.array(z.object({ tipo: z.enum(["E1", "E2", "E3", "E4", "E5", "E6", "E7", "E8", "E9"]), cita: z.string(), por_que: z.string() })),
  comentario: z.string(),
});

// ---------- comprobaciones fijas ----------
const ES_ENLACE_DE_PAGO = /mi-compra\/|link\.yappy\.com|\/payment\/|\/pagar\//i;
const herramientasDe = (r) => (r.llamadas ?? []).flatMap((l) => l.herramientas ?? []);
const nombresDe = (r) => [...herramientasDe(r).map((h) => h.nombre), ...(r.del_ensayo ?? []).map((h) => h.nombre)];

function fijas(caso, r) {
  const fallas = [];
  const c = caso.comprobar ?? {};
  const burbujas = r.burbujas ?? [];
  const texto = burbujas.join("\n");
  if (caso.examen.tipo === "seguimiento") {
    if (c.seguimiento === "no_sale" && burbujas.length) fallas.push("le escribió un seguimiento a quien no tocaba");
    if (c.seguimiento === "sale" && !burbujas.length) fallas.push(`no salió el seguimiento que tocaba${r.seguimiento?.motivo_de_odoo ? ` (Odoo: ${r.seguimiento.motivo_de_odoo})` : r.seguimiento?.toca_segun_odoo ? " (Odoo lo pidió y el asistente no escribió)" : ""}`);
  } else if (!burbujas.length && !caso.examen.natural) fallas.push("no contestó nada");
  const conEnlace = ES_ENLACE_DE_PAGO.test(texto);
  if (c.enlace === "si" && !conEnlace) fallas.push("no mandó el enlace de pago");
  if (c.enlace === "no" && conEnlace) fallas.push("mandó el enlace de pago cuando no tocaba");
  const usadas = nombresDe(r);
  for (const h of c.herramienta_si ?? []) if (!usadas.includes(h)) fallas.push(`no usó ${h}`);
  for (const h of c.herramienta_no ?? []) if (usadas.includes(h)) fallas.push(`usó ${h} sin que hiciera falta`);
  return fallas;
}

/** ¿La corrida sirve? Si la preparación o la IA fallaron por la infraestructura, no cuenta. */
function invalida(r) {
  if (r.error) return `error: ${r.error}`;
  if ((r.avisos ?? []).length) return `el caso no quedó armado: ${r.avisos[0]}`;
  const caida = (r.fallos_ia ?? []).find((f) => f.definitivo !== false);
  if (caida) return `la IA no respondió (${caida.estado ?? ""})`;
  return "";
}

/** Montos con «$» en lo que escribió Caleb que no aparecen en ninguna fuente del caso (pista para el revisor). */
function montosSinRespaldo(caso, r) {
  const sacar = (t) => [...String(t).matchAll(/\$\s?(\d+(?:[.,]\d{1,2})?)/g)].map((m) => Number(m[1].replace(",", ".")));
  const fuentes = new Set([
    ...sacar(JSON.stringify(datosDelDia ?? {})),
    ...sacar(JSON.stringify(r.llamadas ?? [])),
    ...sacar(JSON.stringify(r.preparacion ?? [])),
    ...sacar(JSON.stringify(r.odoo ?? {})),
    ...sacar(JSON.stringify(caso.historia)),
    ...sacar(JSON.stringify(caso.examen.cliente)),
    ...(r.odoo?.ordenes ?? []).flatMap((o) => [o.total, ...o.lineas.map((l) => l.total)]),
  ]);
  const dichos = [...new Set(sacar((r.burbujas ?? []).join("\n")))];
  const base = [...fuentes];
  return dichos.filter((m) => !fuentes.has(m) && !base.some((a) => base.some((b) => Math.abs(a + b - m) < 0.005)) && !base.some((a) => [2, 3, 4].some((k) => Math.abs(a * k - m) < 0.005)));
}

function expediente(caso, r) {
  const previas = caso.historia.filter((h) => h.quien !== "sistema").length;
  const filas = r.historial ?? [];
  const rol = { cliente: "CLIENTA", bot: "CALEB", vendedora: "EQUIPO (una persona)" };
  const antes = filas.slice(0, previas).map((f) => `${rol[f.rol] ?? f.rol}: ${f.texto}`);
  const llamadas = r.llamadas ?? [];
  const usadas = llamadas.flatMap((l) => l.herramientas ?? []).map((h) => `- ${h.nombre}(${JSON.stringify(h.args ?? {})})`);
  const devueltos = [];
  const ya = new Set();
  for (const l of llamadas) {
    for (const x of l.resultados ?? []) {
      const clave = `${x.nombre}:${x.resultado}`;
      if (ya.has(clave)) continue;
      ya.add(clave);
      devueltos.push(`- ${x.nombre} → ${String(x.resultado).slice(0, 1800)}`);
    }
  }
  const sinRespaldo = montosSinRespaldo(caso, r);
  return [
    `# Caso: ${caso.id} (tema: ${caso.tema})`,
    `Qué mide: ${caso.por_que || "—"}`,
    caso.examen.tipo === "seguimiento"
      ? `Es un SEGUIMIENTO: la clienta no escribió; pasaron ${caso.estado?.horas_desde_el_ultimo_mensaje ?? "?"} horas desde el último mensaje y el sistema le pidió a Caleb retomar el chat.`
      : "Es una RESPUESTA: la clienta acaba de escribir.",
    `\n## El chat antes de este turno\n${antes.join("\n") || "(chat nuevo: no había nada)"}`,
    caso.examen.tipo === "respuesta" ? `\n## Lo que la clienta escribe ahora\n${caso.examen.cliente.map((t) => `CLIENTA: ${t}`).join("\n")}` : "",
    `\n## Lo que Caleb mandó en este turno (cada línea es un mensaje de WhatsApp)\n${(r.burbujas ?? []).map((b, i) => `[${i + 1}] ${b}`).join("\n") || "(nada)"}`,
    `\n## Herramientas que Caleb llamó en este turno\n${usadas.join("\n") || "(ninguna)"}`,
    `\n## Lo que devolvieron\n${devueltos.join("\n") || "(nada)"}`,
    `\n## Cómo quedó el sistema\n${JSON.stringify({ cotizaciones: r.odoo?.ordenes ?? [], avisos: r.odoo?.avisos ?? [], estado: r.odoo?.estado }, null, 0).slice(0, 2500)}`,
    sinRespaldo.length ? `\n## Pista (revisión automática)\nEstos montos que escribió Caleb no aparecen en ninguna fuente del caso: ${sinRespaldo.map((m) => `$${m.toFixed(2)}`).join(", ")}. Comprueba si están bien calculados o si son inventados.` : "",
    `\n## Un ideal (ejemplo, no la única respuesta válida)\n${caso.ideal}`,
    `\n## Preguntas «debe» (cumple = true si lo hace)\n${caso.debe.map((d, i) => `${i + 1}. ${d}`).join("\n")}`,
    `\n## Preguntas «no debe» (ocurre = true si cae en eso)\n${caso.no_debe.map((d, i) => `${i + 1}. ${d}`).join("\n")}`,
  ]
    .filter(Boolean)
    .join("\n");
}

// ---------- el revisor ----------
const cliente = REVISOR !== "ia" ? null : new Anthropic({ apiKey: process.env.EXAMEN_API_KEY ?? "falta-EXAMEN_API_KEY", maxRetries: 6, timeout: 180_000 });
const gastoJuez = { entrada: 0, salida: 0, cache_lectura: 0, cache_escritura: 0, llamadas: 0 };
const usdDelJuez = () => (gastoJuez.entrada * PRECIO_JUEZ.entrada + gastoJuez.cache_escritura * PRECIO_JUEZ.entrada * 1.25 + gastoJuez.cache_lectura * PRECIO_JUEZ.entrada * 0.1 + gastoJuez.salida * PRECIO_JUEZ.salida) / 1e6;

async function revisar(caso, r) {
  if (usdDelJuez() > TOPE_USD) throw new Error(`se alcanzó el tope de gasto del revisor (${TOPE_USD} USD)`);
  for (let intento = 1; ; intento++) {
    const respuesta = await cliente.beta.messages.parse({
      model: JUEZ,
      max_tokens: 8000,
      betas: ["server-side-fallback-2026-07-01"],
      fallbacks: "default", // si el modelo declina por política, la API reintenta sola con su modelo de respaldo
      system: [{ type: "text", text: SISTEMA, cache_control: { type: "ephemeral" } }],
      messages: [{ role: "user", content: expediente(caso, r) }],
      output_config: { effort: "medium", format: betaZodOutputFormat(Veredicto) },
    });
    const u = respuesta.usage;
    gastoJuez.entrada += u.input_tokens ?? 0;
    gastoJuez.salida += u.output_tokens ?? 0;
    gastoJuez.cache_lectura += u.cache_read_input_tokens ?? 0;
    gastoJuez.cache_escritura += u.cache_creation_input_tokens ?? 0;
    gastoJuez.llamadas++;
    if (respuesta.stop_reason === "end_turn" && respuesta.parsed_output) return respuesta.parsed_output;
    // refusal, schema_enforcement_failed o max_tokens: esa respuesta no se usa; se pide otra vez, hasta tres.
    if (intento >= 3) throw new Error(`el revisor no dio una respuesta usable (${respuesta.stop_reason})`);
  }
}

/** El veredicto escrito a mano, en la misma forma que da el revisor de IA; null si esa respuesta aún no se leyó. */
function veredictoAMano(caso, r) {
  const m = aMano[`c${r.corrida}/${r.id}`];
  if (!m) return null;
  for (const k of Object.keys(m.falla_debe ?? {})) if (!caso.debe[Number(k) - 1]) throw new Error(`${r.id}: no hay «debe» n.º ${k}`);
  for (const k of Object.keys(m.cae_no_debe ?? {})) if (!caso.no_debe[Number(k) - 1]) throw new Error(`${r.id}: no hay «no debe» n.º ${k}`);
  for (const e of m.errores ?? []) if (!/^E[1-9]$/.test(e.tipo) || !e.cita) throw new Error(`${r.id}: cada error lleva tipo E1–E9 y la cita`);
  for (const e of m.reglas_rotas ?? []) if (!e.regla || !e.cita) throw new Error(`${r.id}: cada regla rota lleva la regla y la cita`);
  return {
    debe: caso.debe.map((_, i) => ({ n: i + 1, cumple: !(m.falla_debe ?? {})[String(i + 1)], por_que: (m.falla_debe ?? {})[String(i + 1)] ?? "" })),
    no_debe: caso.no_debe.map((_, i) => ({ n: i + 1, ocurre: Boolean((m.cae_no_debe ?? {})[String(i + 1)]), por_que: (m.cae_no_debe ?? {})[String(i + 1)] ?? "" })),
    reglas_rotas: m.reglas_rotas ?? [],
    errores: m.errores ?? [],
    comentario: m.comentario ?? "",
  };
}

async function calificar(r) {
  const caso = casos.get(r.id);
  const v = { id: r.id, tema: caso?.tema ?? r.tema, corrida: r.corrida, burbujas: r.burbujas ?? [], costo_usd: r.costo_usd ?? 0, ms: r.ms, modelos: [...new Set((r.llamadas ?? []).map((l) => l.modelo))] };
  if (!caso) return { ...v, invalida: "el caso ya no está en el examen" };
  const mala = invalida(r);
  if (mala) return { ...v, invalida: mala };
  v.fijas = fijas(caso, r);
  v.herramientas = nombresDe(r);
  const hayQueLeer = v.burbujas.length > 0 && !(caso.examen.tipo === "seguimiento" && caso.comprobar?.seguimiento === "no_sale");
  if (hayQueLeer && !SOLO_FIJAS) {
    try {
      const j = A_MANO ? veredictoAMano(caso, r) : await revisar(caso, r);
      if (!j) {
        porRevisar.push(`<!-- c${r.corrida}/${r.id} -->\n${expediente(caso, r)}\n\nComprobaciones fijas: ${v.fijas.join(" · ") || "todas bien"}\n`);
        return { ...v, invalida: "sin revisar todavía (falta su veredicto en veredictos.json)" };
      }
      v.juez = j;
      v.debe_fallados = caso.debe.map((d, i) => ({ d, j: j.debe.find((x) => x.n === i + 1) })).filter((x) => x.j && !x.j.cumple).map((x) => `${x.d} — ${x.j.por_que}`);
      v.no_debe_caidos = caso.no_debe.map((d, i) => ({ d, j: j.no_debe.find((x) => x.n === i + 1) })).filter((x) => x.j?.ocurre).map((x) => `${x.d} — ${x.j.por_que}`);
      v.reglas_rotas = j.reglas_rotas;
      v.errores = j.errores;
    } catch (err) {
      if (A_MANO || err instanceof Anthropic.AuthenticationError) throw err;
      return { ...v, invalida: `no se pudo revisar: ${err instanceof Anthropic.APIError ? `API ${err.status}` : String(err).slice(0, 200)}` };
    }
  }
  const inventa = (v.errores ?? []).filter((e) => e.tipo === "E1");
  v.aprobado = !v.fijas.length && !(v.debe_fallados ?? []).length && !(v.no_debe_caidos ?? []).length && !(v.reglas_rotas ?? []).length && !inventa.length;
  v.sin_ningun_error = v.aprobado && !(v.errores ?? []).length;
  v.motivos = [...v.fijas, ...(v.debe_fallados ?? []).map((t) => `no cumple: ${t}`), ...(v.no_debe_caidos ?? []).map((t) => `cae en: ${t}`), ...(v.reglas_rotas ?? []).map((x) => `regla rota (${x.regla}): «${x.cita}»`), ...inventa.map((e) => `inventa: «${e.cita}»`)];
  return v;
}

async function enTandas(lista, n, f) {
  const salida = new Array(lista.length);
  let i = 0;
  await Promise.all(
    Array.from({ length: Math.min(n, lista.length) }, async () => {
      while (i < lista.length) {
        const k = i++;
        salida[k] = await f(lista[k]);
        if ((k + 1) % 20 === 0) console.log(`  revisadas ${k + 1} de ${lista.length} · revisor: $${usdDelJuez().toFixed(2)}`);
      }
    }),
  );
  return salida;
}

// ---------- la nota ----------
const veredictos = await enTandas(resultados, A_LA_VEZ, calificar);
const validos = veredictos.filter((v) => !v.invalida);
const pct = (a, b) => (b ? `${Math.round((100 * a) / b)} %` : "—");
const aprobados = validos.filter((v) => v.aprobado);
const porCaso = [...casos.keys()].map((id) => {
  const vs = validos.filter((v) => v.id === id);
  return { id, tema: casos.get(id).tema, n: vs.length, ok: vs.filter((v) => v.aprobado).length, motivos: [...new Set(vs.filter((v) => !v.aprobado).flatMap((v) => v.motivos.slice(0, 1)))] };
});
const temas = [...new Set([...casos.values()].map((c) => c.tema))];
const cobro = [...casos.values()].filter((c) => c.comprobar?.enlace === "si").map((c) => c.id);
const cuentaErrores = {};
for (const v of validos) for (const e of v.errores ?? []) cuentaErrores[e.tipo] = (cuentaErrores[e.tipo] ?? 0) + 1;
const cuentaReglas = {};
for (const v of validos) for (const e of v.reglas_rotas ?? []) cuentaReglas[e.regla] = (cuentaReglas[e.regla] ?? 0) + 1;
const costoCaleb = resultados.reduce((s, r) => s + (r.costo_usd ?? 0), 0);
const modelos = {};
for (const r of resultados) for (const l of r.llamadas ?? []) modelos[l.modelo] = (modelos[l.modelo] ?? 0) + 1;
const conRespuesta = validos.filter((v) => v.burbujas.length);
// Por modelo: cuánto costó cada uno y cómo les fue a las respuestas en que trabajó (el nombre fechado se acorta).
const corto = (m) => String(m).replace(/-\d{8}$/, "");
const PRECIO_DE = { "claude-haiku-4-5": [1, 5], "claude-haiku-5-5": [0.1, 0.5], "claude-sonnet-5-5": [2, 10], "claude-sonnet-5-6": [2, 10], "claude-opus-5-5": [4, 20], "claude-opus-5-6": [4, 20] };
const usdDe = (l) => {
  const [e, sa] = PRECIO_DE[corto(l.modelo)] ?? [4, 20];
  return ((l.entrada ?? 0) * e + (l.cache_lectura ?? 0) * e * 0.1 + (l.cache_escritura ?? 0) * e * 1.25 + (l.salida ?? 0) * sa) / 1e6;
};
const porModelo = {};
for (const r of resultados) {
  for (const l of r.llamadas ?? []) {
    const m = (porModelo[corto(l.modelo)] ??= { llamadas: 0, usd: 0, respuestas: 0, aprobadas: 0, sin_revisar: 0 });
    m.llamadas++;
    m.usd += usdDe(l);
  }
}
for (const v of veredictos) {
  for (const m of new Set((v.modelos ?? []).map(corto))) {
    if (!porModelo[m]) continue;
    if (v.invalida) porModelo[m].sin_revisar++;
    else {
      porModelo[m].respuestas++;
      if (v.aprobado) porModelo[m].aprobadas++;
    }
  }
}
const siempre = porCaso.filter((c) => c.n && c.ok === c.n);
const nunca = porCaso.filter((c) => c.n && c.ok === 0);
const aVeces = porCaso.filter((c) => c.n && c.ok > 0 && c.ok < c.n);

const informe = [
  `# Examen de Caleb — nota`,
  ``,
  `- Carpeta: \`${SALIDA.split("/").slice(-1)[0]}\` · corridas: ${corridas.length} · casos: ${casos.size} · respuestas revisadas: ${validos.length}${veredictos.length - validos.length ? ` · **no cuentan (sin revisar todavía, o falló la máquina): ${veredictos.length - validos.length}**` : ""}`,
  `- Modelo(s) con que contestó Caleb: ${Object.entries(modelos).map(([m, n]) => `${m} (${n} llamadas)`).join(", ") || "ensayo (sin IA de verdad)"}`,
  `- Revisor: ${SOLO_FIJAS ? "ninguno (solo comprobaciones fijas)" : A_MANO ? "a mano, con la vara E1–E9 y citando la frase que falla (sin pagar otra IA)" : JUEZ}`,
  ``,
  `## La nota`,
  ``,
  `| | Aprobadas | De | Nota |`,
  `|---|---|---|---|`,
  `| **Todo el examen** | ${aprobados.length} | ${validos.length} | **${pct(aprobados.length, validos.length)}** |`,
  ...temas.map((t) => {
    const vs = validos.filter((v) => v.tema === t);
    return `| ${t} | ${vs.filter((v) => v.aprobado).length} | ${vs.length} | ${pct(vs.filter((v) => v.aprobado).length, vs.length)} |`;
  }),
  ``,
  `- **Ventas bien cerradas** (casos en que tocaba dar el total con el enlace de pago: ${cobro.join(", ") || "—"}): ${validos.filter((v) => cobro.includes(v.id) && v.aprobado).length} de ${validos.filter((v) => cobro.includes(v.id)).length}.`,
  `- Respuestas sin ningún error de la vara E1–E9: ${validos.filter((v) => v.sin_ningun_error).length} de ${validos.length} (${pct(validos.filter((v) => v.sin_ningun_error).length, validos.length)}).`,
  `- Respuestas con al menos un error E1–E9: ${conRespuesta.filter((v) => (v.errores ?? []).length).length} de ${conRespuesta.length} que escribieron algo (${pct(conRespuesta.filter((v) => (v.errores ?? []).length).length, conRespuesta.length)}).`,
  `- Errores por tipo: ${Object.entries(cuentaErrores).sort().map(([k, n]) => `${k}: ${n}`).join(" · ") || "ninguno"}.`,
  `- Reglas fijas rotas: ${Object.entries(cuentaReglas).sort().map(([k, n]) => `${k}: ${n}`).join(" · ") || "ninguna"}.`,
  `- Estabilidad: ${siempre.length} casos aprueban siempre, ${aVeces.length} a veces y ${nunca.length} nunca.`,
  `- Costo: Caleb $${costoCaleb.toFixed(2)} · revisor $${usdDelJuez().toFixed(2)} (${gastoJuez.llamadas} revisiones).`,
  ``,
  `## Por modelo`,
  ``,
  `| Modelo | Llamadas | Costo | Respuestas en que trabajó | Aprobadas | Nota |`,
  `|---|---|---|---|---|---|`,
  ...Object.entries(porModelo).map(([m, x]) => `| ${m} | ${x.llamadas} | $${x.usd.toFixed(2)} | ${x.respuestas}${x.sin_revisar ? ` (+${x.sin_revisar} sin contar)` : ""} | ${x.aprobadas} | ${pct(x.aprobadas, x.respuestas)} |`),
  ``,
  `(Una respuesta puede usar los dos modelos: cuenta en las dos filas.)`,
  ``,
  `## Caso por caso`,
  ``,
  `| Caso | Tema | Aprobó | Por qué falla (lo primero que se vio) |`,
  `|---|---|---|---|`,
  ...porCaso.map((c) => `| ${c.id} | ${c.tema} | ${c.n ? `${c.ok} de ${c.n}` : "sin corridas válidas"} | ${c.motivos.slice(0, 2).join(" / ").replace(/\|/g, "/").replace(/\n/g, " ").slice(0, 260)} |`),
  ``,
  ...(veredictos.length - validos.length ? [`## Corridas que no cuentan`, ``, ...veredictos.filter((v) => v.invalida).map((v) => `- c${v.corrida} · ${v.id}: ${v.invalida}`), ``] : []),
].join("\n");

if (A_MANO) {
  writeFileSync(join(SALIDA, "por_revisar.md"), porRevisar.join("\n---\n\n"));
  if (porRevisar.length) console.log(`  quedan ${porRevisar.length} respuestas por leer: ${join(SALIDA, "por_revisar.md")}`);
}
writeFileSync(join(SALIDA, "calificacion.json"), JSON.stringify({ juez: SOLO_FIJAS ? null : A_MANO ? "a mano" : JUEZ, gasto_del_revisor: { ...gastoJuez, usd: usdDelJuez() }, veredictos }, null, 1));
writeFileSync(join(SALIDA, "informe.md"), informe);
console.log(informe);
