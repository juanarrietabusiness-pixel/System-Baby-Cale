// La lista del primer mensaje (falla 7, 2026-12-30): a quien saluda o pide información sin decir qué busca se le nombra siempre lo mismo,
// cada cosa con lo que trae y su precio.
//
// La nota del conocimiento que lo pide llegaba al modelo como «datos, no órdenes» y chocaba con «de 2 a 4 líneas, nada de listas largas»:
// unas veces salía entera y otras no. Aquí la lista se arma con los precios de hoy (tallas_de_hoy) y, si la respuesta no la trae completa,
// sale la armada. QUÉ va en ella lo sigue mandando la nota del dueño: lo que nombra y lo que pide callar («nada de …») se lee de ahí; si la
// cambia, cambia la lista, y si no hay nota (o no se le reconocen dos cosas o más), todo queda como antes. Ningún producto va en el código.

import type { EntradaDeConocimiento } from "../config";
import { nombreLegible } from "./combo-sugerido";
import { esCombo } from "./familia";
import { analizar, extraerMontos, type ContextoRevision } from "./salvaguardas";
import { cantidadesDeUnidades, palabrasDistintivas, productosMencionados, type CatalogoDelTurno, type ProductoDelCatalogo } from "./tallas";
import { normalizar, oraciones, sinAcentos } from "./texto";

/** La nota habla del primer mensaje o de quien no dice qué producto busca. */
const ES_DEL_PRIMER_MENSAJE =
  /primer mensaje|primera vez|al saludar|saludo|(?:sin (?:decir|nombrar|mencionar)|no (?:ha dicho|dijo|dice|nombra|menciona))\s+(?:el |un |ningun |que )?(?:producto|busca|quiere)|informacion general/;
const CALLAR = /(?<![\p{L}])(?:nada de|(?:no|nunca) (?:se |le )?(?:nombr|mencion|ofre[cz]|di[gc]|habl|incluy)\p{L}*|sin (?:nombrar|mencionar|ofrecer)|excepto|salvo)(?![\p{L}])/u;
/** «Velvee y el fular se mencionan solo si preguntan»: toda la oración es de lo que no va en el primer mensaje. */
const SOLO_SI_PREGUNTA = /\b(?:solo|solamente|unicamente)\s+(?:si|cuando)\b/;
/** «sin decir el producto», «no dice qué busca»: describe a quien escribe, no lo que hay que callar. */
const DE_QUIEN_ESCRIBE = /(?:sin (?:decir|nombrar|mencionar)|no (?:ha dicho|dijo|dice|nombra|menciona))\s+(?:el |un |ningun |que )?(?:producto|busca|quiere)/g;

const MAX_RENGLONES = 8;

export interface RenglonDelPrimero {
  producto: ProductoDelCatalogo;
  texto: string;
  /** Los precios que tienen que verse (el menor y el mayor si varía por talla). */
  precios: number[];
}

const dinero = (v: number) => `$${v.toFixed(2)}`;
const hayHoy = (p: ProductoDelCatalogo) => !p.agotado && (p.tallas.length === 0 || p.tallas.some((t) => t.disponibilidad !== "agotado"));
const tienePromo = (p: ProductoDelCatalogo) => p.tallas.length === 0 && !!p.comboSugerido && /^\s*promo/i.test(p.comboSugerido.nombre);

/** Lo que pide nombrar un pedazo de la nota: productos por su nombre, «los combos» o «la promo de…». */
function deLaNota(pedazo: string, catalogo: CatalogoDelTurno, marca?: string): ProductoDelCatalogo[] {
  const bajo = normalizar(pedazo);
  const mencionados = productosMencionados(pedazo, catalogo, marca);
  if (/\bcombos\b/.test(bajo)) return catalogo.productos.filter((p) => esCombo(p) && !/^\s*promo/i.test(p.nombre));
  if (/\bpromo(?:cion(?:es)?|s)?\b/.test(bajo)) {
    const conPromo = catalogo.productos.filter(tienePromo);
    const suyos = conPromo.filter((p) => mencionados.includes(p));
    return suyos.length > 0 ? suyos : conPromo;
  }
  if (mencionados.length > 0) return mencionados;
  // «… de cierre y Pants»: una sola palabra suya, si es de un único producto que no es combo.
  const palabras = bajo.split(" ");
  const conEsa = catalogo.productos.filter((p) => !esCombo(p) && palabrasDistintivas(p).some((x) => x.length >= 4 && palabras.includes(x)));
  return conEsa.length === 1 ? conEsa : [];
}

/** Los productos que la nota del dueño pide nombrar en el primer mensaje, en su orden y sin los agotados. */
export function productosDelPrimerMensaje(conocimiento: readonly EntradaDeConocimiento[], catalogo: CatalogoDelTurno, marca?: string): ProductoDelCatalogo[] {
  let mejor: ProductoDelCatalogo[] = [];
  for (const e of conocimiento) {
    if (!ES_DEL_PRIMER_MENSAJE.test(sinAcentos(`${e.titulo}\n${e.contenido}`).toLowerCase())) continue;
    const si = new Set<ProductoDelCatalogo>();
    const no = new Set<ProductoDelCatalogo>();
    for (const frase of e.contenido.split(/[.;\n]+(?!\d)/)) {
      let callar = SOLO_SI_PREGUNTA.test(sinAcentos(frase).toLowerCase());
      for (const pedazo of frase.split(/,(?!\d)|:|(?<![\p{L}])[yo](?![\p{L}])/iu)) {
        if (CALLAR.test(sinAcentos(pedazo).toLowerCase().replace(DE_QUIEN_ESCRIBE, " "))) callar = true;
        for (const p of deLaNota(pedazo, catalogo, marca)) (callar ? no : si).add(p);
      }
    }
    const lista = [...si].filter((p) => !no.has(p) && hayHoy(p));
    if (lista.length > mejor.length) mejor = lista;
  }
  return mejor.length >= 2 ? mejor.slice(0, MAX_RENGLONES) : [];
}

const entre = (l: readonly number[]) => [Math.min(...l), Math.max(...l)] as const;

/** «caja de 112 a 160 pañales» (de las tallas que hay) y, en un combo, lo demás que trae si es igual en todas. */
function loQueTrae(p: ProductoDelCatalogo): string {
  const partes = p.tallas.filter((t) => t.disponibilidad !== "agotado").map((t) => (t.presentacion ?? "").split(/\s\+\s(?!de\s|\d)/));
  const cajas = partes.map((x) => cantidadesDeUnidades(x[0])[0]?.valor);
  if (cajas.length === 0 || cajas.some((x) => x === undefined)) return "";
  const [min, max] = entre(cajas as number[]);
  const caja = `caja de ${min === max ? min : `${min} a ${max}`} pañales`;
  const resto = [...new Set(partes.map((x) => cantidadesDeUnidades(x[1] ?? "")[0]?.valor))];
  const toallitas = partes.every((x) => /toallit|wipe/i.test(x[1] ?? "")) && resto.length === 1 && resto[0] !== undefined;
  return toallitas ? `${caja} y ${resto[0]} toallitas` : caja;
}

function renglon(p: ProductoDelCatalogo): RenglonDelPrimero | null {
  const nombre = nombreLegible(p.nombre).replace(/[.!?:]+$/, "");
  if (p.tallas.length === 0) {
    if (p.precios.length === 0) return null;
    const solo = Math.min(...p.precios);
    const trae = p.presentacion ? `${p.presentacion.replace(/[<>«»]/g, "").slice(0, 80)}, ` : "";
    const promo = tienePromo(p) ? p.comboSugerido! : null;
    if (promo && promo.precio !== null) return { producto: p, precios: [promo.precio], texto: `• ${nombreLegible(promo.nombre)}: a ${promo.precioTexto} (la caja sola: ${trae}a ${dinero(solo)})` };
    return { producto: p, precios: [solo], texto: `• ${nombre}: ${trae}a ${dinero(solo)}` };
  }
  const precios = p.tallas.filter((t) => t.disponibilidad !== "agotado").flatMap((t) => (t.precio !== null ? [t.precio] : []));
  if (precios.length === 0) return null;
  const [min, max] = entre(precios);
  const texto = (v: number) => p.tallas.find((t) => t.precio === v && t.disponibilidad !== "agotado")?.precioTexto?.trim() || dinero(v);
  const trae = /pañal|panal/i.test(p.nombre) || esCombo(p) ? loQueTrae(p) : "";
  return {
    producto: p,
    precios: min === max ? [min] : [min, max],
    texto: `• ${nombre}: ${trae ? `${trae}, ` : ""}${min === max ? `a ${texto(min)}` : `de ${texto(min)} a ${texto(max)} según la talla`}`,
  };
}

export function renglonesDelPrimerMensaje(productos: readonly ProductoDelCatalogo[]): RenglonDelPrimero[] {
  return productos.map(renglon).filter((r): r is RenglonDelPrimero => r !== null);
}

/** Las palabras de un saludo o de un «quiero información» que no dice qué busca. Con cualquier otra, la clienta pregunta algo suyo. */
const GENERALES = new Set(
  (
    "hola ola holaa buenas buenos buen dia dias tarde tardes noche noches saludos que tal como esta estan muy me mi le les por favor porfa puede " +
    "pueden puedes podria podrian dar da dan enviar envia mandar manda regalar regala mas toda informacion info infor sobre acerca de del la las los el lo su sus " +
    "producto productos pañal pañales panal panales precio precios costo costos lista catalogo oferta ofertas tienen tiene venden vende hay ofrecen cuanto " +
    "cuesta cuestan cual cuales son es quiero quisiera deseo desea necesito busco estoy interesado interesada interesa en obtener saber conocer ver un una y para " +
    "bebe bebes gracias señor señora amigo amiga aqui esto disponible disponibles"
  )
    .split(" ")
    .map(normalizar),
);
const MAX_PALABRAS = 25;

/** ¿El mensaje solo saluda o pide información en general, sin nombrar un producto ni preguntar otra cosa? */
export function esSaludoGeneral(texto: string): boolean {
  const palabras = normalizar(texto).split(" ").filter(Boolean);
  return palabras.length > 0 && palabras.length <= MAX_PALABRAS && palabras.every((p) => GENERALES.has(p));
}

const PREGUNTA = "¿Cuál le interesa?";

/** El bloque del turno: la lista tal cual tiene que salir. */
export function notaDelPrimerMensaje(renglones: readonly RenglonDelPrimero[]): string {
  return (
    "La clienta escribe por primera vez y no dijo qué producto busca. Salúdala en una línea corta y copia estos renglones completos, tal cual " +
    `(aquí no aplica el tope de líneas), sin nombrar otros productos ni pedir talla o peso; termina con «${PREGUNTA}».\n${renglones.map((r) => r.texto).join("\n")}`
  );
}

/** El mismo producto aunque el modelo lo haya vuelto a consultar en el turno (es otro objeto). */
const clave = (p: ProductoDelCatalogo) => `${p.codigo}|${normalizar(p.nombre)}`;
const casi = (a: number, b: number) => Math.abs(a - b) < 0.005;

/** ¿La respuesta trae cada cosa de la lista con su precio, y nada de lo que no va? */
export function traeLaLista(texto: string, renglones: readonly RenglonDelPrimero[], catalogo: CatalogoDelTurno, marca?: string): boolean {
  const lineas = oraciones(texto).map((o) => ({ de: productosMencionados(o, catalogo, marca).map(clave), montos: extraerMontos(o).map((m) => m.valor), bajo: normalizar(o) }));
  const completa = renglones.every((r) => {
    const promo = tienePromo(r.producto) ? normalizar(r.producto.comboSugerido!.nombre) : "";
    const suyas = lineas.filter((l) => l.de.includes(clave(r.producto)) || (promo !== "" && l.bajo.includes(promo)));
    return r.precios.every((x) => suyas.some((l) => l.montos.some((m) => casi(m, x))));
  });
  const van = new Set(renglones.map((r) => clave(r.producto)));
  // Un combo nombra también sus partes: eso no es nombrar otro producto.
  const deMas = lineas.some((l) => !l.de.some((p) => van.has(p)) && l.de.length > 0);
  return completa && !deMas;
}

const SALUDO = /(?<![\p{L}])(?:hola|buen[oa]s?|gracias|bienvenid[oa]|con (?:mucho )?gusto|claro|encantad[oa])(?![\p{L}])/iu;

/** La respuesta del primer mensaje: la del modelo si trae la lista; si no, su saludo (si lo hay) y la lista armada con los precios de hoy. */
export function conLaListaDelPrimerMensaje(texto: string, renglones: readonly RenglonDelPrimero[], ctx: ContextoRevision): string {
  const catalogo = ctx.catalogo;
  if (!catalogo || traeLaLista(texto, renglones, catalogo, ctx.marca)) return texto;
  const buenos = renglones.filter((r) => analizar(r.texto, ctx).graves.length === 0);
  if (buenos.length < 2) return texto;
  const primera = oraciones(texto)[0] ?? "";
  const sirve = SALUDO.test(primera) && primera.length <= 120 && !/[¿?]|^\s*[•*-]/.test(primera) && extraerMontos(primera).length === 0 && productosMencionados(primera, catalogo, ctx.marca).length === 0;
  return `${sirve ? primera.replace(/[:,]\s*$/, ".") : "Con gusto le cuento lo que tenemos."}\n${buenos.map((r) => r.texto).join("\n")}\n${PREGUNTA}`;
}
