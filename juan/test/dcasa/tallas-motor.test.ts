/**
 * El incidente del 2026-12-15 de punta a punta por el motor de Caleb: lo que devuelve buscar_productos (o ver_producto) llega a la
 * guardia de salida y una respuesta con el precio o la caja de otra talla NO sale. Productos y cifras de PRUEBA.
 */
import { describe, expect, it } from "vitest";
import { crearMundo } from "../helpers/mundo";

const ZETA = {
  codigo: "ZZ-PAN",
  nombre: "Pañales Zeta de Prueba",
  precio: 10.7,
  precio_texto: "desde $10.70",
  mas_itbms: false,
  disponibilidad: "disponible",
  precio_varia_por_talla: true,
  variantes: [
    { opcion: "S", precio: 12.3, precio_texto: "$12.30", disponibilidad: "disponible", presentacion: "caja de 150 pañales (6 paquetes de 25)" },
    { opcion: "M", precio: 12.3, precio_texto: "$12.30", disponibilidad: "agotado", presentacion: "caja de 140 pañales (7 paquetes de 20)" },
    { opcion: "XL", precio: 10.7, precio_texto: "$10.70", disponibilidad: "disponible", presentacion: "caja de 96 pañales (4 paquetes de 24)" },
  ],
};
const buscar = { llamadas: [{ nombre: "buscar_productos", args: { consulta: "pañales zeta" } }] };

function mundo() {
  const m = crearMundo();
  m.odoo.manejadores.buscar_productos = () => ({ productos: [ZETA] });
  return m;
}

describe("Caleb no dice de una talla el precio, la caja o el «hay» de otra", () => {
  it("XL al precio de la S: no sale; el modelo lo reescribe con la nota de esa talla", async () => {
    const m = mundo();
    const g = m.guion([
      buscar,
      { texto: "Los Pañales Zeta de Prueba talla XL vienen en caja de 96 a $12.30. ¿Se los preparo?" },
      { texto: "Los Pañales Zeta de Prueba talla XL vienen en caja de 96 a $10.70. ¿Se los preparo?" },
    ]);
    await m.conversar("precio de los pañales zeta talla XL");
    const texto = m.canal.textos.join("\n");
    expect(texto).toContain("a $10.70");
    expect(texto).not.toContain("$12.30");
    expect(g.prompts()[2]).toContain("<correccion>");
    expect(g.prompts()[2]).toContain("la XL está a $10.70");
  });

  it("si insiste, se quita solo la oración mala", async () => {
    const m = mundo();
    m.guion([buscar, { texto: "Con gusto. Los Pañales Zeta de Prueba talla XL están a $12.30. ¿Cuánto pesa su bebé?" }]);
    await m.conversar("precio de los pañales zeta talla XL");
    const texto = m.canal.textos.join("\n");
    expect(texto).not.toContain("$12.30");
    expect(texto).toContain("¿Cuánto pesa su bebé?");
  });

  it("la caja de la S «60 pañales» cuando trae 150: no sale", async () => {
    const m = mundo();
    m.guion([
      buscar,
      { texto: "Los Pañales Zeta de Prueba talla S están a $12.30 y cada paquete trae 60 pañales." },
      { texto: "Los Pañales Zeta de Prueba talla S están a $12.30, en caja de 150 pañales (6 paquetes de 25)." },
    ]);
    await m.conversar("cuántos trae la talla S");
    const texto = m.canal.textos.join("\n");
    expect(texto).not.toContain("60 pañales");
    expect(texto).toContain("caja de 150 pañales");
  });

  it("la M agotada no se ofrece como disponible", async () => {
    const m = mundo();
    m.guion([
      buscar,
      { texto: "Sí, tenemos los Pañales Zeta de Prueba en talla M disponibles. ¿Se los preparo?" },
      { texto: "La talla M de los Pañales Zeta de Prueba está agotada por ahora; la S y la XL sí están disponibles." },
    ]);
    await m.conversar("hay talla M?");
    const texto = m.canal.textos.join("\n");
    expect(texto).not.toContain("tenemos los Pañales Zeta de Prueba en talla M");
    expect(texto).toContain("está agotada");
  });

  it("la respuesta correcta sale tal cual a la primera", async () => {
    const m = mundo();
    const g = m.guion([buscar, { texto: "Los Pañales Zeta de Prueba talla XL están a $10.70, en caja de 96 pañales (4 paquetes de 24) 👼🏻" }]);
    await m.conversar("precio talla XL");
    expect(m.canal.textos.join("\n")).toContain("talla XL están a $10.70, en caja de 96 pañales (4 paquetes de 24)");
    expect(g.prompts()).toHaveLength(2);
  });
});
