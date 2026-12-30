/**
 * Cuatro fallas de Caleb (2026-12-30): negar una talla que hay u ofrecer lo que no hay (5), recomendar otra marca y preguntar un peso recién
 * dado (6), la lista del primer mensaje (7) y el combo que no salía junto al precio (8). Nombres, precios y notas de prueba, con la forma de
 * las fichas de Odoo.
 */
import { describe, expect, it } from "vitest";
import { conElComboDeLaTalla } from "../../src/dcasa/combo-sugerido";
import { familiaPrincipal } from "../../src/dcasa/familia";
import { notaDelPeso, notaDePreciosDeHoy, pesosDelTexto } from "../../src/dcasa/peso";
import { conLaListaDelPrimerMensaje, esSaludoGeneral, productosDelPrimerMensaje, renglonesDelPrimerMensaje } from "../../src/dcasa/primer-mensaje";
import { analizar, repararConElCatalogo, type ContextoRevision, type TallaPorPeso } from "../../src/dcasa/salvaguardas";
import { CatalogoVisto, preciosDelCatalogo, tallasAgotadas } from "../../src/motor/catalogo";
import { crearMundo, type Mundo } from "../helpers/mundo";
import { DEF_TALLAS_DE_HOY } from "../helpers/odooFalso";

const combo = (nombre: string, precio: number) => ({ nombre, codigo: "", precio, precio_texto: `$${precio.toFixed(2)}` });
const PESOS: Record<string, string> = { RN: "4–11 lbs / 2–5 kg", S: "7–15 lbs / 3–7 kg", M: "8–19 lbs / 4–9 kg", L: "19–31 lbs / 9–14 kg", XL: "26–55 lbs / 12–25 kg", XXL: "+55 lbs / +25 kg" };
type Combo = ReturnType<typeof combo>;
const variante = (t: string, caja: number, precio: number, o: { c?: Combo; no?: boolean; mas?: string } = {}) => ({
  opcion: `${t} · ${PESOS[t].split(" / ")[1]} · ${caja} pañales`,
  precio,
  precio_texto: `$${precio.toFixed(2)}`,
  disponibilidad: o.no ? "agotado" : "disponible",
  presentacion: `Pañal Zumo Talla ${t} — caja de ${caja} (${PESOS[t]})${o.mas ?? ""}`,
  ...(o.c ? { combo_sugerido: o.c } : {}),
});
const CC = combo("COMBO ZUMO CIERRE + WIPES", 85);
const CP = combo("COMBO ZUMO PANTS + WIPES", 90);
const WIPES = " + caja de 960 toallitas (12 paquetes de 80)";

/** Los de una sola presentación que hoy no hay (`agotados` de tallas_de_hoy: solo el nombre). */
const AGOTADOS = [{ nombre: "FULAR LUNA GRIS", codigo: "", disponibilidad: "agotado" }];
/** `agotadas`: «cierre XL», «pants L»… */
const productos = (agotadas: string[] = []) => {
  const no = (que: string, t: string) => agotadas.includes(`${que} ${t}`);
  const cierre = (precio: number | null, c?: Combo, mas?: string) => [
    variante("RN", 160, precio ?? 50, { c, mas, no: no("cierre", "RN") }),
    variante("S", 160, precio ?? 50, { c, mas, no: no("cierre", "S") }),
    variante("M", 144, precio ?? 50, { c, mas, no: no("cierre", "M") }),
  ];
  const pants = (precio: number, c?: Combo, mas?: string) => ["L", "XL", "XXL"].map((t) => variante(t, 160, precio, { c, mas, no: no("pants", t) }));
  return [
    {
      nombre: "PAÑALES KIWI",
      codigo: "",
      precio: 35,
      variantes: [
        { opcion: "M · 6–11 kg · 132 pañales", precio: 35, precio_texto: "$35.00", disponibilidad: "disponible", presentacion: "Pañal Kiwi Talla M: (13 - 24 lb) (6 - 11 kg) 132 pañales" },
        { opcion: "G · 9–14 kg · 126 pañales", precio: 33, precio_texto: "$33.00", disponibilidad: "disponible", presentacion: "Pañal Kiwi Talla G (L): (20 - 31 lb) (9 - 14 kg) 126 pañales" },
      ],
    },
    { nombre: "COMBO ZUMO CIERRE + WIPES", codigo: "", precio: 85, variantes: cierre(85, undefined, WIPES) },
    { nombre: "COMBO ZUMO PANTS + WIPES", codigo: "", precio: 90, variantes: pants(90, undefined, WIPES) },
    {
      nombre: "PAÑALES ZUMO DE CIERRE",
      codigo: "",
      precio: 50,
      variantes: [...cierre(null, CC), variante("XL", 112, 45, { no: no("cierre", "XL") }), variante("XXL", 112, 45, { no: no("cierre", "XXL") })],
    },
    { nombre: "PAÑALES ZUMO PANTS", codigo: "", precio: 55, variantes: pants(55, CP) },
    { nombre: "WATER WIPES ZUMO", codigo: "", precio: 45, precio_texto: "$45.00", disponibilidad: "disponible", presentacion: "caja de 960 toallitas", combo_sugerido: combo("PROMO WIPES ZUMO 1,040", 40) },
  ];
};
const catalogo = (agotadas?: string[]) => {
  const v = new CatalogoVisto();
  v.anotar("tallas_de_hoy", { productos: productos(agotadas), agotados: AGOTADOS });
  return v.vista();
};
const ctx = (tp?: Partial<TallaPorPeso>, agotadas?: string[], mas: Partial<ContextoRevision> = {}): ContextoRevision => {
  const c = catalogo(agotadas);
  return { preciosProducto: new Set(), cifrasConocidas: new Set(preciosDelCatalogo(c)), cifrasDeProducto: new Set(), catalogo: c, ...(tp ? { tallaPorPeso: { pesos: [], delCliente: [], ...tp } } : {}), ...mas };
};
const tipos = (t: string, c: ContextoRevision) => analizar(t, c).graves.map((g) => g.tipo);

describe("falla 5: lo que hay y lo que no hay", () => {
  const SIN = ["cierre XL", "cierre XXL"];

  it("negar la XL y la XXL cuando las hay en otro modelo de la marca se frena y sale el dato de Odoo", () => {
    const c = ctx({ delCliente: ["XL", "XXL"] }, SIN);
    for (const t of ["Por ahora no tenemos talla XL ni XXL.", "Las tallas XL y XXL están agotadas.", "La talla XL de los Zumo de cierre está agotada."]) {
      expect(tipos(t, c), t).toEqual(["niega_talla_que_hay"]);
      expect(repararConElCatalogo(t, c), t).toMatch(/La talla XL de PAÑALES ZUMO PANTS: caja de 160, a \$55\.00/);
    }
    expect(repararConElCatalogo("La talla XL de los Zumo de cierre está agotada.", c)).toContain("La talla XL de PAÑALES ZUMO DE CIERRE está agotada por ahora.");
  });

  it("negar la que ese mismo producto tiene", () => {
    expect(tipos("La talla M de los Zumo de cierre está agotada.", ctx())).toEqual(["niega_talla_que_hay"]);
  });

  it("lo cierto pasa: ya nombra la otra, está agotada en todos, no le serviría por su peso, o niega otra cosa", () => {
    const c = ctx({ delCliente: ["XL"] }, SIN);
    expect(tipos("La talla XL de los Zumo de cierre está agotada, pero en Zumo Pants sí la tenemos.", c)).toEqual([]);
    expect(tipos("Por ahora no tenemos talla XL.", ctx({ delCliente: ["XL"] }, [...SIN, "pants XL"]))).toEqual([]);
    expect(tipos("La talla XL de los Zumo de cierre está agotada.", ctx({ delCliente: ["XL"], pesos: pesosDelTexto("pesa 60 libras") }, SIN))).not.toContain("niega_talla_que_hay");
    expect(tipos("No tenemos una talla más grande que la XXL.", ctx())).toEqual([]);
    expect(tipos("No tenemos tienda física, la talla M está a $50.00 en Zumo de cierre.", ctx())).toEqual([]);
    expect(tipos("La talla L de los Zumo Pants no le sirve por su peso.", ctx())).toEqual([]);
    // Si ella no pidió esa talla, decir la verdad de un producto basta.
    expect(tipos("La talla XL de los Zumo de cierre está agotada.", ctx({}, SIN))).toEqual([]);
  });

  it("el fular vendido no se ofrece; decir que no hay, o hablar de su pedido, pasa", () => {
    expect(tallasAgotadas(catalogo())).toEqual(["FULAR LUNA GRIS"]);
    expect(tipos("Tenemos pañales, toallitas y fulares.", ctx())).toEqual(["producto_agotado"]);
    expect(tipos("También le ofrecemos el Fular Luna.", ctx())).toEqual(["producto_agotado"]);
    expect(tipos("Por ahora no tenemos fulares.", ctx())).toEqual([]);
    expect(tipos("Su pedido del Fular Luna ya está listo.", ctx())).toEqual([]);
    expect(tipos("Tenemos pañales Zumo y toallitas.", ctx())).toEqual([]);
  });
});

describe("falla 6: primero la marca de la tienda, y sin preguntar lo recién dicho", () => {
  const peso16 = pesosDelTexto("pesa 16 libras");
  const t = "Le preparo la talla L de los Zumo Pants.";

  it("la marca principal sale del catálogo", () => {
    expect(familiaPrincipal(catalogo())!.map((p) => p.nombre)).not.toContain("PAÑALES KIWI");
    expect(familiaPrincipal(catalogo())).toHaveLength(5);
  });

  it("pidió la L con 16 lb: se le dice la M de cierre, no la de la otra marca, y no se le pregunta el peso", () => {
    const g = (tp: Partial<TallaPorPeso>, agotadas?: string[]) => analizar(t, ctx({ pesos: peso16, delCliente: ["L"], ...tp }, agotadas)).graves.find((x) => x.tipo === "talla_pedida_de_otro_peso")?.hecho;
    const hecho = g({ recienDado: true })!;
    expect(hecho).toContain("le sirve la talla M de PAÑALES ZUMO DE CIERRE");
    expect(hecho).not.toMatch(/kiwi|combo|confirma/i);
    expect(hecho).toMatch(/¿(?:Se la preparo|Cuál prefiere)\?$/);
    // Un peso de hace días sí se confirma.
    expect(g({})).toMatch(/¿Me confirma el peso de su bebé\?$/);
    // Agotada la de la marca, otra que sí le sirva.
    expect(g({ recienDado: true }, ["cierre M", "cierre S"])).toContain("la talla M de PAÑALES KIWI");
    // La pidió por su nombre: esa marca.
    expect(g({ pedido: "quiero los Kiwi" })).toContain("la talla M de PAÑALES KIWI");
  });

  it("con esa talla ya pagada no se le discute", () => {
    expect(tipos(t, ctx({ pesos: peso16, delCliente: ["L"], yaCompradas: ["L"] }))).toEqual([]);
  });

  it("las notas del turno ponen la otra marca aparte", () => {
    const nota = notaDelPeso(peso16, catalogo());
    expect(nota).toMatch(/le sirven SOLO: (?:(?!KIWI).)*ninguna otra talla/);
    expect(nota).toMatch(/De otra marca también cubre ese peso: PAÑALES KIWI talla M/);
    const kiwi = catalogo().productos.filter((p) => p.nombre === "PAÑALES KIWI");
    expect(notaDelPeso(peso16, catalogo(), kiwi)).toMatch(/SOLO: PAÑALES KIWI talla M/);
    const precios = notaDePreciosDeHoy(catalogo());
    expect(precios.indexOf("De otra marca")).toBeGreaterThan(precios.indexOf("WATER WIPES ZUMO"));
    expect(precios.indexOf("PAÑALES KIWI")).toBeGreaterThan(precios.indexOf("De otra marca"));
  });
});

const NOTA = {
  id: 65,
  titulo: "Primer mensaje sin decir el producto",
  contenido: "Nombrar siempre, con lo que traen y su precio: Zumo de Cierre, Zumo Pants, los combos y la promo de toallitas. Nada de Kiwi ni fular si no preguntan.",
};
const LISTA = [
  "• Pañales Zumo de Cierre: caja de 112 a 160 pañales, de $45.00 a $50.00 según la talla",
  "• Pañales Zumo Pants: caja de 160 pañales, a $55.00",
  "• Combo Zumo Cierre + Wipes: caja de 144 a 160 pañales y 960 toallitas, a $85.00",
  "• Combo Zumo Pants + Wipes: caja de 160 pañales y 960 toallitas, a $90.00",
  "• Promo Wipes Zumo 1,040: a $40.00 (la caja sola: caja de 960 toallitas, a $45.00)",
];

describe("falla 6 de punta a punta: con la venta pagada", () => {
  const COMPROBANTE = { tipo: "comprobante" as const, codigos: [], categoria: null, talla: null, parece_pago: true, parece_identidad: false };
  const MALA = "Su talla L de los Zumo Pants queda anotada.";

  it("después del comprobante ya no le discute la talla; antes, sí", async () => {
    for (const pago of [false, true]) {
      const m = crearMundo({ mirarImagen: async () => COMPROBANTE });
      m.odoo.defs = [...m.odoo.defs, DEF_TALLAS_DE_HOY];
      m.odoo.manejadores.tallas_de_hoy = () => ({ productos: productos(), agotados: AGOTADOS });
      m.guion([...Array(6)].map(() => ({ texto: pago ? "Muchas gracias por su compra." : MALA })));
      await m.conversar("Quiero los Zumo Pants talla L, mi bebé pesa 16 libras");
      if (!pago) {
        expect(m.canal.textos.join(" ")).toMatch(/le sirve la talla M de PAÑALES ZUMO DE CIERRE/);
        expect(m.canal.textos.join(" ")).not.toMatch(/kiwi|confirma el peso/i);
        continue;
      }
      await m.conversar("listo", { adjuntos: [{ tipo: "imagen", mime: "image/jpeg", nombre: "pago.jpg", bytes: new Uint8Array([1, 2, 3]) }] });
      m.canal.textos.length = 0;
      m.guion([{ texto: MALA }, { texto: MALA }]);
      await m.conversar("Gracias, quedo atenta");
      expect(m.canal.textos.join(" ")).toContain(MALA);
    }
  });
});

describe("falla 7: la lista del primer mensaje", () => {
  const lista = (contenido = NOTA.contenido, agotadas?: string[]) => renglonesDelPrimerMensaje(productosDelPrimerMensaje([{ ...NOTA, contenido }], catalogo(agotadas))).map((r) => r.texto);

  it("se arma con lo que pide la nota y los precios de hoy; si la nota cambia, cambia la lista", () => {
    expect(lista()).toEqual(LISTA);
    expect(lista("Nombrar Zumo de Cierre y Kiwi con su precio.")).toEqual([LISTA[0], "• Pañales Kiwi: caja de 126 a 132 pañales, de $33.00 a $35.00 según la talla"]);
    expect(lista("Nunca conteste solo «¿qué busca?»: nombre los Zumo de Cierre y Pants, los combos y la promo de wipes.\nNo mencionar Kiwi ni el fular.")).toEqual(LISTA);
    expect(lista("Preguntar qué busca.")).toEqual([]);
    expect(lista(undefined, ["pants L", "pants XL", "pants XXL"]).join()).not.toMatch(/Pants/);
    expect(productosDelPrimerMensaje([{ id: 1, titulo: "Garantía", contenido: "Zumo de Cierre y Zumo Pants." }], catalogo())).toEqual([]);
  });

  it("con la nota escrita como la de la tienda: «si no ha dicho el producto» y «se mencionan solo si preguntan»", () => {
    const real =
      "Si no ha dicho el producto (saluda, pide información o solo dice una talla), se nombran SIEMPRE estas cuatro cosas y se pregunta cuál le interesa: 1) pañales Zumo de cierre, " +
      "2) pañales Zumo Pants (tipo pantaloncito), 3) combos de pañales con toallitas, 4) la promoción de toallitas Zumo, con lo que trae y su precio. Los combos y la promoción no se dejan " +
      "por fuera. Kiwi y el fular se mencionan solo si preguntan o si hacen falta después. En ese mensaje no se pregunta talla ni peso.\n" +
      "Si responde pañales, de cierre o Pants: se le manda de una vez la lista con tallas.\nEstá caro: la opción más económica que le sirva. No se prometen descuentos.";
    const deLaTienda = productosDelPrimerMensaje([{ id: 65, titulo: "Cómo atender y vender", contenido: real }], catalogo());
    expect(renglonesDelPrimerMensaje(deLaTienda).map((r) => r.texto)).toEqual(LISTA);
  });

  it("cada renglón pasa la guardia", () => {
    for (const r of LISTA) expect(tipos(r, ctx()), r).toEqual([]);
  });

  it("completa se queda como la escribió; incompleta o con la otra marca, sale la armada", () => {
    const r = renglonesDelPrimerMensaje(productosDelPrimerMensaje([NOTA], catalogo()));
    const buena = `¡Hola! Con gusto.\n${LISTA.join("\n")}\n¿Cuál le interesa?`;
    expect(conLaListaDelPrimerMensaje(buena, r, ctx())).toBe(buena);
    const esperada = `¡Hola!\n${LISTA.join("\n")}\n¿Cuál le interesa?`;
    expect(conLaListaDelPrimerMensaje("¡Hola! Tenemos pañales Zumo de cierre y toallitas. ¿Qué busca?", r, ctx())).toBe(esperada);
    expect(conLaListaDelPrimerMensaje(`¡Hola!\n${LISTA.join("\n")}\n• Pañales Kiwi: a $35.00\n¿Cuál le interesa?`, r, ctx())).toBe(esperada);
  });

  it("qué cuenta como saludo sin decir qué busca", () => {
    for (const t of ["Hola", "¡Hola! Quiero más información.", "Buenas tardes, precio de los pañales por favor"]) expect(esSaludoGeneral(t), t).toBe(true);
    for (const t of ["Hola, precio de los Zumo Pants", "Hola, ¿hacen envíos a Colón?", "Hola, mi bebé pesa 16 libras", "¿tienen toallitas?", ""]) expect(esSaludoGeneral(t), t).toBe(false);
  });

  const mundo = (contenido = NOTA.contenido): Mundo => {
    const m = crearMundo();
    m.odoo.defs = [...m.odoo.defs, DEF_TALLAS_DE_HOY];
    m.odoo.manejadores.tallas_de_hoy = () => ({ productos: productos(), agotados: AGOTADOS });
    m.odoo.rawConfig = { ...(m.odoo.rawConfig as object), conocimiento_fijo: [{ ...NOTA, contenido }] };
    return m;
  };

  it("de punta a punta: el modelo la deja incompleta y a la clienta le llega entera", async () => {
    const m = mundo();
    m.guion([{ texto: "¡Hola! Tenemos pañales Zumo de cierre, Zumo Pants y toallitas. ¿Qué busca?" }]);
    await m.conversar("Hola, quiero más información");
    const texto = m.canal.textos.join("\n");
    for (const r of LISTA) expect(texto).toContain(r);
    expect(texto).not.toMatch(/kiwi|fular/i);
    expect(JSON.stringify(m.modelo.doGenerateCalls[0].prompt)).toContain("<primer_mensaje>");
  });

  it("si nombró un producto, no se le suelta la lista", async () => {
    const m = mundo();
    m.guion([{ texto: "Los Zumo Pants están a $55.00 la caja. ¿Cuánto pesa su bebé?" }]);
    await m.conversar("Hola, me interesan los Zumo Pants");
    expect(m.canal.textos.join("\n")).not.toContain("Promo Wipes");
    expect(JSON.stringify(m.modelo.doGenerateCalls[0].prompt)).not.toContain("<primer_mensaje>La clienta");
  });
});

describe("falla 8: el combo junto al precio de la caja", () => {
  const FRASE = "También lo tenemos en el Combo Zumo Cierre + Wipes, a $85.00.";
  const T = "Los Zumo de cierre talla M están a $50.00 la caja.";

  it("sale aunque el saludo ya haya nombrado los combos; no se repite con la misma talla", () => {
    expect(conElComboDeLaTalla(T, catalogo(), [LISTA.join("\n")])).toBe(`${T} ${FRASE}`);
    expect(conElComboDeLaTalla(T, catalogo(), [`Los Zumo de cierre talla S están a $50.00. ${FRASE}`])).toBe(`${T} ${FRASE}`);
    expect(conElComboDeLaTalla(T, catalogo(), [`${T} ${FRASE}`])).toBe(T);
  });

  it("con el precio en el renglón de abajo y con varias tallas en uno", () => {
    expect(conElComboDeLaTalla("*Zumo de cierre talla M*\nCaja de 144 pañales: $50.00\n¿Se la preparo?", catalogo(), [])).toContain(FRASE);
    expect(conElComboDeLaTalla("Los Zumo de cierre en tallas RN, S y M están a $50.00.", catalogo(), [])).toContain(FRASE);
  });

  it("sin combo (XL y XXL de cierre) o con la talla agotada, nada", () => {
    const xl = "Los Zumo de cierre talla XL están a $45.00 la caja.";
    expect(conElComboDeLaTalla(xl, catalogo(), [])).toBe(xl);
    expect(conElComboDeLaTalla(T, catalogo(["cierre M"]), [])).toBe(T);
  });
});
