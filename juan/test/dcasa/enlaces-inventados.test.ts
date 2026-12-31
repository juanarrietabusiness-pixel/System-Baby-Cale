// Conversaciones 755 y 770 (2026-12-31): Caleb escribió un enlace de pago inventado sin llamar a enlace_de_pago, y salió. La guardia solo
// frenaba los que «parecían» de pago; ahora es una lista cerrada: lo que devolvió el sistema en este turno y lo oficial de la tienda.
import { describe, expect, it } from "vitest";
import { confirmaElResumen, enlacesEn, enlacesFueraDeLista, enlacesOficiales, preguntaAlReves } from "../../src/dcasa/enlaces";
import { analizar, limpiarForma, quitarGraves, type ContextoRevision } from "../../src/dcasa/salvaguardas";
import { RegistroDelTurno, procesarResultado } from "../../src/motor/herramientas";
import { CONFIG_POR_DEFECTO } from "../../src/config";
import { revisarTextoEscrito } from "../../src/odoo-panel-revisar";
import { crearMundo, type Mundo } from "../helpers/mundo";

const SITIO = "https://dcasapty.com";
const REAL = `${SITIO}/mi-compra/2/${"0a1b2c3d".repeat(4)}`;
const DEL_770 = "https://pagosonline.babycalebpanama.com/checkout/S00209";
const DEL_755 = `${SITIO}/checkout/S00207`;
const RESUMEN =
  "Listo, le sumé el envío a la cotización.\n\nSu pedido S00209:\n• 1 × Cama Queen: $40.00\n• Envío a domicilio: Ancón: $4.00\n\n*Total: $44.00*\n\n¿Me confirma que todo está correcto (producto, envío y total)?";
const FRASE = `El total de su pedido (S00209) es $44.00, con el envío. Aquí confirma su dirección y paga en línea con Yappy o tarjeta: ${REAL} El enlace vale por 8 horas.`;
const LISTO = { estado: "listo", modo: "en_linea", enlace: REAL, cotizacion: "S00209", total: 44, total_texto: "$44.00", envio_incluido: true, frase_para_el_cliente: FRASE, instruccion: "Dale la frase tal cual." };
const TEXTO_770 = `Perfecto 🙌🏻 Ahí le envío el enlace para que confirme su dirección y pague:\n\n*Total a pagar: $44.00*\n\n[Enlace de pago](${DEL_770})\n\nEn ese enlace marca su casa en el mapa, completa sus datos y paga. ¡Listo!`;

function conHerramienta(m: Mundo, resultado: unknown = LISTO) {
  m.odoo.defs = [...m.odoo.defs, { nombre: "enlace_de_pago", descripcion: "El enlace para pagar su cotización.", parametros: { type: "object", properties: {} } }];
  m.odoo.manejadores.enlace_de_pago = () => resultado;
}

/** La conversación con el resumen ya mandado; `n` = cuántos textos había. */
async function conElResumen(resultado: unknown = LISTO) {
  const m = crearMundo();
  conHerramienta(m, resultado);
  m.odoo.manejadores.cotizar = () => ({ creada: true, cotizacion: "S00209", total: 44, lineas: [{ nombre: "Cama Queen", precio: 40 }], envio: { precio: 4 } });
  m.guion([{ llamadas: [{ nombre: "cotizar", args: { lineas: [{ codigo: "CAMA-Q-001", cantidad: 1 }] } }] }, { texto: RESUMEN }]);
  await m.conversar("quiero la cama, a Ancón");
  const n = m.canal.textos.length;
  expect(m.canal.textos.join("\n")).toContain("¿Me confirma");
  return { m, dicho: () => m.canal.textos.slice(n).join("\n") };
}

describe("los dos casos reales", () => {
  it.each([
    ["770: otro dominio", TEXTO_770, DEL_770],
    ["755: nuestro dominio, página que no existe", `¡Perfecto! Su total es $44.00. ¿Cómo le pago? Aquí tiene su enlace: ${DEL_755}`, DEL_755],
  ])("%s: sale el enlace de verdad, pedido por el código", async (_caso, borrador, inventado) => {
    const { m, dicho } = await conElResumen();
    m.guion([{ texto: borrador }]);
    await m.conversar("ok");
    expect(m.odoo.de("enlace_de_pago")).toHaveLength(1);
    expect(dicho()).toContain(REAL);
    expect(dicho()).not.toContain(inventado);
    expect(dicho()).not.toContain("checkout");
    expect(dicho()).not.toMatch(/c[oó]mo le pago/i);
  });

  it("si Odoo no da el enlace y el modelo insiste, no sale ninguno ni «en ese enlace marca su casa», y el equipo se entera", async () => {
    const { m, dicho } = await conElResumen({ estado: "sin_enlace", instruccion: "No des ningún enlace." });
    m.guion([{ texto: TEXTO_770 }, { texto: TEXTO_770 }, { texto: TEXTO_770 }]);
    await m.conversar("ok");
    expect(dicho()).toContain("El equipo le manda por aquí con qué pagar");
    expect(dicho()).not.toMatch(/https?:|checkout|enlace/i);
    expect(dicho()).not.toBe("");
    expect(m.odoo.de("registrar_pregunta_sin_respuesta").length).toBeGreaterThan(0);
  });
});

describe("lo que halló la revisión", () => {
  it.each([
    "Aquí está su enlace: _https://dcasapty.com/checkout/S00209_", "Enlace:dcasapty.com/checkout/S00209", "Con gusto, pague en dcasapty.com?pedido=S00209",
    "Con gusto, entre a pagosbabycaleb.co y pague allí", "Con gusto, pague aquí: [Pagar](/checkout/S00209)",
  ])("«%s»: no sale, sale el de verdad", async (texto) => {
    const { m, dicho } = await conElResumen();
    m.guion([{ texto }]);
    await m.conversar("¿me pasa el link?");
    expect(dicho()).toContain(REAL);
    expect(dicho()).not.toMatch(/checkout|\?pedido|pagosbaby/);
  });

  it.each([
    ["Listo, ya le hice el yappy", "¡Muchas gracias! Mándeme por favor la captura del comprobante."],
    ["ok, pago al recibir", "Trabajamos con pago por adelantado, señora."],
    ["Ok. ¿Si pago ahora me llega hoy?", "El equipo le confirma por aquí el día de su entrega."],
  ])("«%s» no es un sí: contesta el modelo y no se le cobra", async (dice, contesta) => {
    const { m, dicho } = await conElResumen();
    m.guion([{ texto: contesta }]);
    await m.conversar(dice);
    expect(m.odoo.de("enlace_de_pago")).toHaveLength(0);
    expect(dicho()).toContain(contesta.slice(0, 18));
  });

  it("dijo que sí y Odoo contesta otra cosa: sale su frase; y si no contesta, el equipo se entera", async () => {
    const con = async (r: unknown) => {
      const { m, dicho } = await conElResumen(r);
      m.guion([{ texto: "¡Perfecto! Con mucho gusto." }]);
      await m.conversar("ok");
      return { m, dicho: dicho() };
    };
    expect((await con({ estado: "falta_ubicacion", frase_para_el_cliente: "Marque su casa en el mapa, por favor." })).dicho).toContain("Marque su casa en el mapa");
    for (const r of [{ estado: "sin_enlace", instruccion: "No hay." }, null]) {
      const { m, dicho } = await con(r);
      expect(dicho).toContain("El equipo le manda por aquí con qué pagar");
      expect(JSON.stringify(m.odoo.de("registrar_pregunta_sin_respuesta"))).toContain("Mándale el enlace");
    }
  });

  it("lo bueno que contestó no se pierde, y un enlace de producto inventado no trae el de pago", async () => {
    const a = await conElResumen();
    a.m.guion([{ texto: `La cama viene sola, el colchón va aparte. Aquí está el enlace para pagar: ${DEL_755}` }]);
    await a.m.conversar("¿trae colchón? y mándeme el link");
    expect(a.dicho()).toContain("el colchón va aparte");
    expect(a.dicho()).toContain(REAL);
    const b = await conElResumen();
    b.m.guion([{ texto: `Tenemos la cama Queen y muchas más. Véalas en ${SITIO}/shop/camas-queen. Aceptamos Yappy y tarjeta.` }]);
    await b.m.conversar("¿qué más tienen?");
    expect(b.m.odoo.de("enlace_de_pago")).toHaveLength(0);
    expect(b.dicho()).toContain("Tenemos la cama Queen");
    expect(b.dicho()).not.toContain("camas-queen");
  });
});

describe("segunda revisión: a nadie se le manda a pagar sin su sí", () => {
  const CONTESTA = "Con gusto le ayudo, señora.";
  it.each([
    "no", "👎", "está muy caro", "cancele el pedido", "no me mande más enlaces", "déjeme pensarlo", "voy a consultarlo con mi esposo", "¿Hoy mismo llega?", "¿Es seguro pagar por ahí?",
    "Ya le pagué", "listo, ya hice el yappy", "ok, le pago el viernes", "por transferencia", "pago contra entrega", "¿aceptan efectivo?", "No, gracias, ya no lo quiero",
  ])("«%s»: aunque el modelo escriba, copie, anuncie o pida el enlace, no sale", async (dice) => {
    const PIDE = { llamadas: [{ nombre: "enlace_de_pago", args: {} }] };
    const t = `${CONTESTA} Aquí puede pagar su pedido: ${DEL_755}`;
    for (const guion of [
      [{ texto: t }, { texto: t }, { texto: t }],
      [{ texto: `${CONTESTA}\n\nAquí está el enlace para pagar:` }, { texto: `${CONTESTA}\n\nAquí está el enlace para pagar:` }],
      [PIDE, { texto: `${CONTESTA}\n\n${FRASE}` }, { texto: `${CONTESTA}\n\n${FRASE}` }],
    ]) {
      const { m, dicho } = await conElResumen();
      m.guion(guion);
      await m.conversar(dice);
      expect(dicho()).not.toMatch(/https?:|checkout|mi-compra|enlace para pagar/);
      expect(dicho()).toContain("Con gusto le ayudo");
    }
  });

  it.each([
    ["¿y si llevo dos?", "Le armo el total de las dos camas ahora mismo. ¿Le parece bien?"],
    ["quiero dos", "Le sumo la otra y le paso el total. ¿Está de acuerdo?"],
    ["¿y si llevo dos cuánto sería?", "Por dos camas el total sería $84.00 con el envío. ¿Le parece bien?"],
  ])("«%s» → «%s» → «sí»: no se le cobra el pedido viejo", async (pregunta, bot) => {
    const { m } = await conElResumen();
    m.guion([{ texto: bot }, { texto: bot }]);
    await m.conversar(pregunta);
    const n = m.canal.textos.length;
    m.guion([{ texto: "¡Perfecto! Con mucho gusto." }, { texto: "Le armo la cotización de las dos." }]);
    await m.conversar("sí");
    expect(m.canal.textos.slice(n).join("\n")).not.toContain("mi-compra");
    expect(m.canal.textos.slice(n).join("")).not.toBe("");
  });

  it("un «sí» que cita otro mensaje, o si cotizar falló en ese turno: el código no pone el enlace", async () => {
    const a = await conElResumen();
    a.m.guion([{ texto: "¡Perfecto! Con mucho gusto." }]);
    await a.m.escribir("sí", { cita: { id: "viejo", autor: "bot", texto: "¿Le aviso cuando llegue la talla 5?" } } as never);
    await a.m.pasar(16000);
    expect(a.m.odoo.de("enlace_de_pago")).toHaveLength(0);
    const b = await conElResumen();
    b.m.odoo.manejadores.cotizar = () => { throw new Error("caído"); };
    b.m.guion([{ llamadas: [{ nombre: "cotizar", args: { lineas: [{ codigo: "CAMA-Q-001", cantidad: 2 }] } }] }, { texto: "Un momento, por favor." }]);
    await b.m.conversar("sí");
    expect(b.m.odoo.de("enlace_de_pago")).toHaveLength(0);
  });

  it("lo que sí se le manda: pidió pagar, o el que ya tenía no le abre", async () => {
    for (const dice of ["¿cómo pago?", "mándeme el link", "quiero pagar", "no me abre", "a qué número le yappeo?", "todo bien, mándelo pues"]) {
      const { m, dicho } = await conElResumen();
      m.guion([{ texto: `Aquí puede pagar: ${DEL_755}` }]);
      await m.conversar(dice);
      expect(dicho(), dice).toContain(REAL);
    }
  });
});

describe("lo que escribe otro agente (POST /odoo/revisar)", () => {
  const revisar = (texto: string, autor: "agente" | "persona") => revisarTextoEscrito({ texto, canal: null, preciosOk: [], autor }, CONFIG_POR_DEFECTO).texto;
  it("ningún enlace de cobro inventado; uno de producto o de rastreo, sí; y una persona manda el suyo", () => {
    expect(revisar(`Con gusto le ayudo. Aquí puede pagar: ${DEL_755}`, "agente")).toBe("Con gusto le ayudo.");
    expect(revisar(`Con gusto le ayudo. Aquí puede pagar: ${DEL_770}`, "agente")).toBe("Con gusto le ayudo.");
    for (const u of [`${SITIO}/shop/panal-talla-4-12`, "https://rastreo.example.com/guia/123"]) expect(revisar(`Véalo aquí: ${u}`, "agente")).toContain(u);
    for (const u of ["https://bit.ly/abc", "https://babycaleb.com/c/S209", "yappy.link/abc"]) expect(revisar(`Con gusto le ayudo. Aquí puede pagar: ${u}`, "agente"), u).toBe("Con gusto le ayudo.");
    expect(revisar(`Aquí puede pagar: ${DEL_755}`, "persona")).toContain(DEL_755);
  });
});

describe("si ya confirmó el resumen, el código pone el enlace", () => {
  it.each(["ok", "si", "Si correcto\nPara enviar el dinero por yappy\nA este mismo número ?", "👍", "Sí, todo está correcto, gracias"])("«%s»: aunque el modelo no lo mencione", async (dice) => {
    const { m, dicho } = await conElResumen();
    m.guion([{ texto: "¡Perfecto! Con mucho gusto." }]);
    await m.conversar(dice);
    expect(m.odoo.de("enlace_de_pago")).toHaveLength(1);
    expect(dicho()).toContain(REAL);
  });

  it("el modelo lo pidió y se le olvidó ponerlo: sale igual, sin pedirlo dos veces", async () => {
    const { m, dicho } = await conElResumen();
    m.guion([{ llamadas: [{ nombre: "enlace_de_pago", args: {} }] }, { texto: "¡Perfecto! Quedo pendiente." }]);
    await m.conversar("sí");
    expect(m.odoo.de("enlace_de_pago")).toHaveLength(1);
    expect(dicho()).toContain(REAL);
  });

  it("si quiere cambiar algo o pagar otro día, no se le manda", async () => {
    for (const dice of ["sí, pero mejor dos", "ok, le pago el viernes", "no", "¿cuándo llega?"]) {
      const { m, dicho } = await conElResumen();
      m.guion([{ texto: "Con gusto, ¿me cuenta un poco más?" }]);
      await m.conversar(dice);
      expect(m.odoo.de("enlace_de_pago"), dice).toHaveLength(0);
      expect(dicho(), dice).not.toContain("http");
    }
  });

  it("confirmaElResumen: solo tras preguntarle si el pedido está correcto", () => {
    expect(confirmaElResumen(["ok"], RESUMEN)).toBe(true);
    expect(confirmaElResumen(["ok"], "¿El envío es para Ancón (Panamá)?")).toBe(false);
    expect(confirmaElResumen(["ok"], "¿Le ayudo con algo más?")).toBe(false);
    expect(confirmaElResumen(["¿cómo pago?"], RESUMEN)).toBe(false);
    expect(confirmaElResumen(["sí", "por transferencia"], RESUMEN)).toBe(false);
    expect(confirmaElResumen(["ok"], `${RESUMEN}\n¿Le ayudo a escoger otra talla?`)).toBe(false);
    for (const p of ["¿Me confirma si le agrego las toallitas al pedido?", "¿Me confirma la dirección para el pedido?", "¿Me confirma si el pedido es para hoy o para mañana?", "¿Me confirma si es correcta la talla XL?", "¿Todo está correcto o desea agregar algo más?"])
      expect(confirmaElResumen(["sí"], `El total es $44.00. ${p}`), p).toBe(false);
    for (const p of ["¿Me confirma que todo está correcto (producto, talla, envío y total) para darle el pago?", "¿Está todo correcto?", "¿Todo correcto?", "¿Le parece bien?", "¿Me confirma si todo está bien?"])
      expect(confirmaElResumen(["sí"], `*Total: $44.00*\n${p} 🙏🏻`), p).toBe(true);
  });

  it("confirmaElResumen: los síes de verdad", () => {
    for (const t of ["Todo está correcto", "todo correcto", "Está todo correcto", "Hola sí", "Buenas tardes, sí", "si está perfecto", "Si, todo ok", "sí, eso es todo", "Si, ese mismo", "dale pues", "dele", "vale", "Bien", "sí todo está bien, no hay problema", "Si a que número yappeo?", "Perfecto, mil gracias", "Sí. ¿Cómo le pago?", "ok mándeme el enlace por favor", "👍🏻", "Si por favor", "SI", "De acuerdo"])
      expect(confirmaElResumen([t], RESUMEN), t).toBe(true);
  });

  it("confirmaElResumen: lo que NO es un sí", () => {
    for (const t of [
      "Listo, ya le pagué", "Ok, ya le envié el yappy", "listo, pago hecho", "listo, pago realizado", "ok, le pago en la tarde", "Ok, le pago el 15", "sí, le pago en un rato", "Sí, pago el 5 de enero", "Ok, pagaré a fin de mes",
      "ok, mi esposo paga el próximo mes", "Dale, apenas me paguen le aviso", "ok, deme un chance y le pago", "sí, pago con ACH", "ok, pago por banca en línea", "Sí, ¿puedo pagar en dos partes?", "ok, ¿pago la mitad ahora?",
      "si, ¿el pago incluye el envío a Colón?", "¿Está bien el total?", "¿Es correcto el total?", "gracias", "hola", "que va", "si 🙄", "ok 😒", "👍👎", "sí pero no", "listo ya", "ok ok, cuánto es?", "¿ok?", "",
    ])
      expect(confirmaElResumen([t], RESUMEN), t).toBe(false);
  });
});

describe("la lista cerrada", () => {
  const lista = new Set([...enlacesOficiales(SITIO, ["Siga la cuenta https://www.instagram.com/tienda/"]), ...enlacesOficiales(undefined, [`${SITIO}/shop/panal-12 y ${REAL}`])]);

  it("lo que dio el sistema y lo oficial salen", () => {
    for (const t of [`Aquí: ${REAL}`, `*${REAL}*`, `_${REAL}_`, `Enlace:${REAL}`, `${REAL}👍`, `${SITIO}/shop—ahí`, `“${SITIO}/shop”`, `[Tienda](${SITIO}/shop)`, `(${SITIO}/shop/panal-12).`, "Compre en dcasapty.com.", `${SITIO}/`, "https://www.dcasapty.com/shop", "https://instagram.com/tienda"])
      expect(enlacesFueraDeLista(t, lista), t).toEqual([]);
  });

  it("cualquier otro no, tenga la forma que tenga", () => {
    for (const t of [
      DEL_770, DEL_755, "pagosonline.babycalebpanama.com/checkout/S00209", "dcasapty.com/checkout/S00207", "www.otra-tienda.com", "HTTP://DCASAPTY.COM/checkout/1",
      `${REAL}1`, REAL.slice(0, -1), `${REAL}?x=1`, "https://dcasapty.com@malo.com/", "https://x@dcasapty.com/shop", `${SITIO}/shop/panal-13`, "bit.ly/abc", "https://wa.me/50760000000",
      "_https://dcasapty.com/checkout/S1_", "__https://dcasapty.com/checkout/S1__", "dcasapty.com:8443/checkout/S1", "dcasapty.com#pagar", "dcasapty.com?x=1", "pagos.info", "pagos.me", "pagos.tienda", "pagos_dcasapty.com/checkout/S1",
      "linkhttps://x.com/a", "https:/dcasapty.com/checkout/S1", "yappy://pagar/1", "pañales.com/checkout/S1", "babycalebpanamá.com/checkout/S1", "pagos.babycaleb.com.pe", "yappy.pe", "pagos.es", "pagos.com.mx", "enlace...dcasapty.com/checkout/S1", "@dcasapty.com/checkout/S1",
      "/checkout/S00209", "https://dcasa\u200Bpty.com/checkout/S1", "[Pagar](/checkout/S1)", "[Pagar](dcasapty.com/checkout/S1)", `_${REAL}1_`, "http://127.0.0.1/pagar", "https://dcasapty.com.pagos.com/",
    ])
      expect(enlacesFueraDeLista(`Aquí: ${t}`, lista), t).toHaveLength(1);
  });

  it("no confunde correos, usuarios, horas ni cifras con enlaces", () => {
    for (const t of ["ana.perez@example.com", "info@dcasapty.com", "@tienda.pa", "1:00 p. m./2:00 p.m.", "$44.00/caja", "Listo.Me confirma", "S00209.Total", "99.9% agua", "producto y/o talla", "etc.", "Entrega a domicilio.Lunes/viernes", "Talla M.Caja/paquete", "Listo.Pa su casa", "(talla M)", "A las 3:30/4:00", "Haga su pago.Luego me avisa", "@babycaleb.pa", "Entrega en Panamá/Colón", "pago/transferencia", "Gracias...con gusto", "RN/S/M"])
      expect(enlacesEn(t), t).toEqual([]);
  });

  it("los enlaces que devuelve cualquier herramienta entran solos, y solo por ese turno", () => {
    const reg = new RegistroDelTurno();
    procesarResultado({ productos: [{ url: "/shop/a-1", nota: "Video: https://www.instagram.com/reel/ABC/" }] }, reg, SITIO);
    expect(enlacesFueraDeLista(`${SITIO}/shop/a-1 https://www.instagram.com/reel/ABC/`, reg.enlaces)).toEqual([]);
    expect(enlacesFueraDeLista(`${SITIO}/shop/a-1`, new RegistroDelTurno().enlaces)).toHaveLength(1);
  });

  it("en la guardia: el inventado es grave y se quita su oración; una persona sí puede mandar el suyo", () => {
    const ctx = { preciosProducto: new Set<number>(), cifrasConocidas: new Set<number>([44]), enlaces: lista } as ContextoRevision;
    expect(analizar(`Mire: ${DEL_755}`, ctx).graves.map((g) => g.tipo)).toEqual(["enlace_inventado"]);
    expect(quitarGraves(`Con gusto le ayudo. Mire: ${DEL_755}`, ctx)).toBe("Con gusto le ayudo.");
    expect(analizar(`Mire: ${DEL_755}`, { ...ctx, escribePersona: true, escritoAMano: true }).graves).toEqual([]);
  });

  it("WhatsApp no entiende [texto](enlace): sale el enlace a la vista", () => {
    expect(limpiarForma(`[Enlace de pago](${REAL})`)).toBe(`Enlace de pago: ${REAL}`);
    expect(limpiarForma(`[${REAL}](${DEL_770})`)).toBe(DEL_770);
  });

  it("un texto larguísimo no lo traba", () => {
    const t0 = Date.now();
    for (const t of ["a.".repeat(4000), "a-".repeat(4000) + ".com", "x.com/".repeat(1500), "[".repeat(8000)]) { enlacesEn(t); limpiarForma(t); }
    expect(Date.now() - t0).toBeLessThan(1500);
  });
});

describe("«¿cómo le pago?» lo pregunta la clienta, no Caleb (755)", () => {
  it("la pregunta al revés se nota; las buenas no", () => {
    for (const t of ["¿Cómo le pago?", "¿Y cómo le pago, por Yappy?", "¿A qué número le transfiero?", "¿Dónde le deposito?", "Cómo le pago?", "¿Perfecto, cómo le pago?", "¿Me dice cómo le pago?", "¿Cómo pago?", "¿Cómo puedo pagarle?", "¿Cómo quiere que le pague?", "¿Cómo le hago el pago?", "¿Cómo le hago el yappy?", "¿Con qué le pago?", "¿Cómo le envío el dinero?"]) expect(preguntaAlReves(t), t).toBe(true);
    for (const t of ["¿Cómo desea pagar?", "¿Cómo le pagó a la agencia?", "¿Cómo le cancelo su pedido?", "¿Le explico cómo se hace el pago?", "¿A dónde le envío el pedido?", "¿Cómo le ayudo?", "¿Cómo prefiere pagar?", "Aquí le explico cómo pagar."]) expect(preguntaAlReves(t), t).toBe(false);
  });
});
