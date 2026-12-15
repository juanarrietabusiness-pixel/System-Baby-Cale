// Lo que las herramientas del catálogo dijeron de cada talla EN ESTE TURNO (incidente del 2026-12-15: el precio, la caja y la
// disponibilidad de una talla se mezclaban con los de otra). Lo anota `anotarConsulta` (motor/herramientas.ts) con lo que devuelve Odoo
// tal cual, antes de que lo vea el modelo; la guardia de salida lo recibe como `ContextoRevision.catalogo` (dcasa/tallas.ts).
//
//   · buscar_productos y ver_producto: cada producto con su nombre, su código y sus precios, y cada talla de `variantes` con su
//     precio, su precio normal en campaña, el del par, su disponibilidad (etiqueta) y su presentación. Un Odoo de antes trae `variantes`
//     solo en ver_producto (sin `opcion`: se toma del nombre, «Pañales Nateen De Cierre (XL)» → «XL»): funciona igual con eso.
//   · los kits (kits_vigentes, o «kits» en ver_producto): su precio vale con cualquier talla.
//   · cotizar, agregar_envio, enlace_de_pago… : sus totales (no las líneas) no son «el precio de otra talla».

import { extraerMontos } from "../dcasa/salvaguardas";
import type { CatalogoDelTurno, Etiqueta, ProductoDelCatalogo, TallaDelCatalogo } from "../dcasa/tallas";

const esObjeto = (v: unknown): v is Record<string, unknown> => !!v && typeof v === "object" && !Array.isArray(v);
const numero = (v: unknown): number | null => (typeof v === "number" && Number.isFinite(v) && v >= 0 ? v : null);
const texto = (v: unknown, max: number): string => (typeof v === "string" ? v.replace(/\s+/g, " ").trim().slice(0, max) : "");
const montos = (v: unknown): number[] => (typeof v === "string" ? extraerMontos(v).map((m) => m.valor) : []);
const sinRepetir = (xs: Iterable<number>): number[] => [...new Set(xs)];

export const HERRAMIENTAS_DEL_CATALOGO: ReadonlySet<string> = new Set(["buscar_productos", "ver_producto", "kits_vigentes"]);
/** Las que calculan un total en Odoo: lo que dicen de dinero en sus campos de totales no es un precio de catálogo. */
export const HERRAMIENTAS_DE_CUENTAS: ReadonlySet<string> = new Set([
  "cotizar",
  "agregar_envio",
  "cotizar_envio",
  "envio_por_agencia",
  "enlace_de_pago",
  "datos_de_transferencia",
  "pagar_con_tarjeta",
]);
const CLAVES_DE_CUENTAS = /total|subtotal|itbms|envio|monto|abono|saldo|pagar/i;
const ETIQUETAS: readonly Etiqueta[] = ["disponible", "pocas", "agotado"];

/** «Pañales Nateen De Cierre (XL)» → «XL» (un Odoo de antes no manda `opcion`). */
export function opcionDelNombre(nombre: string): string {
  return /\(([^()]+)\)\s*$/.exec(nombre)?.[1]?.trim() ?? "";
}

function tallaDe(v: unknown): TallaDelCatalogo | null {
  if (!esObjeto(v)) return null;
  const opcion = texto(v.opcion, 60) || opcionDelNombre(texto(v.nombre, 200));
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
  };
}

export class CatalogoVisto {
  private readonly productos = new Map<string, ProductoDelCatalogo>();
  private readonly kits = new Set<number>();
  private readonly cuentas = new Set<number>();

  /** Lo que devolvió una herramienta (tal cual Odoo, antes de pasar al modelo). */
  anotar(herramienta: string, resultado: unknown): void {
    if (!esObjeto(resultado)) return;
    if (HERRAMIENTAS_DEL_CATALOGO.has(herramienta)) {
      const fichas =
        herramienta === "buscar_productos" ? (Array.isArray(resultado.productos) ? resultado.productos : []) : herramienta === "ver_producto" ? [esObjeto(resultado.producto) ? resultado.producto : resultado] : [];
      for (const f of fichas) {
        if (!esObjeto(f)) continue;
        this.anotarFicha(f);
        this.anotarKits(f.kits);
      }
      this.anotarKits(resultado.kits);
    } else if (HERRAMIENTAS_DE_CUENTAS.has(herramienta)) {
      this.anotarCuentas(resultado);
    }
  }

  private anotarFicha(f: Record<string, unknown>): void {
    const nombre = texto(f.nombre, 160);
    if (!nombre) return;
    const codigo = texto(f.codigo, 40);
    const tallas = (Array.isArray(f.variantes) ? f.variantes : []).map(tallaDe).filter((t): t is TallaDelCatalogo => t !== null);
    const precio = numero(f.precio);
    const precios = [...(precio !== null ? [precio] : []), ...montos(f.precio_texto)];
    for (const t of tallas) precios.push(...(t.precio !== null ? [t.precio] : []), ...t.otros);
    const combo = esObjeto(f.combo) ? [...(numero(f.combo.precio) !== null ? [f.combo.precio as number] : []), ...montos(f.combo.precio_texto), ...montos(f.combo.texto)] : [];
    const clave = (codigo || nombre).toUpperCase();
    const antes = this.productos.get(clave);
    this.productos.set(clave, {
      nombre,
      codigo,
      precios: sinRepetir([...(antes?.precios ?? []), ...precios]),
      combo: sinRepetir([...(antes?.combo ?? []), ...combo]),
      // ver_producto (con tallas) y después buscar_productos de un Odoo de antes (sin ellas): se quedan las tallas.
      tallas: tallas.length > 0 ? tallas : (antes?.tallas ?? []),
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
    return { productos: [...this.productos.values()], kits: [...this.kits], cuentas: [...this.cuentas] };
  }
}
