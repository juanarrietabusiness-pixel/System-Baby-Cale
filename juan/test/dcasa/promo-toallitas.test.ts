/**
 * La promo de las toallitas que la guardia borraba (conversaciones 561 y 565, 2026-12-22, pedido del dueño: «¿Por qué no estás ofreciendo
 * la promo de wipes?»). La caja trae 960 y la promo, con su paquete de regalo, 1,040: esa cantidad sale del nombre de la promo en Odoo y
 * del conocimiento, y «1,040» es mil cuarenta, no 1.04. Nombres y cifras de prueba.
 */
import { describe, expect, it } from "vitest";
import { conElComboDeLaTalla } from "../../src/dcasa/combo-sugerido";
import { cifrasDelConocimiento } from "../../src/dcasa/conocimiento-fijo";
import { analizar, repararConElCatalogo, type ContextoRevision } from "../../src/dcasa/salvaguardas";
import { cifrasDeLaPresentacion, type CatalogoDelTurno, type ProductoDelCatalogo } from "../../src/dcasa/tallas";

const PROMO = { nombre: "PROMO TOALLITAS NUBE 1,040", codigo: "", precio: 38, precioTexto: "$38.00" };
const TOALLITAS: ProductoDelCatalogo = {
  nombre: "Toallitas Zumo Agua",
  codigo: "TOALLA-PRUEBA",
  precios: [42],
  combo: [38],
  tallas: [],
  presentacion: "caja de 960 toallitas (12 paquetes de 80)",
  comboSugerido: PROMO,
};
const CATALOGO: CatalogoDelTurno = { productos: [TOALLITAS], kits: [], cuentas: [] };
const ctx = (numeros: number[] = []): ContextoRevision => ({
  preciosProducto: new Set(),
  cifrasConocidas: new Set([42, 38]),
  numerosEnTexto: new Set(numeros),
  cifrasDeProducto: new Set([42, 38]),
  catalogo: CATALOGO,
});

const BORRADOR = [
  "Tenemos Toallitas Zumo Agua:",
  "• *Caja de 960 toallitas* a $42",
  "• *Promoción por tiempo limitado*: 1,040 toallitas por $38 (la caja más un paquete de regalo)",
  "¿Le preparo la promoción?",
].join("\n");

describe("la promo de las toallitas pasa la guardia", () => {
  it("las 1,040 toallitas de la promo no son una cantidad inventada: salen del nombre de la promo en Odoo", () => {
    const a = analizar(BORRADOR, ctx());
    expect(a.graves.map((g) => g.tipo)).not.toContain("cantidad_inventada");
    expect(repararConElCatalogo(a.limpio, ctx())).toContain("1,040 toallitas por $38");
  });

  it("una cantidad que no está en ningún lado se sigue frenando", () => {
    const a = analizar("La caja de Toallitas Zumo Agua trae 1,200 toallitas por $42.", ctx());
    expect(a.graves.map((g) => g.tipo)).toContain("cantidad_inventada");
  });

  it("«1,040» del conocimiento es 1040 (antes 1.04)", () => {
    const c = cifrasDelConocimiento([{ id: 1, titulo: "Promo", contenido: "1,040 toallitas por $38 (la caja de 960 más 1 paquete de 80)" }]);
    expect(c.numeros).toContain(1040);
    expect(c.numeros).toContain(960);
    expect(cifrasDeLaPresentacion("PROMO TOALLITAS NUBE 1,040")).toContain(1040);
    expect(cifrasDeLaPresentacion("caja de 7.5 kg")).not.toContain(75);
  });
});

describe("la línea de la promo se suma aunque diga «promoción»", () => {
  it("«¿Le preparo la promoción?» sin la promo dicha: se suma la línea con el precio de Odoo", () => {
    const t = "Las Toallitas Zumo Agua están a $42.00 la caja. ¿Le preparo la promoción?";
    expect(conElComboDeLaTalla(t, CATALOGO, [])).toBe(
      "Las Toallitas Zumo Agua están a $42.00 la caja. También lo tenemos en la Promo Toallitas Nube 1,040, a $38.00. ¿Le preparo la promoción?",
    );
  });

  it("si ya dio la promo con su precio, no se repite", () => {
    const t = "Las Toallitas Zumo Agua están a $42.00 la caja, y en promoción 1,040 toallitas por $38.00.";
    expect(conElComboDeLaTalla(t, CATALOGO, [])).toBe(t);
  });
});
