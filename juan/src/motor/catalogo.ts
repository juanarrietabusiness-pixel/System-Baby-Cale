// Lo que las herramientas del catálogo dijeron de cada talla EN ESTE TURNO (incidente del 2026-12-15: el precio, la caja y la
// disponibilidad de una talla se mezclaban con los de otra). Lo anota `anotarConsulta` (motor/herramientas.ts) con lo que devuelve Odoo
// tal cual, antes de que lo vea el modelo; la guardia de salida lo recibe como `ContextoRevision.catalogo` (dcasa/tallas.ts).
//
//   · buscar_productos y ver_producto: cada producto con su nombre, su código y sus precios, y cada talla de `variantes` con su
//     precio, su precio normal en campaña, el del par, su disponibilidad (etiqueta) y su presentación. Un Odoo de antes trae `variantes`
//     solo en ver_producto (sin `opcion`: se toma del nombre, «Pañales Nateen De Cierre (XL)» → «XL»): funciona igual con eso.
//   · tallas_de_hoy (2026-12-17): lo mismo que buscar_productos, de TODOS los productos con tallas. El turno la pide antes de responder
//     (con 60 s de caché) para que la guardia sepa qué hay aunque el modelo no consulte nada: va debajo de lo de este turno (`encimaDe`).
//   · los kits (kits_vigentes, o «kits» en ver_producto): su precio vale con cualquier talla.
//   · cotizar, agregar_envio, enlace_de_pago… : sus totales (no las líneas) no son «el precio de otra talla».
//
// La memoria del catálogo (2026-12-17, conversaciones 420, 423 y 424): lo visto en un turno se guarda en la conversación (acotado y con
// vencimiento) para que la guardia lo use aunque el modelo no vuelva a consultar: «Velvee P a $33» salió porque ese turno no consultó
// nada y $33 estaba en un mensaje viejo del asistente (era el de la G). Lo que se vuelve a consultar reemplaza lo guardado.

import { extraerMontos } from "../dcasa/salvaguardas";
import { tallaDeLaOpcion, type CatalogoDelTurno, type ComboSugerido, type Etiqueta, type ProductoDelCatalogo, type TallaDelCatalogo } from "../dcasa/tallas";

const esObjeto = (v: unknown): v is Record<string, unknown> => !!v && typeof v === "object" && !Array.isArray(v);
const numero = (v: unknown): number | null => (typeof v === "number" && Number.isFinite(v) && v >= 0 ? v : null);
const texto = (v: unknown, max: number): string => (typeof v === "string" ? v.replace(/\s+/g, " ").trim().slice(0, max) : "");
const montos = (v: unknown): number[] => (typeof v === "string" ? extraerMontos(v).map((m) => m.valor) : []);
const sinRepetir = (xs: Iterable<number>): number[] => [...new Set(xs)];

export const HERRAMIENTAS_DEL_CATALOGO: ReadonlySet<string> = new Set(["buscar_productos", "ver_producto", "kits_vigentes", "tallas_de_hoy"]);
/** Las que devuelven una lista de fichas en `productos`. */
const CON_LISTA_DE_PRODUCTOS: ReadonlySet<string> = new Set(["buscar_productos", "tallas_de_hoy"]);
/** Las que calculan un total en Odoo: lo que dicen de dinero en sus campos de totales no es un precio de catálogo. */
export const HERRAMIENTAS_DE_CUENTAS: ReadonlySet<string> = new Set([
  "cotizar",
  "agregar_envio",
  "cotizar_envio",
  "envio_por_agencia",
  "enlace_de_pago",
  "datos_de_transferencia",
  "pagar_con_tarjeta",
  "anotar_fecha_de_pago",
]);
const CLAVES_DE_CUENTAS = /total|subtotal|itbms|envio|monto|abono|saldo|pagar/i;
const ETIQUETAS: readonly Etiqueta[] = ["disponible", "pocas", "agotado"];

/** «Pañales Nateen De Cierre (XL)» → «XL» (un Odoo de antes no manda `opcion`). */
export function opcionDelNombre(nombre: string): string {
  return /\(([^()]+)\)\s*$/.exec(nombre)?.[1]?.trim() ?? "";
}

/** El `combo_sugerido` de Odoo (o el ya guardado en la memoria, con `precioTexto`); sin nombre o sin precio, nada. */
function comboDe(v: unknown): ComboSugerido | null {
  if (!esObjeto(v)) return null;
  const nombre = texto(v.nombre, 160);
  const precioTexto = texto(v.precio_texto ?? v.precioTexto, 60);
  if (!nombre || !precioTexto) return null;
  return { nombre, codigo: texto(v.codigo, 40), precio: numero(v.precio) ?? montos(precioTexto)[0] ?? null, precioTexto };
}
/** La clave solo si hay combo (así una ficha sin combo queda igual que antes). */
const conCombo = <K extends string>(clave: K, c: ComboSugerido | null): Partial<Record<K, ComboSugerido>> => (c ? ({ [clave]: c } as Record<K, ComboSugerido>) : {});
const preciosDelCombo = (c: ComboSugerido | null | undefined): number[] => (c ? sinRepetir([...(c.precio !== null ? [c.precio] : []), ...montos(c.precioTexto)]) : []);

function tallaDe(v: unknown): TallaDelCatalogo | null {
  if (!esObjeto(v)) return null;
  // «L · 9–14 kg · 160 pañales» → «L» (la caja y el peso ya vienen en `presentacion`).
  const opcion = tallaDeLaOpcion(texto(v.opcion, 60) || opcionDelNombre(texto(v.nombre, 200)));
  if (!opcion) return null;
  const promo = esObjeto(v.promocion) ? v.promocion : null;
  const par = promo ? (numero(promo.precio_par) ?? montos(promo.precio_par_texto)[0] ?? null) : null;
  const normal = numero(v.precio_normal);
  return {
    opcion,
    precio: numero(v.precio),
    otros: sinRepetir([...(normal !== null ? [normal] : []), ...montos(v.precio_texto), ...(par !== null ? [par] : []), ...(promo ? montos(promo.texto) : [])]),
    par,
    disponibilidad: ETIQUETAS.includes(v.disponibilidad as Etiqueta) ? (v.disponibilidad as Etiqueta) : null,
    presentacion: texto(v.presentacion, 300) || null,
    precioTexto: texto(v.precio_texto, 60) || null,
    ...conCombo("combo", comboDe(v.combo_sugerido)),
  };
}

export class CatalogoVisto {
  private readonly productos = new Map<string, ProductoDelCatalogo>();
  private readonly kits = new Set<number>();
  private readonly cuentas = new Set<number>();
  private readonly totales = new Set<number>();
  private readonly abiertas: { numero: string; total: number }[] = [];
  /** Lo que solo vino de tallas_de_hoy (la lista de toda la tienda): vale para la guardia, pero no es «de lo que se habló». */
  private readonly soloDeHoy = new Set<string>();

  /** Lo que devolvió una herramienta (tal cual Odoo, antes de pasar al modelo). */
  anotar(herramienta: string, resultado: unknown): void {
    if (!esObjeto(resultado)) return;
    if (HERRAMIENTAS_DEL_CATALOGO.has(herramienta)) {
      const fichas =
        // `agotados` (solo tallas_de_hoy): los de una sola presentación que hoy no hay, para no ofrecerlos (2026-12-30).
        CON_LISTA_DE_PRODUCTOS.has(herramienta) ? [resultado.productos, resultado.agotados].flatMap((l) => (Array.isArray(l) ? (l as unknown[]) : [])) : herramienta === "ver_producto" ? [esObjeto(resultado.producto) ? resultado.producto : resultado] : [];
      for (const f of fichas) {
        if (!esObjeto(f)) continue;
        this.anotarFicha(f, herramienta === "tallas_de_hoy");
        this.anotarKits(f.kits);
      }
      this.anotarKits(resultado.kits);
    } else if (HERRAMIENTAS_DE_CUENTAS.has(herramienta)) {
      this.anotarCuentas(resultado);
      this.anotarTotales(resultado);
    }
  }

  /** El total de una cotización con el envío, o el que se paga. El de una cotización que todavía no lo lleva no es «el total». */
  private anotarTotales(r: Record<string, unknown>): void {
    const cotizacion = esObjeto(r.cotizacion) ? r.cotizacion : null;
    for (const de of [r, ...(cotizacion && cotizacion.envio ? [cotizacion] : [])]) {
      const n = numero(de.total);
      for (const v of [...(n !== null ? [n] : []), ...montos(de.total_texto)]) this.totales.add(v);
    }
    for (const c of Array.isArray(r.cotizaciones) ? r.cotizaciones : []) {
      if (!esObjeto(c) || !texto(c.numero, 40)) continue;
      for (const total of montos(c.total_texto)) this.abiertas.push({ numero: texto(c.numero, 40), total });
    }
  }

  private anotarFicha(f: Record<string, unknown>, deHoy = false): void {
    const nombre = texto(f.nombre, 160);
    if (!nombre) return;
    const codigo = texto(f.codigo, 40);
    const tallas = (Array.isArray(f.variantes) ? f.variantes : []).map(tallaDe).filter((t): t is TallaDelCatalogo => t !== null);
    const precio = numero(f.precio);
    const precios = [...(precio !== null ? [precio] : []), ...montos(f.precio_texto)];
    for (const t of tallas) precios.push(...(t.precio !== null ? [t.precio] : []), ...t.otros);
    const combo = esObjeto(f.combo) ? [...(numero(f.combo.precio) !== null ? [f.combo.precio as number] : []), ...montos(f.combo.precio_texto), ...montos(f.combo.texto)] : [];
    // Los productos «Combo» que llevan este producto (ver_producto de una parte, 2026-12-17): su precio vale dicho junto a esta talla
    // («la S también viene en el Combo Nube a $30»), igual que el combo de siempre. El combo visto por su cuenta trae sus tallas en «variantes».
    for (const c of Array.isArray(f.combos) ? f.combos : []) {
      if (!esObjeto(c)) continue;
      const precioDelCombo = numero(c.precio);
      combo.push(...(precioDelCombo !== null ? [precioDelCombo] : []), ...montos(c.precio_texto));
    }
    // El combo de cada talla (y el de un producto de una sola presentación): su precio también vale dicho junto a este producto.
    const comboSugerido = comboDe(f.combo_sugerido);
    for (const c of [comboSugerido, ...tallas.map((t) => t.combo)]) combo.push(...preciosDelCombo(c));
    const clave = claveDelProducto({ nombre, codigo });
    const antes = this.productos.get(clave);
    if (!deHoy) this.soloDeHoy.delete(clave);
    else if (!antes) this.soloDeHoy.add(clave);
    this.productos.set(clave, {
      nombre,
      codigo,
      precios: sinRepetir([...(antes?.precios ?? []), ...precios]),
      combo: sinRepetir([...(antes?.combo ?? []), ...combo]),
      // ver_producto (con tallas) y después buscar_productos de un Odoo de antes (sin ellas): se quedan las tallas.
      tallas: tallas.length > 0 ? tallas : (antes?.tallas ?? []),
      // Lo que trae la caja de un producto de una sola presentación (las toallitas).
      presentacion: texto(f.presentacion, 300) || antes?.presentacion || null,
      ...conCombo("comboSugerido", comboSugerido ?? (tallas.length === 0 ? antes?.comboSugerido : null) ?? null),
      // De una sola presentación, su disponibilidad es la del producto (con tallas, va en cada una).
      ...(tallas.length === 0 && f.disponibilidad === "agotado" ? { agotado: true } : {}),
    });
  }

  private anotarKits(kits: unknown): void {
    if (!Array.isArray(kits)) return;
    for (const k of kits) {
      if (!esObjeto(k)) continue;
      const precio = numero(k.precio);
      if (precio !== null) this.kits.add(precio);
      for (const m of montos(k.precio_texto)) this.kits.add(m);
    }
  }

  /** Los totales: solo los campos de totales (las líneas de una cotización son precios de catálogo y no se cuentan). */
  private anotarCuentas(valor: Record<string, unknown>, profundidad = 0): void {
    if (profundidad > 4) return;
    for (const [k, v] of Object.entries(valor)) {
      if (CLAVES_DE_CUENTAS.test(k)) {
        const n = numero(v);
        if (n !== null) this.cuentas.add(n);
        for (const m of montos(v)) this.cuentas.add(m);
      }
      if (esObjeto(v)) this.anotarCuentas(v, profundidad + 1);
    }
  }

  vista(): CatalogoDelTurno {
    return { productos: [...this.productos.values()], kits: [...this.kits], cuentas: [...this.cuentas], totales: [...this.totales], abiertas: [...this.abiertas] };
  }

  /**
   * Lo que se guarda en la memoria de la conversación: sin lo que solo dio tallas_de_hoy (si el modelo la llama, los doce productos de la
   * tienda llenarían la memoria y el seguimiento hablaría de productos que la clienta nunca preguntó).
   */
  vistaParaLaMemoria(): CatalogoDelTurno {
    const v = this.vista();
    return { ...v, productos: v.productos.filter((p) => !this.soloDeHoy.has(claveDelProducto(p))) };
  }
}

// ── La memoria del catálogo en la conversación ──────────────────────────────

/** El mismo producto en dos turnos: por su código (o su nombre, si no trae código). */
export const claveDelProducto = (p: Pick<ProductoDelCatalogo, "nombre" | "codigo">): string => (p.codigo || p.nombre).toUpperCase();

/** Lo más que se guarda: los productos más recientes, los kits y los totales de Odoo. */
export const MAX_PRODUCTOS_EN_MEMORIA = 12;
const MAX_KITS_EN_MEMORIA = 20;
const MAX_CUENTAS_EN_MEMORIA = 30;
/** Lo visto hace más de esto ya no respalda nada: un precio pudo cambiar (una campaña empieza o termina). */
export const MEMORIA_DEL_CATALOGO_MS = 72 * 3600_000;

export interface MemoriaDelCatalogo {
  productos: { p: ProductoDelCatalogo; t: number }[];
  kits: { v: number; t: number }[];
  cuentas: { v: number; t: number }[];
  /** Una memoria guardada antes del 2026-12-31 no los trae. */
  totales?: { v: number; t: number }[];
}

const MEMORIA_VACIA = (): MemoriaDelCatalogo => ({ productos: [], kits: [], cuentas: [], totales: [] });
const numeros = (v: unknown): number[] => (Array.isArray(v) ? v.filter((x): x is number => typeof x === "number" && Number.isFinite(x) && x >= 0) : []);
const instante = (v: unknown): number | null => (typeof v === "number" && Number.isFinite(v) && v > 0 ? v : null);

function tallaGuardada(v: unknown): TallaDelCatalogo | null {
  if (!esObjeto(v) || typeof v.opcion !== "string" || !v.opcion.trim()) return null;
  return {
    opcion: tallaDeLaOpcion(texto(v.opcion, 60)),
    precio: numero(v.precio),
    otros: numeros(v.otros),
    par: numero(v.par),
    disponibilidad: ETIQUETAS.includes(v.disponibilidad as Etiqueta) ? (v.disponibilidad as Etiqueta) : null,
    presentacion: texto(v.presentacion, 300) || null,
    precioTexto: texto(v.precioTexto, 60) || null,
    ...conCombo("combo", comboDe(v.combo)),
  };
}

function productoGuardado(v: unknown): ProductoDelCatalogo | null {
  if (!esObjeto(v) || typeof v.nombre !== "string" || !v.nombre.trim()) return null;
  return {
    nombre: texto(v.nombre, 160),
    codigo: texto(v.codigo, 40),
    precios: numeros(v.precios),
    combo: numeros(v.combo),
    tallas: (Array.isArray(v.tallas) ? v.tallas : []).map(tallaGuardada).filter((t): t is TallaDelCatalogo => t !== null),
    presentacion: texto(v.presentacion, 300) || null,
    ...conCombo("comboSugerido", comboDe(v.comboSugerido)),
  };
}

/**
 * La memoria guardada (JSON en el kv de la conversación) → lo vigente. Nunca lanza: algo roto o viejo, se descarta. `vigenciaMs` más larga
 * solo para saber DE QUÉ se habló (el seguimiento, que vuelve a pedirle a Odoo lo de hoy): lo viejo nunca respalda un precio.
 */
export function leerMemoriaDelCatalogo(json: string | null, ahora: number, vigenciaMs: number = MEMORIA_DEL_CATALOGO_MS): MemoriaDelCatalogo {
  if (!json) return MEMORIA_VACIA();
  let crudo: unknown;
  try {
    crudo = JSON.parse(json);
  } catch {
    return MEMORIA_VACIA();
  }
  if (!esObjeto(crudo)) return MEMORIA_VACIA();
  const vigente = (t: number | null): t is number => t !== null && ahora - t <= vigenciaMs && t <= ahora + 60_000;
  const productos: MemoriaDelCatalogo["productos"] = [];
  for (const x of Array.isArray(crudo.productos) ? crudo.productos : []) {
    if (!esObjeto(x)) continue;
    const t = instante(x.t);
    const p = productoGuardado(x.p);
    if (p && vigente(t)) productos.push({ p, t });
  }
  const valores = (lista: unknown) =>
    (Array.isArray(lista) ? lista : []).flatMap((x) => {
      if (!esObjeto(x)) return [];
      const t = instante(x.t);
      const v = numero(x.v);
      return v !== null && vigente(t) ? [{ v, t }] : [];
    });
  return { productos: productos.slice(-MAX_PRODUCTOS_EN_MEMORIA), kits: valores(crudo.kits).slice(-MAX_KITS_EN_MEMORIA), cuentas: valores(crudo.cuentas).slice(-MAX_CUENTAS_EN_MEMORIA), totales: valores(crudo.totales).slice(-MAX_CUENTAS_EN_MEMORIA) };
}

/** Suma lo de este turno a la memoria: lo que se volvió a consultar reemplaza lo guardado y queda como lo más reciente. */
export function guardarEnLaMemoria(memoria: MemoriaDelCatalogo, turno: CatalogoDelTurno, ahora: number): MemoriaDelCatalogo {
  const nuevas = new Set(turno.productos.map(claveDelProducto));
  const productos = [...memoria.productos.filter((x) => !nuevas.has(claveDelProducto(x.p))), ...turno.productos.map((p) => ({ p, t: ahora }))];
  const juntar = (antes: { v: number; t: number }[], ahoraVistos: readonly number[], max: number) => {
    const vistos = new Set(ahoraVistos);
    return [...antes.filter((x) => !vistos.has(x.v)), ...[...vistos].map((v) => ({ v, t: ahora }))].slice(-max);
  };
  return {
    productos: productos.slice(-MAX_PRODUCTOS_EN_MEMORIA),
    kits: juntar(memoria.kits, turno.kits, MAX_KITS_EN_MEMORIA),
    cuentas: juntar(memoria.cuentas, turno.cuentas, MAX_CUENTAS_EN_MEMORIA),
    totales: juntar(memoria.totales ?? [], turno.totales ?? [], MAX_CUENTAS_EN_MEMORIA),
  };
}

export const memoriaComoTexto = (m: MemoriaDelCatalogo): string => JSON.stringify(m);

/**
 * Lo que vale para la guardia en este turno: lo de este turno manda (un producto que se volvió a consultar no se mira con lo guardado) y
 * lo de la memoria completa lo demás.
 */
export function catalogoConMemoria(memoria: MemoriaDelCatalogo, turno: CatalogoDelTurno): CatalogoDelTurno {
  const nuevas = new Set(turno.productos.map(claveDelProducto));
  return {
    productos: [...memoria.productos.map((x) => x.p).filter((p) => !nuevas.has(claveDelProducto(p))), ...turno.productos],
    kits: sinRepetir([...memoria.kits.map((x) => x.v), ...turno.kits]),
    cuentas: sinRepetir([...memoria.cuentas.map((x) => x.v), ...turno.cuentas]),
    totales: sinRepetir([...(memoria.totales ?? []).map((x) => x.v), ...(turno.totales ?? [])]),
    abiertas: turno.abiertas ?? [],
  };
}

/**
 * `arriba` sobre `debajo`: un producto que está en los dos se mira solo con lo de arriba (lo más fresco o lo consultado en el turno).
 * Las tallas de hoy van debajo de lo que el modelo consultó en el turno y encima de la memoria.
 */
export function encimaDe(debajo: CatalogoDelTurno, arriba: CatalogoDelTurno): CatalogoDelTurno {
  const nuevas = new Set(arriba.productos.map(claveDelProducto));
  return {
    productos: [...debajo.productos.filter((p) => !nuevas.has(claveDelProducto(p))), ...arriba.productos],
    kits: sinRepetir([...debajo.kits, ...arriba.kits]),
    cuentas: sinRepetir([...debajo.cuentas, ...arriba.cuentas]),
    totales: sinRepetir([...(debajo.totales ?? []), ...(arriba.totales ?? [])]),
    abiertas: [...(debajo.abiertas ?? []), ...(arriba.abiertas ?? [])],
  };
}

/** «Pañales Nateen De Cierre talla RN» de cada talla agotada, y los de una sola presentación que hoy no hay (para la nota del turno). */
export function tallasAgotadas(c: CatalogoDelTurno): string[] {
  return c.productos.flatMap((p) => p.agotado ? [p.nombre] : p.tallas.filter((t) => t.disponibilidad === "agotado").map((t) => `${p.nombre} talla ${t.opcion}`));
}

/** Todos los precios del catálogo (de cada talla, el general, el del par, el combo y los kits): respaldan una cifra como cualquier herramienta. */
export function preciosDelCatalogo(c: CatalogoDelTurno): number[] {
  const salida: number[] = [...c.kits];
  for (const p of c.productos) {
    salida.push(...p.precios, ...p.combo);
    for (const t of p.tallas) salida.push(...(t.precio !== null ? [t.precio] : []), ...(t.par !== null ? [t.par] : []), ...t.otros);
  }
  return sinRepetir(salida);
}

const MAX_PRODUCTOS_EN_TEXTO = 8;

/**
 * El catálogo de la conversación en pocas líneas, para el prompt del seguimiento (que no tiene herramientas): cada producto con sus tallas
 * y lo que trae cada caja, tal cual la ficha. SIN precios: el seguimiento no los menciona. Vacío si no hay nada.
 */
export function catalogoEnTexto(c: CatalogoDelTurno): string {
  return c.productos
    .slice(-MAX_PRODUCTOS_EN_TEXTO)
    .map((p) => {
      const tallas = p.tallas.map((t) => `talla ${t.opcion}${t.presentacion ? `: ${t.presentacion}` : ""}${t.disponibilidad === "agotado" ? " (agotada)" : ""}`);
      const detalle = tallas.length ? tallas.join("; ") : (p.presentacion ?? "");
      return `- ${p.nombre}${p.agotado ? " (agotado)" : ""}${detalle ? `: ${detalle}` : ""}`;
    })
    .join("\n");
}
