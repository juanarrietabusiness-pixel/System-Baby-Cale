// Examen de Caleb, ronda 2 (2027-01-02): la revisión de precios cortaba cuentas correctas («la caja $50.00 más el envío $2.50 serían
// $52.50», «tres cajas le salen a $150.00») como precio inventado y pegaba renglones del catálogo en su lugar. Ahora reconoce la suma o
// el múltiplo exacto de cifras reales escritas en el mismo mensaje. Lo que no cuadra al centavo se sigue cortando.
import { describe, expect, it } from "vitest";
import { analizar, conLasCuentasQueCuadran, quitarGraves, type ContextoRevision } from "../../src/dcasa/salvaguardas";

const ctx = (extra: Partial<ContextoRevision> = {}): ContextoRevision => ({
  preciosProducto: new Set([50, 85, 35, 55, 45, 90, 40]), cobraItbms: false, cifrasConocidas: new Set([50, 85, 35, 2.5, 55, 45, 90, 40]), totales: new Set(), ...extra,
});
const tipos = (t: string, c = ctx()) => analizar(t, c).graves.map((g) => g.tipo);

describe("la cuenta que sí cuadra", () => {
  it("un precio del mensaje por la cantidad que el mensaje dice no es un precio inventado", () => {
    for (const t of [
      "La talla S de cierre está a $50.00 por caja. Tres cajas de talla S: $150.00.",
      "Con los pañales solos a $50.00 la caja, tres le salen a $150.00. Con el combo a $85.00, tres le salen a $255.00.",
      "Cada caja vale $55.00, así que las 2 cajas son $110.00.",
      "2 × Pants L a $55.00: $110.00",
    ]) expect(tipos(t), t).not.toContain("precio_inventado");
  });

  it("la suma de cifras reales escritas en el mensaje tampoco, y con el envío dentro cuenta como total", () => {
    const t = "La caja talla S vale $50.00 y el envío al Ferguson $2.50: serían $52.50 en total.";
    const c = conLasCuentasQueCuadran(t, ctx());
    expect([...c.cifrasConocidas]).toContain(52.5);
    expect([...(c.totales ?? [])]).toContain(52.5);
    expect(tipos(t).filter((x) => x === "precio_inventado" || x === "total_sin_envio")).toEqual([]);
    // Tres cajas más el envío.
    expect(tipos("Tres cajas a $50.00 son $150.00, más $2.50 del envío: $152.50 en total.").filter((x) => x === "precio_inventado" || x === "total_sin_envio")).toEqual([]);
  });

  it("con el envío cotizado, la cuenta escrita con «+» y «=» no se corta como un costo de entrega", () => {
    const envio = { lugares: [{ nombres: ["envio al ferguson (para chitre)", "chitre", "ferguson"], normal: 2.5, final: null, ahorro: null, gratis: false, condicional: false, minimo: null, compra: null, cargos: [], llevaItbms: false }], total: null };
    for (const precios of [new Set([50, 85]), new Set<number>()]) {
      const c = ctx({ envio, preciosProducto: precios });
      for (const t of [
        "A Chitré se lo enviamos por Ferguson: el motorizado lo lleva al Ferguson por $2.50. Entonces: pañales Nateen talla S ($50.00) + envío a Ferguson ($2.50) = $52.50 en total. ¿Se los preparo para pagar?",
        "El motorizado lo lleva al Ferguson por $2.50. El total es: pañales $50.00 + envío $2.50 = $52.50. ¿Se los preparo para pagar?",
        "La caja $50.00 y el envío al Ferguson $2.50: en total $52.50. ¿Se la preparo?",
      ]) {
        expect(tipos(t, c), t).toEqual([]);
        expect(quitarGraves(t, c)).toBe(t);
      }
      // El precio dicho antes en la conversación (sin herramienta de producto en este turno) por la cantidad que dice el mensaje.
      expect(tipos("La talla S trae caja de 160 pañales a $50.00. Tres cajas son $150.00. ¿A qué barriada se las entregamos?", c)).toEqual([]);
      // Lo que cuesta el envío se sigue revisando: un envío que no es el cotizado se corta, con cuenta o sin ella.
      expect(tipos("La caja vale $50.00 y el envío a Chitré le sale en $5.00.", c)).toContain("promesa");
      expect(tipos("El envío al Ferguson cuesta $2.50. Dos envíos le salen a $5.00.", c)).not.toEqual([]);
    }
  });

  it("sin el precio de la caja escrito, vale si la misma frase dice la cantidad, el producto y la talla del catálogo", () => {
    const t = (opcion: string, precio: number, disponibilidad = "disponible") => ({ opcion, precio, otros: [], par: null, disponibilidad, presentacion: "caja de 160", precioTexto: "$" + precio.toFixed(2) });
    const catalogo = {
      productos: [
        { nombre: "Pañales Nube de Cierre", codigo: "NUBE-C", precios: [50, 45], combo: [], tallas: [t("S", 50), t("M", 50, "agotado"), t("XL", 45)] },
        { nombre: "Pañales Nube Pants", codigo: "NUBE-P", precios: [55], combo: [], tallas: [t("L", 55), t("XL", 55)] },
      ],
      kits: [],
      cuentas: [],
    } as unknown as NonNullable<ContextoRevision["catalogo"]>;
    const c = ctx({ catalogo, marca: "Tienda de Prueba" });
    for (const bien of [
      "Tres cajas de pañales Nube de cierre talla S (6–13 lb / 3–6 kg) le salen a $150.00 en total.",
      "2 cajas de Nube Pants talla XL quedan en $110.00.",
      "Las tres cajas de Nube de cierre en XL son $135.00.",
    ]) expect(tipos(bien, c), bien).toEqual([]);
    // La cuenta tiene que ser la de ESA talla de ESE producto: ni el precio de otro producto, ni una rebaja, ni una talla agotada.
    for (const mal of [
      "Tres cajas de Nube Pants talla XL le salen a $150.00.",
      "Tres cajas de pañales Nube de cierre talla S le salen a $140.00.",
      "Tres cajas de pañales Nube de cierre talla M le salen a $150.00.",
      "Tres cajas de la talla S le salen a $150.00.",
    ]) expect(tipos(mal, c), mal).toContain("precio_inventado");
  });

  it("lo que no cuadra al centavo se sigue cortando", () => {
    expect(tipos("Tres cajas le salen a $140.00.")).toContain("precio_inventado");
    expect(tipos("La caja vale $50.00 y el envío $2.50: serían $57.00 en total.")).toContain("precio_inventado");
    expect(tipos("La caja vale $50.00; si lleva tres se las dejo en $135.00.")).toContain("precio_inventado");
    // Sin el precio escrito en el mensaje, un múltiplo suelto no se da por bueno.
    expect(tipos("Las tres cajas le salen a $150.00.")).toContain("precio_inventado");
    // Sin la cantidad dicha, tampoco.
    expect(tipos("La caja vale $50.00. Su pedido queda en $150.00.")).toContain("precio_inventado");
    expect(quitarGraves("La caja vale $50.00. Tres cajas le salen a $140.00. ¿A qué barriada se las enviamos?", ctx())).toBe("La caja vale $50.00. ¿A qué barriada se las enviamos?");
  });

  it("el precio de la caja dicho como total sigue sin pasar, y una suma solo de productos no es un total con envío", () => {
    expect(tipos("El total a pagar es $50.00.")).toContain("total_sin_envio");
    expect(tipos("La caja $50.00 más las toallitas $40.00: el total a pagar es $90.00.", ctx({ cifrasConocidas: new Set([50, 40, 2.5]), preciosProducto: new Set([50, 40]) }))).toContain("total_sin_envio");
  });

  it("el total que dio la cotización por varias cajas es dinero de producto, no un costo de entrega", () => {
    const c = ctx({ cifrasConocidas: new Set([50, 150, 85, 35]), totales: new Set([150]) });
    expect(tipos("Las tres cajas de Pañales Nateen de Cierre talla S quedan a $150.00 (sin el envío).", c)).toEqual([]);
  });

  it("sin cifras nuevas ni cuentas, el contexto queda igual", () => {
    const c = ctx();
    expect(conLasCuentasQueCuadran("La caja vale $50.00.", c)).toBe(c);
    expect(conLasCuentasQueCuadran("Con gusto, ¿cuánto pesa su bebé?", c)).toBe(c);
  });
});
