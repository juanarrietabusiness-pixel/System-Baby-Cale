/**
 * Lo que se dice de UNA talla tiene que ser de ESA talla (incidente del 2026-12-15): Caleb dijo «Nateen de cierre talla XL, caja de 112
 * a $50.00» cuando la XL cuesta $45 ($50 es el general, el de RN, S y M), y «talla S a $50.00 y cada paquete trae 60 pañales» cuando la
 * caja de la S trae 160 (8 paquetes de 20). La guardia lo dejaba pasar porque $50 existe en el catálogo.
 *
 * Productos, códigos y cifras de PRUEBA: nada de aquí es un precio, un producto ni un dato real.
 */
import { describe, expect, it } from "vitest";
import { analizar, notaDeCorreccion, quitarGraves, revisarTallasPorOracion, type ContextoRevision } from "../../src/dcasa/salvaguardas";
import { afirmaDisponible, cantidadesDeUnidades, cifrasDeLaPresentacion, nombraTalla, type CatalogoDelTurno } from "../../src/dcasa/tallas";
import { CatalogoVisto, opcionDelNombre } from "../../src/motor/catalogo";

// Lo que devuelve buscar_productos con un Odoo nuevo: cada talla con su precio, su disponibilidad, su caja y su promoción.
const ZETA = {
  nombre: "Pañales Zeta de Prueba",
  codigo: "ZZ-PAN",
  precio: 10.7,
  precio_texto: "desde $10.70",
  precio_varia_por_talla: true,
  combo: { texto: "Combo de prueba", precio: 15.5 },
  variantes: [
    { opcion: "RN", precio: 12.3, precio_texto: "$12.30", disponibilidad: "disponible", presentacion: "caja de 180 pañales (9 paquetes de 20)" },
    { opcion: "S", precio: 12.3, precio_texto: "$12.30", disponibilidad: "disponible", presentacion: "caja de 150 pañales (6 paquetes de 25)" },
    { opcion: "M", precio: 12.3, precio_texto: "$12.30", disponibilidad: "agotado", presentacion: "caja de 140 pañales (7 paquetes de 20)" },
    {
      opcion: "XL",
      precio: 10.7,
      precio_texto: "$10.70",
      precio_normal: 11.9,
      disponibilidad: "pocas",
      presentacion: "caja de 96 pañales (4 paquetes de 24)",
      promocion: { texto: "2 cajas por $20.40", precio_par: 20.4, precio_par_texto: "$20.40" },
    },
    { opcion: "XXL", precio: 10.7, precio_texto: "$10.70", disponibilidad: "disponible", presentacion: "caja de 88 pañales (4 paquetes de 22)" },
  ],
};
const KAPPA = {
  nombre: "Pañales Kappa de Prueba",
  codigo: "ZZ-KAP",
  precio: 9.1,
  precio_texto: "desde $9.10",
  variantes: [
    { opcion: "S", precio: 10.7, precio_texto: "$10.70", disponibilidad: "disponible" },
    { opcion: "M", precio: 9.1, precio_texto: "$9.10", disponibilidad: "disponible" },
  ],
};
// Tallas de número: «caja de 112» no es la talla 1.
const NUMERAL = {
  nombre: "Pañales Numeral de Prueba",
  codigo: "ZZ-NUM",
  precio: 8.1,
  precio_texto: "desde $8.10",
  variantes: [
    { opcion: "1", precio: 8.1, precio_texto: "$8.10", disponibilidad: "disponible", presentacion: "caja de 112 pañales" },
    { opcion: "3", precio: 9.9, precio_texto: "$9.90", disponibilidad: "disponible", presentacion: "caja de 100 pañales" },
  ],
};
const TOALLITAS = { nombre: "Toallitas Omega de Prueba", codigo: "ZZ-TOA", precio: 7.2, precio_texto: "$7.20", presentacion: "caja de 12 paquetes de 80 toallitas" };

function catalogoNuevo(): CatalogoDelTurno {
  const c = new CatalogoVisto();
  c.anotar("buscar_productos", { productos: [ZETA, KAPPA, NUMERAL, TOALLITAS] });
  c.anotar("kits_vigentes", { kits: [{ nombre: "Kit de prueba", precio: 31.1, precio_texto: "$31.10" }] });
  return c.vista();
}

const ctx = (catalogo: CatalogoDelTurno = catalogoNuevo(), extra: Partial<ContextoRevision> = {}): ContextoRevision => ({
  preciosProducto: new Set<number>(),
  // Todas las cifras de prueba están «respaldadas»: lo único que puede frenar aquí es de qué talla son.
  cifrasConocidas: new Set([12.3, 10.7, 11.9, 20.4, 21.4, 15.5, 31.1, 9.1, 8.1, 9.9, 7.2, 150, 96, 180, 140, 88, 112, 100, 6, 25, 24, 4, 60, 300, 2]),
  catalogo,
  ...extra,
});

const tipos = (texto: string, c: ContextoRevision = ctx()) => analizar(texto, c).graves.map((g) => g.tipo);

describe("el precio de una talla es el de ESA talla", () => {
  it("el incidente: XL al precio general (el de RN, S y M) se frena y se le dice al modelo cuál es el de la XL", () => {
    const a = analizar("Los Pañales Zeta de Prueba talla XL vienen en caja de 96 a $12.30.", ctx());
    expect(a.graves.map((g) => g.tipo)).toEqual(["precio_de_otra_talla"]);
    expect(a.graves[0].detalle).toContain("la XL está a $10.70");
    expect(notaDeCorreccion(a.graves)).toContain("un precio que no es el de esa talla");
  });

  it("el precio de la XL pasa", () => {
    expect(tipos("Los Pañales Zeta de Prueba talla XL vienen en caja de 96 a $10.70.")).toEqual([]);
    expect(tipos("La XL de los Pañales Zeta de Prueba está a $10.70 👼🏻")).toEqual([]);
  });

  it("también valen el precio del par, el normal durante una campaña, el combo, un kit y varias cajas de esa talla", () => {
    expect(tipos("Los Pañales Zeta de Prueba en talla XL tienen promoción: 2 cajas por $20.40.")).toEqual([]);
    expect(tipos("Los Pañales Zeta de Prueba talla XL estaban a $11.90 y ahora están a $10.70.")).toEqual([]);
    expect(tipos("Los Pañales Zeta de Prueba talla XL también vienen en combo a $15.50.")).toEqual([]);
    expect(tipos("Con la talla XL de los Pañales Zeta de Prueba puede llevar el kit a $31.10.")).toEqual([]);
    expect(tipos("Dos cajas de Pañales Zeta de Prueba talla XL serían $21.40.")).toEqual([]);
  });

  it("el «desde» dicho como tal no es el precio de una talla", () => {
    expect(tipos("Los Pañales Zeta de Prueba van desde $10.70; la talla S está a $12.30.")).toEqual([]);
  });

  it("un total de Odoo (cotización o envío) o dicho como total no es el precio de otra talla", () => {
    const c = new CatalogoVisto();
    c.anotar("buscar_productos", { productos: [ZETA] });
    c.anotar("cotizar", { cotizacion: { lineas: [{ producto: "Pañales Zeta De Prueba (XL)", precio: 10.7 }], total: 12.3, total_texto: "$12.30" } });
    expect(tipos("Su pedido de Pañales Zeta de Prueba talla XL queda en $12.30 con el envío.", ctx(c.vista()))).toEqual([]);
    expect(tipos("Pañales Zeta de Prueba talla XL: total $12.30.")).toEqual([]);
  });

  it("una cifra que no es de ninguna talla de ese producto tampoco vale, aunque sea conocida (conversación 603, 2026-12-24)", () => {
    expect(tipos("Los Pañales Zeta de Prueba talla XL están a $9.10.")).toEqual(["precio_de_otra_talla"]);
  });

  it("varias tallas en una oración: vale el precio de cualquiera; por partes con «;», cada parte con las suyas", () => {
    // La M está agotada: en una lista de tallas no va (2026-12-17); el precio de las demás está bien.
    expect(tipos("Pañales Zeta de Prueba: RN, S y M a $12.30; XL y XXL a $10.70.")).toEqual(["talla_agotada"]);
    expect(tipos("Pañales Zeta de Prueba: RN y S a $12.30; XL y XXL a $10.70.")).toEqual([]);
    const mal = analizar("Pañales Zeta de Prueba: RN y S a $10.70; XL y XXL a $12.30.", ctx());
    expect(mal.graves.map((g) => g.tipo)).toEqual(["precio_de_otra_talla", "precio_de_otra_talla"]);
  });

  it("un renglón de lista hereda el producto del renglón de arriba (y se quita solo ese renglón)", () => {
    const texto = "Pañales Zeta de Prueba:\n- S: $12.30\n- XL: $12.30\n¿Cuál le preparo?";
    expect(revisarTallasPorOracion(texto, ctx()).map((p) => p.map((x) => x.tipo))).toEqual([[], [], ["precio_de_otra_talla"], []]);
    expect(quitarGraves(texto, ctx())).toBe("Pañales Zeta de Prueba: - S: $12.30 ¿Cuál le preparo?");
    // Lista numerada: «1.» se parte en otra oración pero no corta la lista.
    const numerada = "Pañales Zeta de Prueba:\n1. S $12.30\n2. XL $12.30";
    expect(revisarTallasPorOracion(numerada, ctx()).flat().map((x) => x.tipo)).toEqual(["precio_de_otra_talla"]);
  });

  it("una oración sin producto habla del último que se nombró (el segundo incidente: «La talla S… 60 pañales»)", () => {
    const texto = "Los Pañales Zeta de Prueba vienen en S, M y XL. La talla S está a $12.30 y cada paquete trae 60 pañales.";
    // «vienen en S, M y XL» nombra la M, agotada (2026-12-17).
    expect(revisarTallasPorOracion(texto, ctx()).map((p) => p.map((x) => x.tipo))).toEqual([["talla_agotada"], ["cantidad_de_otra_talla"]]);
    expect(tipos("Los Pañales Zeta de Prueba vienen en S y XL. La XL está a $12.30.")).toEqual(["precio_de_otra_talla"]);
    expect(tipos("Los Pañales Zeta de Prueba vienen en S y XL. La XL está a $10.70.")).toEqual([]);
  });

  it("«otra marca», «otro modelo» o dos productos nombrados cortan la herencia; lo heredado no revisa el «hay»", () => {
    expect(tipos("Los Pañales Zeta de Prueba talla S están a $12.30. También tenemos otra marca en talla XL a $12.30.")).toEqual([]);
    expect(tipos("Hay Pañales Zeta de Prueba y Pañales Kappa de Prueba. La talla S está a $10.70.")).toEqual([]);
    // La M de Zeta está agotada, pero esta oración no la nombra: puede ser de otra cosa (no se frena).
    expect(tipos("Los Pañales Zeta de Prueba en talla M están agotados. Le puedo ofrecer opciones que sí tenemos en talla M.")).toEqual([]);
  });

  it("sin producto en todo el mensaje: si el turno trajo UN solo producto con tallas, es de ese; con varios, vale la de cualquiera que tenga esa talla", () => {
    const c = new CatalogoVisto();
    c.anotar("buscar_productos", { productos: [ZETA, TOALLITAS] });
    expect(tipos("La talla XL está a $12.30 👼🏻", ctx(c.vista()))).toEqual(["precio_de_otra_talla"]);
    expect(tipos("La talla S trae 60 pañales.", ctx(c.vista()))).toEqual(["cantidad_de_otra_talla"]);
    expect(tipos("La talla XL está a $10.70 👼🏻", ctx(c.vista()))).toEqual([]);
    // catalogoNuevo() trae tres productos con tallas, pero solo Zeta tiene XL: $12.30 no es el de ninguna XL (2026-12-17, la talla
    // dicha sin el producto se mira con los productos que tienen esa talla).
    expect(tipos("La talla XL está a $12.30.")).toEqual(["precio_de_otra_talla"]);
    // La S está en Zeta ($12.30) y en Kappa ($10.70): no se sabe de cuál habla, así que cualquiera de las dos vale.
    expect(tipos("La talla S está a $10.70.")).toEqual([]);
    expect(tipos("La talla S está a $12.30.")).toEqual([]);
  });

  it("dos productos en la misma oración no se revisan (no se sabe de cuál es cada talla)", () => {
    expect(tipos("Los Pañales Zeta de Prueba y los Pañales Kappa de Prueba en talla S están a $10.70.")).toEqual([]);
  });

  it("cada producto con sus tallas: la S de Kappa a $10.70 pasa; la M de Kappa a $10.70 (el de su S) no", () => {
    expect(tipos("Los Pañales Kappa de Prueba talla S están a $10.70.")).toEqual([]);
    expect(tipos("Los Pañales Kappa de Prueba talla M están a $10.70.")).toEqual(["precio_de_otra_talla"]);
  });
});

describe("sin datos de tallas, o sin talla en la oración, como antes", () => {
  it("un mensaje sin talla no cambia", () => {
    expect(tipos("Los Pañales Zeta de Prueba están a $12.30.")).toEqual([]);
    expect(tipos("Tenemos Pañales Zeta de Prueba y Toallitas Omega de Prueba a $7.20.")).toEqual([]);
  });

  it("sin catálogo del turno, la misma frase del incidente pasa como hoy (la guardia no inventa)", () => {
    const sinCatalogo = { ...ctx(), catalogo: undefined };
    expect(tipos("Los Pañales Zeta de Prueba talla XL vienen en caja de 96 a $12.30.", sinCatalogo)).toEqual([]);
    expect(revisarTallasPorOracion("Una. Dos.", sinCatalogo)).toEqual([[], []]);
  });

  it("con un Odoo de antes (buscar_productos sin tallas) funciona con las variantes de ver_producto", () => {
    const c = new CatalogoVisto();
    c.anotar("ver_producto", {
      nombre: "Pañales Zeta de Prueba",
      codigo: "ZZ-PAN",
      precio: 12.3,
      variantes: [
        { nombre: "Pañales Zeta De Prueba (S)", precio: 12.3, disponibilidad: "disponible" },
        { nombre: "Pañales Zeta De Prueba (XL)", precio: 10.7, disponibilidad: "disponible" },
      ],
    });
    // Después, buscar_productos del Odoo de antes (sin variantes): las tallas se quedan.
    c.anotar("buscar_productos", { productos: [{ nombre: "Pañales Zeta de Prueba", codigo: "ZZ-PAN", precio: 12.3, precio_texto: "$12.30" }] });
    expect(opcionDelNombre("Pañales Zeta De Prueba (XL)")).toBe("XL");
    expect(tipos("Pañales Zeta de Prueba talla XL a $12.30.", ctx(c.vista()))).toEqual(["precio_de_otra_talla"]);
    expect(tipos("Pañales Zeta de Prueba talla XL a $10.70.", ctx(c.vista()))).toEqual([]);
  });
});

describe("no confundir una talla con otra cosa", () => {
  it("una talla de una letra solo en mayúscula y sola; de número, solo con «talla» delante", () => {
    expect(nombraTalla("Si gusta, se los preparo", "S")).toBe(false);
    expect(nombraTalla("la s de la caja", "S")).toBe(false);
    expect(nombraTalla("la talla s", "S")).toBe(true);
    expect(nombraTalla("en S y M", "M")).toBe(true);
    expect(nombraTalla("le escribo a las 3 P.M. de hoy", "P")).toBe(false);
    expect(nombraTalla("la XL", "L")).toBe(false);
    expect(nombraTalla("caja de 112", "1")).toBe(false);
    expect(nombraTalla("6x100", "1")).toBe(false);
    expect(nombraTalla("para 8–19 lbs", "1")).toBe(false);
    expect(nombraTalla("la talla 1", "1")).toBe(true);
    expect(nombraTalla("la Talla 1", "Talla 1")).toBe(true);
  });

  it("«caja de 112» no es la talla 1; «talla 1» a precio de la 3 sí se frena", () => {
    expect(tipos("Los Pañales Numeral de Prueba vienen en caja de 112 a $9.90.")).toEqual([]);
    expect(tipos("Los Pañales Numeral de Prueba talla 1 están a $9.90.")).toEqual(["precio_de_otra_talla"]);
    expect(tipos("Los Pañales Numeral de Prueba talla 3 están a $9.90.")).toEqual([]);
  });
});

describe("lo que trae la caja de una talla es lo de ESA talla", () => {
  it("el incidente: «talla S… cada paquete trae 60 pañales» cuando su caja trae 150 (6 paquetes de 25) se frena", () => {
    const a = analizar("Los Pañales Zeta de Prueba en talla S están a $12.30 y cada paquete trae 60 pañales.", ctx());
    expect(a.graves.map((g) => g.tipo)).toEqual(["cantidad_de_otra_talla"]);
    expect(a.graves[0].detalle).toContain("la S trae «caja de 150 pañales (6 paquetes de 25)»");
    expect(notaDeCorreccion(a.graves)).toContain("con «caja» o «paquete» como diga ahí");
  });

  it("las cifras de su presentación pasan (la caja, los paquetes, lo que trae cada paquete) y varias cajas también", () => {
    expect(tipos("Los Pañales Zeta de Prueba talla S vienen en caja de 150 pañales (6 paquetes de 25).")).toEqual([]);
    expect(tipos("La talla S de los Pañales Zeta de Prueba trae 25 pañales por paquete.")).toEqual([]);
    expect(tipos("Con 2 cajas de Pañales Zeta de Prueba talla S son 300 pañales.")).toEqual([]);
    expect(cifrasDeLaPresentacion("caja de 150 pañales (6 paquetes de 25)")).not.toContain(75); // 3 × 25: no es lo que trae la caja
  });

  it("la caja de otra talla del mismo producto se frena", () => {
    expect(tipos("Los Pañales Zeta de Prueba talla XL vienen en caja de 150 pañales.")).toEqual(["cantidad_de_otra_talla"]);
  });

  it("no son cantidades de la caja: libras, meses, una talla de número, «6x100» ni lo que pide la clienta", () => {
    expect(cantidadesDeUnidades("para bebés de 8–19 lbs, desde los 3 meses")).toEqual([]);
    expect(cantidadesDeUnidades("Perfecto, le preparo 2 cajas")).toEqual([]);
    expect(cantidadesDeUnidades("caja de 6x100")).toEqual([]);
    expect(cantidadesDeUnidades("caja de 7 lb")).toEqual([]);
    expect(cantidadesDeUnidades("la caja de 150 pañales").map((c) => c.valor)).toEqual([150]);
    expect(tipos("Los Pañales Zeta de Prueba talla S son para bebés de 8–19 lbs.")).toEqual([]);
    expect(tipos("Perfecto, le preparo 2 cajas de Pañales Zeta de Prueba talla S.")).toEqual([]);
  });

  it("sin presentación en la talla, como antes", () => {
    expect(tipos("Los Pañales Kappa de Prueba talla S traen 60 pañales.")).toEqual([]);
  });
});

describe("una talla agotada no se ofrece como disponible", () => {
  it("«tenemos la M» de una talla agotada se frena", () => {
    const a = analizar("Sí, tenemos los Pañales Zeta de Prueba en talla M disponibles.", ctx());
    expect(a.graves.map((g) => g.tipo)).toEqual(["talla_agotada"]);
    expect(notaDeCorreccion(a.graves)).toContain("una talla que hoy está agotada");
    expect(notaDeCorreccion(a.graves)).toContain("le sirve por su peso");
  });

  it("decir que está agotada, preguntar o condicionar pasa", () => {
    expect(tipos("La talla M de los Pañales Zeta de Prueba está agotada, pero la S sí está disponible.")).toEqual([]);
    // Preguntarle por una talla agotada es ofrecérsela (2026-12-17): ya no pasa.
    expect(tipos("¿Le sirve la talla M de los Pañales Zeta de Prueba? Hay que ver.")).toEqual(["talla_agotada"]);
    expect(tipos("La talla M de los Pañales Zeta de Prueba no está disponible por ahora; la S sí la tenemos.")).toEqual([]);
    expect(afirmaDisponible("si hay de la M le aviso")).toBe(false);
  });

  it("una talla con «pocas» o «disponible» sí se ofrece", () => {
    expect(tipos("Tenemos los Pañales Zeta de Prueba en talla XL disponibles.")).toEqual([]);
  });
});

describe("lo que la guardia anota del turno", () => {
  it("de cotizar toma los totales, no las líneas (las líneas son precios de catálogo)", () => {
    const c = new CatalogoVisto();
    c.anotar("cotizar", { cotizacion: { lineas: [{ precio: 12.3 }], subtotal: 24.6, total: 26.2, total_texto: "$26.20" } });
    expect([...c.vista().cuentas].sort()).toEqual([24.6, 26.2]);
  });

  it("de una ficha toma cada talla con su precio, el par, el normal de campaña, la caja y la etiqueta (nunca un número de existencias)", () => {
    const zeta = catalogoNuevo().productos.find((p) => p.codigo === "ZZ-PAN")!;
    const xl = zeta.tallas.find((t) => t.opcion === "XL")!;
    expect(xl).toMatchObject({ precio: 10.7, par: 20.4, disponibilidad: "pocas", presentacion: "caja de 96 pañales (4 paquetes de 24)" });
    expect(xl.otros).toEqual(expect.arrayContaining([11.9, 20.4]));
    expect(zeta.combo).toContain(15.5);
    expect(catalogoNuevo().kits).toContain(31.1);
  });
});
