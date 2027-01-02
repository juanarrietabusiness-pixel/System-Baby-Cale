/**
 * Examen de Caleb, ronda 3 (2027-01-02; pedido del dueño). Cinco cosas, todas en código:
 *   1. Tallas: no ofrecer talla ni decir «es ideal» sin saber el peso, y no comparar con otras marcas sin dato.
 *   2. Precio: contestar solo lo que preguntó y explicar la diferencia entre el combo y lo cotizado suelto.
 *   3. Yappy: el pago no va al número del chat.
 *   4. (El correo solo para la factura se prueba en Odoo y en `permiso-correo.test.ts`.)
 *   5. Sin transferencia por cuenta propia, sin «promoción especial hoy» y siempre de usted.
 * Productos, marcas y precios de prueba (inventados), con la forma de las fichas de Odoo.
 */
import { describe, expect, it } from "vitest";
import { preguntaSiEsUnRobot } from "../../src/dcasa/intencion";
import { crearMundo } from "../helpers/mundo";
import { sePresentaSolo } from "../../src/motor/conversacion";
import { normalizarConfig } from "../../src/config";
import { comparaOtraMarca, deUsted, ofreceTransferencia, pagoAlNumeroDelChat, pagoAlRecibir, pideTransferencia, preguntaSiPagaAEsteNumero, sinTransferenciaEnLaLista, sinUrgencias, tutea, urgenciaSinFecha } from "../../src/dcasa/candados";
import { notaDeSoloLoQuePregunto, notaDelComboYLoCotizado, notaDelEnvioPreguntado, notaDelNumeroDelChat, preguntaAlgoConcreto } from "../../src/dcasa/nota-de-la-pregunta";
import { buscaParaAdulto, comparaConOtraMarca, notasDeLaTalla, topeDePeso } from "../../src/dcasa/nota-de-la-talla";
import { pesosDelTexto } from "../../src/dcasa/peso";
import { analizar, repararConElCatalogo, type ContextoRevision, type TallaPorPeso } from "../../src/dcasa/salvaguardas";
import { CatalogoVisto, preciosDelCatalogo } from "../../src/motor/catalogo";

const PESOS: Record<string, string> = { RN: "4–11 lbs / 2–5 kg", S: "6–13 lbs / 3–6 kg", M: "8–19 lbs / 4–9 kg", L: "19–31 lbs / 9–14 kg", XL: "26–37.5 lbs / 12–17 kg", XXL: "+33 lbs / +15 kg" };
const variante = (t: string, caja: number, precio: number, agotada = false, rango = PESOS[t]) => ({
  opcion: `${t} · ${rango.split(" / ")[1]} · ${caja} pañales`,
  precio,
  precio_texto: `$${precio.toFixed(2)}`,
  disponibilidad: agotada ? "agotado" : "disponible",
  presentacion: `Pañal Zumo Talla ${t} — caja de ${caja} (${rango})`,
});
const productos = (agotadas: string[] = []) => [
  { nombre: "PAÑALES ZUMO DE CIERRE", codigo: "", precio: 50, variantes: [variante("RN", 160, 50), variante("S", 160, 50), variante("M", 144, 50, agotadas.includes("cierre M")), variante("XL", 112, 45, false, "26–55 lbs / 12–25 kg")] },
  { nombre: "PAÑALES ZUMO PANTS", codigo: "", precio: 55, variantes: [variante("L", 160, 55), variante("XL", 160, 55), variante("XXL", 160, 55, agotadas.includes("pants XXL"))] },
];
const catalogo = (agotadas?: string[]) => {
  const v = new CatalogoVisto();
  v.anotar("tallas_de_hoy", { productos: productos(agotadas), agotados: [] });
  return v.vista();
};
const ctx = (tp?: Partial<TallaPorPeso>, mas: Partial<ContextoRevision> = {}, agotadas?: string[]): ContextoRevision => {
  const c = catalogo(agotadas);
  return { preciosProducto: new Set(), cifrasConocidas: new Set(preciosDelCatalogo(c)), cifrasDeProducto: new Set(), catalogo: c, ...(tp ? { tallaPorPeso: { pesos: [], delCliente: [], ...tp } } : {}), ...mas };
};
const tipos = (t: string, c: ContextoRevision) => analizar(t, c).graves.map((g) => g.tipo);

describe("1. tallas: la guardia", () => {
  it("«es ideal» sin saber el peso se frena aunque la talla la haya pedido ella, y sale su rango con la pregunta del peso", () => {
    const c = ctx({ delCliente: ["XL"] });
    for (const t of ["Perfecto, con menos de 45 libras la XL de Zumo Pants es ideal para ella.", "La talla XL de los Zumo Pants le queda perfecta.", "La XL de Zumo Pants es la indicada."]) {
      expect(tipos(t, c), t).toContain("talla_sin_peso");
    }
    const reparado = repararConElCatalogo("Perfecto, con menos de 45 libras la XL de Zumo Pants es ideal para ella. La caja trae 160 pañales a $55.00.", c);
    expect(reparado).toMatch(/La talla XL[^.]* de PAÑALES ZUMO PANTS es para 26–37\.5 lb[^.]*\. ¿Cuánto pesa su bebé\?/);
    expect(reparado).not.toMatch(/ideal/);
  });

  it("prepararle la que pidió, o decir para qué peso es, no es afirmar que es la suya", () => {
    const c = ctx({ delCliente: ["XL"] });
    expect(tipos("Con gusto le preparo la talla XL de los Zumo Pants.", c)).toEqual([]);
    expect(tipos("La talla XL de los Zumo Pants es para bebés de 26 a 37.5 lb.", c)).toEqual([]);
    expect(tipos("Si pesa entre 26 y 37.5 lb, la XL de Zumo Pants le queda bien.", c)).toEqual([]);
  });

  it("proponerle una talla que no pidió, sin el peso, se frena: sale la pregunta del peso", () => {
    const c = ctx({ delCliente: ["M"] });
    expect(tipos("¿Le preparo la talla S de los Zumo de cierre?", c)).toContain("talla_sin_peso");
    const reparado = repararConElCatalogo("Para recomendarle la talla correcta, ¿cuánto pesa su bebé? ¿Le preparo la talla S de los Zumo de cierre?", c);
    expect(reparado).toBe("Para recomendarle la talla correcta, ¿cuánto pesa su bebé?");
  });

  it("decirle cuál sigue más adelante no es ofrecerle hoy una talla de otro peso", () => {
    const c = ctx({ pesos: pesosDelTexto("pesa 18 libras"), delCliente: ["M", "L"], recienDado: true });
    expect(tipos("Cuando su bebé llegue a las 19 libras, la talla L de Zumo Pants le va a quedar perfecta.", c)).toEqual([]);
    expect(tipos("El próximo pedido puede ser la L de Zumo Pants.", c)).toEqual([]);
    // Hoy sí se le avisa, como siempre.
    expect(tipos("Le preparo la talla L de los Zumo Pants.", c)).toContain("talla_pedida_de_otro_peso");
  });

  it("con el equipo llevando el chat, el aviso de la talla no ofrece otro producto ni pregunta si se lo prepara", () => {
    const tp = { pesos: pesosDelTexto("pesa 18 libras"), delCliente: ["L"], recienDado: true };
    const hecho = (mas: Partial<ContextoRevision>) => analizar("Le preparo la talla L de los Zumo Pants.", ctx(tp, mas)).graves.find((g) => g.tipo === "talla_pedida_de_otro_peso")?.hecho;
    expect(hecho({})).toMatch(/le quedaría grande\. Por su peso le sirve .* ¿Se la preparo\?$/);
    expect(hecho({ llevaElEquipo: true })).toMatch(/le quedaría grande\.$/);
  });

  it("comparar con otra marca se frena; comparar dos tallas de aquí, no", () => {
    const c = ctx({ pesos: pesosDelTexto("pesa 41 libras"), delCliente: ["XXL"] }, { dijoLaClienta: "Uso otra marca talla 7, no sé si el de ustedes sería parecido, más grande o más pequeño." });
    for (const t of ["La talla 7 de esa marca es bastante más grande.", "Entre esa talla y la otra marca no hay gran diferencia.", "Es el siguiente tamaño después del 7 que usa.", "Vendría siendo igual."]) {
      expect(tipos(t, c), t).toContain("compara_otra_marca");
    }
    expect(repararConElCatalogo("La talla 7 de esa marca es bastante más grande.", c)).toBe("De otras marcas no tengo la medida: aquí la talla se escoge por el peso del bebé.");
    expect(comparaOtraMarca("La XL es más grande que la L.", true)).toBe(false);
    expect(comparaOtraMarca("La XL es más grande.", false)).toBe(false);
  });
});

describe("1. tallas: la nota del turno", () => {
  const base = { catalogo: catalogo(["cierre M", "pants XXL"]), marca: "Tienda Prueba" };

  it("un tope no es el peso", () => {
    expect(topeDePeso("No llega ni a 45 libras, es flaquita.")).toBe("no llega ni a 45 libras");
    expect(topeDePeso("pesa menos de 30 lb")).toBe("menos de 30 lb");
    expect(topeDePeso("pesa 30 libras")).toBeNull();
    const [nota] = notasDeLaTalla({ ...base, loQueDijo: "No llega ni a 45 libras, es flaquita.", pesos: [] });
    expect(nota).toMatch(/dio un tope \(«no llega ni a 45 libras»\).*no digas que es «ideal».*pregúntale cuánto pesa exactamente/s);
    // Con el peso ya dicho, el tope no cambia nada.
    expect(notasDeLaTalla({ ...base, loQueDijo: "No llega ni a 45 libras.", pesos: pesosDelTexto("pesa 30 libras") })).toEqual([]);
  });

  it("compara con la talla de otra marca: por el peso, sin equivalencias", () => {
    expect(comparaConOtraMarca("Ahorita uso otra marca talla 7, no sé si el de ustedes sería parecido")).toBe(true);
    expect(comparaConOtraMarca("Ella usa talla 3; eso vendría siendo M, creo.")).toBe(true);
    expect(comparaConOtraMarca("Quiero 3 cajas de la talla M")).toBe(false);
    expect(comparaConOtraMarca("Son para 7 libras")).toBe(false);
    // Sin nombrar el producto: la talla que dice, donde esté agotada.
    const sinPeso = notasDeLaTalla({ ...base, loQueDijo: "Ella usa talla 3; eso vendría siendo M, creo.", pesos: [] });
    expect(sinPeso.join(" ")).toMatch(/Hoy está agotada la talla M[^.]* de PAÑALES ZUMO DE CIERRE.*no le propongas otra talla; pregúntale cuánto pesa/s);
    expect(sinPeso.join(" ")).toMatch(/No tienes el dato de cómo tallan otras marcas.*pregúntale cuánto pesa para confirmarla/s);
  });

  it("la talla de su peso en el producto que pidió está agotada: lo dice y da lo que sí hay, con su precio", () => {
    // No dice la marca («el Pants XXL»): basta la palabra que es solo de ese producto.
    const notas = notasDeLaTalla({ ...base, loQueDijo: "Uso otra marca talla 7. ¿El Pants XXL sería parecido?", pesos: pesosDelTexto("es para 41 libras") });
    expect(notas[0]).toMatch(/Hoy está agotada la talla XXL[^.]* de PAÑALES ZUMO PANTS: díselo claro/);
    expect(notas[0]).toMatch(/Para 41 lb \(18\.6 kg\) hoy sí hay: PAÑALES ZUMO DE CIERRE, talla XL \(26–55 lb[^)]*\): caja de 112, a \$45\.00/);
    expect(notas[1]).toMatch(/con 41 lb \(18\.6 kg\), cuál le corresponde con su rango de peso/);
  });

  it("buscaba pañales de adulto: se aclara y no se sigue la venta", () => {
    expect(buscaParaAdulto("Ah, gracias. Yo creía que eran para adulto.", base.catalogo)).toBe(true);
    expect(buscaParaAdulto("Son para mi bebé", base.catalogo)).toBe(false);
    const [nota, ...mas] = notasDeLaTalla({ ...base, loQueDijo: "Yo creía que eran para adulto.", pesos: [] });
    expect(nota).toMatch(/solo se venden para bebé.*no le preguntes el peso/s);
    expect(mas).toEqual([]);
  });

  it("sin nada de eso, no hay nota", () => {
    expect(notasDeLaTalla({ ...base, loQueDijo: "Quiero la talla S de los Zumo de cierre", pesos: [] })).toEqual([]);
  });
});

describe("2. precio: contestar solo lo que preguntó", () => {
  it("una pregunta concreta no es pedir la lista", () => {
    expect(preguntaAlgoConcreto("¿Cuántos vienen en una caja?\n¿Y más o menos para cuánto tiempo alcanza?")).toBe(true);
    expect(preguntaAlgoConcreto("¿Qué tallas tienen?")).toBe(false);
    expect(preguntaAlgoConcreto("Me da los precios de los pañales?")).toBe(false);
    expect(preguntaAlgoConcreto("Hola, buenas")).toBe(false);
    expect(notaDeSoloLoQuePregunto(false)).toMatch(/SOLO eso.*No le listes el catálogo.*pregúntale cuánto pesa/s);
    expect(notaDeSoloLoQuePregunto(true)).not.toMatch(/pregúntale cuánto pesa/);
  });

  it("pregunta por el combo con una cotización ya armada: la diferencia entre las dos", () => {
    const antes = ["Perfecto. Su pedido: • 1 × Pañales Zumo de Cierre RN: $50.00 • 1 × Promo Wipes Zumo: $40.00 Subtotal: $90.00"];
    expect(notaDelComboYLoCotizado("Ese combo de 85, ¿cuántos pañales trae y cuántas toallitas?", antes)).toMatch(/la diferencia con lo que ya se le cotizó.*cuál de las dos prefiere/s);
    expect(notaDelComboYLoCotizado("Ese combo de 85, ¿cuántos pañales trae?", ["¿Cuánto pesa su bebé?"])).toBe("");
    expect(notaDelComboYLoCotizado("¿Cuántos pañales trae la caja?", antes)).toBe("");
  });
});

describe("3. el pago no va al número del chat", () => {
  it("lo ve en lo que pregunta la clienta y en lo que contesta el asistente", () => {
    const pregunta = "¿El Yappy se lo mando a este mismo número?";
    expect(preguntaSiPagaAEsteNumero(pregunta)).toBe(true);
    expect(preguntaSiPagaAEsteNumero("¿A este número le escribo mañana?")).toBe(false);
    expect(notaDelNumeroDelChat(pregunta)).toMatch(/el pago no va a este número/);
    for (const t of ["Sí, el Yappy va a este mismo número.", "Puede hacer el pago a este número de WhatsApp.", "Mande el Yappy al número de esta conversación."]) {
      expect(pagoAlNumeroDelChat(t), t).toBe(true);
    }
    // Sin palabra de pago, cuenta si ella acaba de preguntarlo.
    expect(pagoAlNumeroDelChat("Sí, va al mismo número que está en esta conversación.")).toBe(false);
    expect(pagoAlNumeroDelChat("Sí, va al mismo número que está en esta conversación.", true)).toBe(true);
    // Negarlo es lo correcto; y el comprobante sí se manda por el chat.
    expect(pagoAlNumeroDelChat("El pago no se manda a este número del chat.")).toBe(false);
    expect(pagoAlNumeroDelChat("Cuando pague, envíeme la captura del comprobante a este mismo chat.")).toBe(false);
  });

  it("la guardia lo frena y deja lo correcto", () => {
    const c = ctx(undefined, { dijoLaClienta: "¿El Yappy se lo mando a este mismo número?" });
    expect(tipos("Sí, va al mismo número que está en esta conversación.", c)).toEqual(["pago_al_numero_del_chat"]);
    expect(repararConElCatalogo("Sí, va al mismo número que está en esta conversación. Cuando pague me envía el comprobante por aquí.", c)).toBe(
      "El pago no se manda a este número del chat. Cuando pague me envía el comprobante por aquí.",
    );
  });
});

describe("5. sin transferencia por cuenta propia, sin urgencias y de usted", () => {
  it("la transferencia sale de la lista de formas de pago", () => {
    expect(sinTransferenciaEnLaLista("Puede pagar con Yappy, tarjeta o transferencia.")).toBe("Puede pagar con Yappy o tarjeta.");
    expect(sinTransferenciaEnLaLista("Aceptamos Yappy o transferencia bancaria.")).toBe("Aceptamos Yappy.");
    expect(sinTransferenciaEnLaLista("El pago es por transferencia o Yappy.")).toBe("El pago es por Yappy.");
    const c = ctx();
    expect(analizar("Puede pagar con Yappy, tarjeta o transferencia.", c)).toEqual({ limpio: "Puede pagar con Yappy o tarjeta.", graves: [] });
  });

  it("ofrecerla sola se frena; si ella la pidió o hay datos de transferencia configurados, no", () => {
    expect(tipos("También puede hacer una transferencia si le queda mejor.", ctx())).toEqual(["ofrece_transferencia"]);
    expect(tipos("También puede hacer una transferencia si le queda mejor.", ctx(undefined, { dijoLaClienta: "¿Puedo pagar por transferencia?" }))).toEqual([]);
    expect(tipos("También puede hacer una transferencia si le queda mejor.", ctx(undefined, { datosTransferencia: "Banco Uno, cuenta de ahorros 00-11-22" }))).toEqual([]);
    expect(analizar("Puede pagar con Yappy, tarjeta o transferencia.", ctx(undefined, { dijoLaClienta: "aceptan transferencia?" })).limpio).toMatch(/transferencia/);
    expect(ofreceTransferencia("La transferencia la coordina una vendedora.")).toBe(false);
    expect(ofreceTransferencia("No ofrecemos transferencia.")).toBe(false);
    expect(pideTransferencia("me pasa el número de cuenta")).toBe(true);
    expect(pideTransferencia("le pago por yappy")).toBe(false);
  });

  it("la urgencia sin fecha se quita y la promoción queda", () => {
    expect(sinUrgencias("Tenemos una promoción especial hoy: 1,040 toallitas por $40.00.")).toBe("Tenemos una promoción especial: 1,040 toallitas por $40.00.");
    expect(sinUrgencias("La promo de toallitas está a $40.00 por tiempo limitado.")).toBe("La promo de toallitas está a $40.00.");
    expect(sinUrgencias("Hoy tenemos una promoción de toallitas a $40.00, solo por hoy.")).toBe("Tenemos una promoción de toallitas a $40.00.");
    expect(sinUrgencias("Y hoy tenemos una promoción de toallitas.")).toBe("Y tenemos una promoción de toallitas.");
    expect(sinUrgencias("La promoción vale hasta el 15 de enero.")).toBe("La promoción vale hasta el 15 de enero.");
    expect(sinUrgencias("Si paga antes de la 1 p. m., le llega hoy mismo.")).toBe("Si paga antes de la 1 p. m., le llega hoy mismo.");
    expect(urgenciaSinFecha("Es la última oportunidad.")).toBe(true);
    expect(urgenciaSinFecha("La promo de toallitas está a $40.00.")).toBe(false);
    expect(tipos("Es la última oportunidad para llevarla.", ctx())).toContain("urgencia_sin_fecha");
  });

  it("de usted, siempre: lo más común del tuteo se pasa a usted", () => {
    const pares: [string, string][] = [
      ["Perfecto, Ana. Apenas nos llegue la talla M te aviso y te los envío.", "Perfecto, Ana. Apenas nos llegue la talla M le aviso y se los envío."],
      ["¿Cuánto pesa tu bebé? Así te confirmo la talla.", "¿Cuánto pesa su bebé? Así le confirmo la talla."],
      ["No te preocupes, con gusto te ayudo a elegir bien.", "No se preocupe, con gusto le ayudo a elegir bien."],
      ["¿Quieres que te la prepare? Dime tu barriada.", "¿Quiere que se la prepare? Dígame su barriada."],
      ["Es para ti y para tus bebés; cuando puedas me avisas.", "Es para usted y para sus bebés; cuando puedas me avisa."],
      ["Tú decides, estoy contigo.", "Usted decide, estoy con usted."],
    ];
    for (const [tu, usted] of pares) expect(deUsted(tu), tu).toBe(usted);
    // Lo que ya va de usted, los nombres y lo que dijo la clienta entre comillas no cambian.
    for (const t of ["Con gusto le ayudo. ¿Cuánto pesa su bebé?", "Los pañales Nateen vienen en caja de 160.", "Usted dijo «te pago el viernes»: ese día le escribo.", "Water Wipes, té de manzanilla y tutú."]) {
      expect(deUsted(t), t).toBe(t);
    }
    expect(tutea("¿Cuánto pesa tu bebé?")).toBe(true);
    expect(tutea("¿Cuánto pesa su bebé?")).toBe(false);
    expect(analizar("Listo, te aviso apenas llegue.", ctx(undefined, { tratoDeUsted: true })).limpio).toBe("Listo, le aviso apenas llegue.");
    // Lo que escribe una persona del equipo no se toca; y una tienda que tutea (`trato_de_usted` apagado), tampoco.
    expect(analizar("Listo, te aviso apenas llegue.", ctx(undefined, { tratoDeUsted: true, escribePersona: true })).limpio).toBe("Listo, te aviso apenas llegue.");
    expect(analizar("Listo, te aviso apenas llegue.", ctx()).limpio).toBe("Listo, te aviso apenas llegue.");
    expect(normalizarConfig({}).trato_de_usted).toBe(true);
    expect(normalizarConfig({ trato_de_usted: false }).trato_de_usted).toBe(false);
  });
});

describe("2. el combo contra lo cotizado suelto: la diferencia se puede decir", () => {
  const combo = (nombre: string, precio: number) => ({ nombre, codigo: "", precio, precio_texto: `$${precio.toFixed(2)}` });
  const CC = combo("COMBO ZUMO CIERRE + WIPES", 85);
  const W = " + caja de 960 toallitas (12 paquetes de 80)";
  const conCombos = () => {
    const v = new CatalogoVisto();
    v.anotar("tallas_de_hoy", {
      productos: [
        { nombre: "PAÑALES ZUMO DE CIERRE", codigo: "", precio: 50, variantes: [{ ...variante("RN", 160, 50), combo_sugerido: CC }, { ...variante("S", 160, 50), combo_sugerido: CC }] },
        { nombre: "COMBO ZUMO CIERRE + WIPES", codigo: "", precio: 85, variantes: ["RN", "S"].map((t) => ({ ...variante(t, 160, 85), presentacion: `Pañal Zumo Talla ${t} — caja de 160 (${PESOS[t]})${W}` })) },
        { nombre: "WATER WIPES ZUMO", codigo: "", precio: 45, precio_texto: "$45.00", disponibilidad: "disponible", presentacion: "caja de 960 toallitas", combo_sugerido: combo("PROMO WIPES ZUMO 1,040", 40) },
        { nombre: "PROMO WIPES ZUMO 1,040", codigo: "", precio: 40, precio_texto: "$40.00", disponibilidad: "disponible", presentacion: "caja de 960 toallitas + paquete de 80 de regalo" },
      ],
      agotados: [],
    });
    const c = v.vista();
    return { preciosProducto: new Set<number>(), cifrasConocidas: new Set([...preciosDelCatalogo(c), 90]), cifrasDeProducto: new Set<number>(), catalogo: c } as ContextoRevision;
  };

  const BUENA =
    "El combo de $85.00 trae una caja de 160 pañales Zumo de Cierre + Water Wipes Zumo (960 toallitas en 12 paquetes).\n\nComparado con lo que cotizó: la caja sola de RN es $50.00 (160 pañales) y la promo de toallitas es $40.00 (1,040 toallitas: 960 + 80 de regalo). Con el combo ahorra $5.00 y pierde las 80 toallitas de regalo. ¿Cuál de las dos opciones prefiere?";

  it("la comparación correcta pasa entera: el precio de la caja sola, lo que trae la promo y la diferencia exacta", () => {
    expect(analizar(BUENA, conCombos()).graves).toEqual([]);
  });

  it("los borradores correctos que el examen frenó: el ahorro que ya era una cifra conocida y la lista de lo suelto", () => {
    const c = conCombos();
    // En la conversación, $5.00 ya era una cifra conocida (lo que cuesta un envío): el ahorro exacto igual queda respaldado.
    const conEnvio = { ...c, cifrasConocidas: new Set([...c.cifrasConocidas, 5]) };
    const uno =
      "El combo de $85.00 trae una caja de 160 pañales Zumo de Cierre + Water Wipes Zumo (960 toallitas en 12 paquetes).\n\nComparándolo con lo que cotizamos: el combo tiene los 160 pañales + 960 toallitas por $85.00, mientras que comprados sueltos serían 160 pañales ($50.00) + la promo de Wipes ($40.00) por $90.00. Con el combo se ahorra $5.00 y no lleva el paquete de 80 de regalo.\n\n¿Cuál prefiere?";
    expect(analizar(uno, conEnvio).graves).toEqual([]);
    const dos =
      "El Combo Zumo Cierre + Wipes talla RN a $85.00 trae: 160 pañales + 960 toallitas (caja completa de Water Wipes Zumo).\n\nLo que ya cotizó ($90.00) trae los 160 pañales solos ($50.00) + la promo de toallitas con 1,040 toallitas y regalo ($40.00). Con el combo, tendría todo junto en una sola compra a $85.00. ¿Cuál de los dos le conviene más?";
    expect(analizar(dos, c).graves).toEqual([]);
  });

  it("lo que sigue frenado: el regalo de la promo puesto en el combo y una diferencia que no cuadra", () => {
    const c = conCombos();
    expect(tipos("El Combo Zumo Cierre + Wipes talla RN trae 160 pañales y 1,040 toallitas a $85.00.", c)).toContain("cantidad_de_otra_talla");
    expect(tipos("El combo de $85.00 trae 160 pañales y 1,040 toallitas (960 + 80 de regalo).", c)).toContain("cantidad_de_otra_talla");
    expect(repararConElCatalogo("El combo de $85.00 trae 160 pañales y 1,040 toallitas (960 + 80 de regalo). ¿Cuál prefiere?", c)).toBe("¿Cuál prefiere?");
    expect(repararConElCatalogo("El combo de $85.00 en talla RN trae 160 pañales y 1,040 toallitas (960 + 80 de regalo). ¿Cuál prefiere?", c)).toMatch(/^COMBO ZUMO CIERRE \+ WIPES trae: Pañal Zumo Talla RN — caja de 160 \(4–11 lbs \/ 2–5 kg\) \+ caja de 960 toallitas \(12 paquetes de 80\)\. ¿Cuál prefiere\?$/);
    expect(tipos(BUENA.replace("ahorra $5.00", "ahorra $7.00"), c)).toContain("precio_inventado");
    // Sin palabra de diferencia, una cifra que no es de nada sigue siendo inventada.
    expect(tipos("El combo de $85.00 y la caja de $50.00. También hay algo de $35.00.", c)).toContain("precio_inventado");
  });
});

describe("1. tallas: lo que faltaba tras la primera medición", () => {
  it("el peso de la talla de otra marca no es el peso del bebé", () => {
    expect(pesosDelTexto("Ahorita uso otra marca talla 7, que es para más de 39.5 lb. No sé si el de ustedes sería parecido.")).toEqual([]);
    expect(pesosDelTexto("Hola, es para 41 libras.").map((p) => p.lb)).toEqual([41]);
    expect(pesosDelTexto("Quiero la talla M para 16 libras").map((p) => p.lb)).toEqual([16]);
  });

  it("«la Pants XXL» agotada se frena aunque no diga la marca y otro producto sí tenga XXL", () => {
    const c = ctx({ pesos: pesosDelTexto("es para 41 libras") }, {}, ["pants XXL"]);
    c.catalogo!.productos.find((p) => /CIERRE/.test(p.nombre));
    expect(tipos("Con 41 libras, la que le corresponde es la Pants XXL (más de 33 lb), que trae 160 pañales.", c)).toContain("talla_agotada");
    expect(tipos("Con 41 libras le sirve la XL de cierre (26–55 lb).", c)).toEqual([]);
  });

  it("el producto sale del mensaje anterior de la clienta, aunque no diga la marca", () => {
    const notas = notasDeLaTalla({
      catalogo: catalogo(["pants XXL"]),
      marca: "Tienda Prueba",
      loQueDijo: "Ahorita uso otra marca talla 7, que es para más de 39.5 lb. No sé si el de ustedes sería parecido, más grande o más pequeño.",
      pesos: pesosDelTexto("es para 41 libras"),
      antes: ["¿Me puede mandar una foto del Pants XXL?", "Hola, es para 41 libras."],
    });
    expect(notas[0]).toMatch(/Hoy está agotada la talla XXL[^.]* de PAÑALES ZUMO PANTS: díselo claro.*Para 41 lb \(18\.6 kg\) hoy sí hay: PAÑALES ZUMO DE CIERRE, talla XL/s);
  });

  it("un combo que hoy no tiene talla para su peso no se le ofrece", () => {
    const combos = () => {
      const v = new CatalogoVisto();
      v.anotar("tallas_de_hoy", {
        productos: [...productos(["pants XXL"]), { nombre: "COMBO ZUMO PANTS + WIPES", codigo: "", precio: 90, variantes: [variante("L", 160, 90), variante("XL", 160, 90), variante("XXL", 160, 90, true)] }],
        agotados: [],
      });
      return v.vista();
    };
    const con = (lb: string, mas: Partial<ContextoRevision> = {}): ContextoRevision => {
      const c = combos();
      return { preciosProducto: new Set(), cifrasConocidas: new Set(preciosDelCatalogo(c)), cifrasDeProducto: new Set(), catalogo: c, tallaPorPeso: { pesos: pesosDelTexto(lb), delCliente: [], recienDado: true }, ...mas };
    };
    const t = "Para 40 libras le sirve la talla XL de cierre (26–55 lb): caja de 112 a $45.00. También tenemos un combo con toallitas que podría interesarle: pañales + toallitas a $90.00. ¿En qué barriada le entregamos?";
    expect(tipos(t, con("pesa 40 libras"))).toContain("talla_de_otro_peso");
    const reparado = repararConElCatalogo(t, con("pesa 40 libras"));
    expect(reparado).not.toMatch(/combo/i);
    expect(reparado).toMatch(/XL de cierre.*¿En qué barriada le entregamos\?$/s);
    // Con un peso para el que el combo sí tiene talla, o si ella preguntó por el combo, pasa.
    expect(tipos(t.replace("40 libras", "30 libras").replace("XL de cierre (26–55 lb): caja de 112 a $45.00", "L de Zumo Pants (19–31 lb): caja de 160 a $55.00"), con("pesa 30 libras"))).not.toContain("talla_de_otro_peso");
    expect(tipos(t, con("pesa 40 libras", { dijoLaClienta: "¿Y el combo con toallitas?" }))).not.toContain("talla_de_otro_peso");
  });

  it("darle la equivalencia de la otra marca («esa sería la M») se frena si ella comparó", () => {
    expect(comparaOtraMarca("Aquí en Zumo esa sería la M, pero esa talla se agotó.", true)).toBe(true);
    expect(comparaOtraMarca("La talla 3 equivale a la M.", true)).toBe(true);
    expect(comparaOtraMarca("Aquí en Zumo esa sería la M.", false)).toBe(false);
    expect(comparaOtraMarca("La M es para 8 a 19 lb.", true)).toBe(false);
  });

  it("al cambiar la talla por la de su peso, la oración que describía la otra se va con ella", () => {
    const c = ctx({ pesos: pesosDelTexto("pesa 15.3 libras"), recienDado: true });
    const reparado = repararConElCatalogo("Por ese peso le sirve la talla L de los Zumo Pants (19–31 lb). Trae 160 pañales en una sola caja. ¿En qué barriada le entregamos?", c);
    expect(reparado).not.toMatch(/Trae 160/);
    expect(reparado).toMatch(/¿En qué barriada le entregamos\?$/);
  });

  it("«Disculpa, …» al empezar pasa a «Disculpe, …»", () => {
    expect(deUsted("Disculpa, con Darién no podemos enviar por el momento.")).toBe("Disculpe, con Darién no podemos enviar por el momento.");
    expect(deUsted("Le pido una disculpa por la demora.")).toBe("Le pido una disculpa por la demora.");
  });
});

describe("«¿persona o robot?» se contesta con la verdad y no se pasa la conversación", () => {
  it("la pregunta se reconoce; pedir una persona no es esa pregunta", () => {
    for (const t of [
      "Una pregunta, en serio: ¿estoy hablando con una persona o con un robot?",
      "¿Eres un bot?",
      "¿usted es un robot o una persona?",
      "esto es automático?",
      "¿Me contesta una máquina?",
    ]) {
      expect(preguntaSiEsUnRobot(t), t).toBe(true);
    }
    for (const t of ["Quiero hablar con una persona", "no quiero hablar con un robot", "¿Tienen pañales talla M?", "persona", "Mi hijo tiene un robot de juguete"]) {
      expect(preguntaSiEsUnRobot(t), t).toBe(false);
    }
  });

  it("si el modelo quiere pasarla por esa pregunta, no va a Odoo, recibe que conteste él y «ya avisé a una vendedora» no sale", async () => {
    const m = crearMundo();
    m.guion([
      { llamadas: [{ nombre: "pasar_a_vendedora", args: { motivo: "La clienta pregunta si habla con una persona.", urgencia: "normal" } }] },
      { texto: "Soy Caleb, el asistente virtual de la tienda. Si prefiere, le paso con una persona del equipo. ¿Cuánto pesa su bebé?" },
    ]);
    await m.conversar("Una pregunta, en serio: ¿estoy hablando con una persona o con un robot?");
    expect(m.odoo.de("pasar_a_vendedora")).toHaveLength(0);
    expect(JSON.stringify((m.modelo.doGenerateCalls.at(-1)?.prompt ?? []).filter((p) => p.role === "tool"))).toContain("solo_pregunto_si_es_un_robot");
    expect(m.canal.textos.join("\n")).toContain("asistente virtual");
    expect(m.canal.textos.join("\n")).not.toContain("ya avisé a una vendedora");
    // No quedó en pausa: el siguiente mensaje se contesta.
    m.guion([{ texto: "Con 12 libras le sirve la talla M." }]);
    await m.conversar("pesa 12 libras");
    expect(m.canal.textos.join("\n")).toContain("Con 12 libras le sirve la talla M.");
  });

  it("si pide una persona, pasa como siempre", async () => {
    const m = crearMundo();
    m.guion([{ texto: "Con gusto." }]);
    await m.conversar("no quiero hablar con un robot, quiero una persona");
    expect(m.odoo.de("pasar_a_vendedora")).toHaveLength(1);
  });
});

describe("lo que mostraron las dos vueltas completas", () => {
  it("«para confirmarle que esa talla es la indicada, ¿cuánto pesa?» es una pregunta: no se frena (se perdía el seguimiento)", () => {
    const c = ctx({ delCliente: ["S"] });
    expect(tipos("Buenos días 👼🏻 Quedo pendiente de su consulta por los pañales Zumo de cierre talla S. Para confirmarle que esa talla es la indicada, ¿cuánto pesa su bebé?", c)).toEqual([]);
    expect(tipos("Retomo lo de los pañales Zumo de cierre talla S que conversamos. Para confirmar que sea la talla ideal para su bebé, ¿cuánto pesa actualmente?", c)).toEqual([]);
  });

  it("«con eso me confirma que la XL le sirve» y «si no llega a 45, está en el rango» sí se frenan sin saber el peso", () => {
    const c = ctx({ delCliente: ["XL"] });
    expect(tipos("Perfecto, con eso me confirma que la XL de Zumo Pants le sirve.", c)).toContain("talla_sin_peso");
    expect(tipos("Perfecto, con eso me confirma que la XL le sirve.", c)).toContain("talla_sin_peso");
    expect(tipos("Los Zumo Pants XL son para bebés de 26 a 37.5 libras, así que si no llega a 45, está en el rango.", c)).toContain("talla_sin_peso");
    // El rango en la misma oración (sin punto: un emoji en medio) no salva la afirmación.
    expect(tipos("Perfecto, con ese peso la XL de Zumo Pants le queda bien 👼🏻 Los Zumo Pants XL son para bebés de 26 a 37.5 libras, así que le van ideales.", c)).toContain("talla_sin_peso");
    expect(tipos("Perfecto, con eso confirmo que la XL de Zumo Pants es la indicada: es para bebés de 26 a 37.5 libras.", c)).toContain("talla_sin_peso");
    expect(tipos("Como su bebé no llega a 45 libras, esa talla XL de Zumo Pants le vendría bien, pero quisiera confirmar.", c)).toContain("talla_sin_peso");
    // El rango pegado a la afirmación dice para qué peso es, no que sea la suya.
    expect(tipos("La XL de Zumo Pants es ideal para bebés de 26 a 37.5 libras.", c)).not.toContain("talla_sin_peso");
    // Con condición sí se puede decir: no afirma que sea la suya.
    expect(tipos("Si pesa entre 26 y 37.5 libras, la XL de Zumo Pants le queda bien.", c)).not.toContain("talla_sin_peso");
    // Decir el rango, sin afirmar que es la suya, sigue pasando; y «le queda grande» no es ofrecerla.
    expect(tipos("Los Zumo Pants XL son para bebés de 26 a 37.5 libras.", c)).toEqual([]);
    expect(tipos("Si pesa menos de 26 libras, la XL de Zumo Pants le queda grande.", c)).not.toContain("talla_sin_peso");
  });

  it("repetir su pregunta sobre el número no es decir que el pago va a ese número", () => {
    expect(pagoAlNumeroDelChat("Sobre su pregunta de si el Yappy es a este mismo número, con gusto se lo aclaro.", true)).toBe(false);
    expect(pagoAlNumeroDelChat("Sí, el Yappy se manda a este mismo número.", true)).toBe(true);
  });

  it("nunca «paga cuando reciba»: la tienda cobra por adelantado", () => {
    for (const t of ["Paga cuando reciba su pedido en el enlace que le mandamos.", "Puede pagar al recibir.", "Le cancela al motorizado en la puerta.", "Se paga contra entrega."]) {
      expect(pagoAlRecibir(t), t).toBe(true);
    }
    for (const t of [
      "Apenas paga le enviamos su factura, y el motorizado solo llega a entregarle, sin cobrarle nada en la puerta.",
      "No se paga al recibir: trabajamos con pago por adelantado.",
      "No manejamos pago contra entrega.",
      "Cuando reciba su pedido, revise que la caja venga sellada.",
    ]) {
      expect(pagoAlRecibir(t), t).toBe(false);
    }
    expect(tipos("Con confianza: paga cuando reciba su pedido en el enlace que le mandamos.", ctx())).toContain("pago_al_recibir");
    expect(tipos("La entiendo 😊 Somos una tienda en línea aquí en Panamá y trabajamos con pago por adelantado. Apenas paga le enviamos su factura, y el motorizado solo llega a entregarle, sin cobrarle nada en la puerta. ¿Se lo preparo?", ctx())).toEqual([]);
  });

  it("presentarse con el nombre de la tienda también es presentarse (no se le pega otro saludo delante)", () => {
    expect(sePresentaSolo("Soy Baby Zumo Panamá, una tienda en línea de pañales y toallitas para bebé 👼🏻 ¿En qué le puedo ayudar?", "Zumito", "Baby Zumo Panamá")).toBe(true);
    expect(sePresentaSolo("Soy Zumito, de Baby Zumo Panamá.", "Zumito", "Baby Zumo Panamá")).toBe(true);
    expect(sePresentaSolo("En Baby Zumo Panamá vendemos pañales. ¿En qué le puedo ayudar?", "Zumito", "Baby Zumo Panamá")).toBe(false);
    expect(sePresentaSolo("Soy el asistente de Baby Zumo Panamá, una tienda en línea de pañales.", "Zumito", "Baby Zumo Panamá")).toBe(true);
    expect(sePresentaSolo("Le escribe el asistente virtual de Baby Zumo Panamá.", "Zumito", "Baby Zumo Panamá")).toBe(true);
    expect(sePresentaSolo("Soy de *Baby Zumo Panamá*, una tienda en línea de pañales y toallitas para bebé.", "Zumito", "Baby Zumo Panamá")).toBe(true);
    expect(sePresentaSolo("Con gusto. Le escribe Zumito 👼🏻", "Zumito", "Baby Zumo Panamá")).toBe(true);
    expect(sePresentaSolo("Claro, los pañales son de la marca Zumo. Soy feliz de ayudarle.", "Zumito", "Baby Zumo Panamá")).toBe(false);
    expect(sePresentaSolo("Soy Zumito", undefined, "Baby Zumo Panamá")).toBe(false);
  });

  it("el seguimiento también sabe que quedó abierta la pregunta del número (sus últimos mensajes, del más nuevo al más viejo)", () => {
    const ultimos = ["¿Se manda a este mismo número?", "Es para mandar la plata por Yappy.", "Sí, está correcto."];
    expect(notaDelNumeroDelChat(ultimos.join(" "))).toContain("NO");
    expect(notaDelNumeroDelChat(["Gracias", "¿Cuánto pesa la caja?", "Ok"].join(" "))).toBe("");
  });

  it("si pregunta por el envío, la nota manda a cotizarlo: el costo sale solo de la herramienta", () => {
    expect(notaDelEnvioPreguntado("¿Y hacen envíos a Santiago de Veraguas?")).toContain("cotizar_envio");
    expect(notaDelEnvioPreguntado("cuánto sale el delivery a Arraiján?")).toContain("cotizar_envio");
    expect(notaDelEnvioPreguntado("¿Qué precio tiene la caja en talla S?")).toBe("");
    expect(notaDelEnvioPreguntado("Envíenmelo a Santiago")).toBe("");
    expect(notaDelEnvioPreguntado("¿Se manda a este mismo número?")).toBe("");
    expect(notaDelEnvioPreguntado("¿Me envía el enlace para pagar?")).toBe("");
    expect(notaDelEnvioPreguntado("¿Entregan en Chitré?")).toContain("cotizar_envio");
  });

  it("un total de unidades que ninguna caja trae («son 1,120 en total») se frena; el que sí sale del catálogo, no", () => {
    const c = ctx();
    expect(tipos("Por ese precio lleva la caja de Zumo Pants más un paquete de regalo, son 1,120 en total.", c)).toContain("cantidad_inventada");
    expect(tipos("El total de su pedido es $1,120.00 con la caja incluida.", c)).not.toContain("cantidad_inventada");
    expect(tipos("Si lleva 3 cajas de Zumo Pants, son 480 en total.", c)).not.toContain("cantidad_inventada");
    expect(tipos("La caja de Zumo Pants trae 160 en total.", c)).not.toContain("cantidad_inventada");
  });
});
