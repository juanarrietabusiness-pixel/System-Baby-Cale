// Examen de Caleb, ronda 2 (2027-01-02): la clienta pide un producto en una talla que ese producto no tiene («pañales de cierre talla
// L»). El modelo le inventaba a esa talla un rango de peso («es para bebés de 8 a 19 lb») o decía que «no le queda». Ahora el código lo
// ve en lo que ella escribió y se lo avisa al modelo antes de que conteste, junto a su mensaje.
import { describe, expect, it } from "vitest";
import { tallaPedidaQueNoTiene } from "../../src/dcasa/salvaguardas";
import type { CatalogoDelTurno } from "../../src/dcasa/tallas";

const talla = (opcion: string, precio: number, presentacion: string, disponibilidad: "disponible" | "agotado" = "disponible") => ({
  opcion,
  precio,
  otros: [],
  par: null,
  disponibilidad,
  presentacion,
  precioTexto: "$" + precio.toFixed(2),
});
const CIERRE = {
  nombre: "Pañales Nube de Cierre",
  codigo: "NUBE-C",
  precios: [50],
  combo: [],
  tallas: [talla("RN", 50, "caja de 160 (4–11 lb / 2–5 kg)"), talla("S", 50, "caja de 160 (6–13 lb / 3–6 kg)"), talla("M", 50, "caja de 160 (8–19 lb / 4–9 kg)", "agotado"), talla("XL", 45, "caja de 112 (26–55 lb / 12–25 kg)")],
};
const PANTS = {
  nombre: "Pañales Nube Pants",
  codigo: "NUBE-P",
  precios: [55],
  combo: [],
  tallas: [talla("L", 55, "caja de 160 (19–31 lb / 9–14 kg)"), talla("XL", 55, "caja de 160 (26–37.5 lb / 12–17 kg)")],
};
const CATALOGO = { productos: [CIERRE, PANTS], kits: [], cuentas: [] } as unknown as CatalogoDelTurno;
const aviso = (t: string) => tallaPedidaQueNoTiene(t, CATALOGO, "Tienda de Prueba");

describe("tallaPedidaQueNoTiene", () => {
  it("avisa cuando pide un producto en una talla que ese producto no tiene", () => {
    for (const t of ["Hola, quiero pañales de cierre talla L. Mi bebé pesa 22 libras.", "Quiero Nube de cierre talla L", "quiero los pants talla M", "¿No tienen los de cierre en L?"]) {
      const a = aviso(t);
      expect(a, t).toHaveLength(1);
      expect(a[0], t).toMatch(/no viene en talla (?:L|M): Pañales Nube (?:de Cierre|Pants) viene en las tallas /);
    }
    expect(aviso("Hola, quiero pañales de cierre talla L. Mi bebé pesa 22 libras.")[0]).toBe("Pañales Nube de Cierre no viene en talla L: Pañales Nube de Cierre viene en las tallas RN, S, M y XL.");
  });

  it("no avisa si la talla sí es de ese producto, ni si no nombra el producto", () => {
    for (const t of ["Quiero la caja de cierre talla S", "quiero los pants talla L", "¿tienen pañales talla L?", "¿tienen los Nube en talla L?", "hola, buenas", ""]) expect(aviso(t), t).toEqual([]);
  });
});
