// Conversaciones 755 y 770 (2026-12-31): Caleb escribió un enlace de pago inventado sin llamar a enlace_de_pago, y salió. La guardia solo
// frenaba los que «parecían» de pago; ahora es una lista cerrada: lo que devolvió el sistema en este turno y lo oficial de la tienda.
import { describe, expect, it } from "vitest";
import { confirmaElResumen, enlacesEn, enlacesFueraDeLista, enlacesOficiales, permisoDeCobro, preguntaAlReves, yaDijoQueSi } from "../../src/dcasa/enlaces";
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
    ["¿y si llevo dos?", "¿Le parece bien?"],
    ["¿y si llevo dos cuánto sería?", "Por dos camas el total sería $84.00 con el envío. ¿Le parece bien?"],
  ])("«%s» → «%s» → «sí»: no se le cobra el pedido viejo", async (pregunta, bot) => {
    const { m } = await conElResumen();
    m.guion([{ texto: bot }, { texto: bot }]);
    await m.conversar(pregunta);
    const n = m.canal.textos.length;
    m.guion([{ llamadas: [{ nombre: "enlace_de_pago", args: {} }] }, { texto: FRASE }, { texto: "Le armo la cotización de las dos." }]);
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

describe("la puerta del cobro: cerrada, salvo un sí o que pida pagar", () => {
  it("lo que no es un sí no la abre (lista de la tercera revisión)", () => {
    for (const d of [
      "ok espere", "luego le aviso", "le aviso luego", "el viernes", "ahora no", "todavía no", "después", "más tarde", "ahorita no puedo", "no puedo ahora",
      "no tengo plata ahora", "mi esposo paga mañana", "cuando cobre le escribo", "espéreme a la quincena", "Ya pagué por el enlace", "ya pagué en el link que me mandó",
      "el enlace ya lo pagué", "ya le mandé el comprobante del link", "ya hice el pago", "ya está pagado", "acabo de pagar", "le acabo de hacer el yappy", "pagado",
      "ya yappié", "Le pagué hace rato", "ya le hice la transferencia", "pago el 15", "quiero pagar el viernes", "le pago ahora en la tarde", "le pago ahora más tarde",
      "no me sirve esa talla", "no me sirve, ya compré en otro lado", "ya compré en otro lado", "no me sirve", "quiero cancelar mi pedido", "¿cómo cancelo el pedido?",
      "cómo hago para cancelar el pedido, ya no lo quiero", "como pago por transferencia", "quiero pagar por transferencia", "¿dónde deposito por ACH?",
      "quiero pagar en efectivo", "puedo pagar al recibir", "puedo pagar cuando me llegue?", "puedo pagar mañana?", "donde puedo pagar en efectivo",
      "¿Hoy mismo llega? Gracias", "Hoy llega, verdad", "una pregunta, ¿trae toallitas? es para mi bebé", "me confunde el precio", "se me hace caro", "está carito",
      "uy qué caro", "muy alto el envío", "no estoy segura", "no sé", "déjame ver", "lo voy a pensar", "lo pienso y le aviso", "quiero cambiar la talla",
      "son dos, no una", "la dirección está mal", "está mal el total", "eso no es lo que pedí", "falta un producto", "espere que me equivoqué", "equivocado",
      "no es así", "incorrecto", "no, está mal", "negativo", "nop", "nel", "para nada", "quién es?", "hola", "gracias", "stop", "jaja", "🤔", "😕",
      "ese link es seguro? me da miedo", "no me gustan los enlaces, prefiero ir a la tienda", "ya no me mande el link", "dejen de mandarme el link", "no quiero el link",
      "desconfío de ese enlace", "¿quién va a pagar?", "¿cuánto es el envío? el viernes le pago", "esta noche le pago", "le pago a las 5",
      "te pago cuando salga del trabajo", "apenas me depositen le pago", "a fin de mes", "espero el pago de mi esposo",
    ])
      expect(permisoDeCobro([d], RESUMEN, false).ok, d).toBe(false);
  });

  it("quien acepta o pide pagar la abre", () => {
    for (const d of [
      "No me mandó el link", "no me ha mandado el enlace", "no me envió el enlace para pagar", "no me pasó el link", "Todavía no me envía el enlace",
      "no me llegó el enlace", "¿Me puede mandar el yappy?", "¿cuál es el yappy?", "¿cuál es el número de yappy?", "¿me da el número para pagar?", "¿se puede pagar ya?",
      "¿puedo pagar con tarjeta de crédito?", "¿le yappeo ya?", "¿a dónde le mando la plata?", "¿me puede cobrar?", "¿me manda para pagar?", "¿ya le puedo pagar?",
      "¿Puedo hacer el pago?", "¿Por dónde hago el pago?", "¿a quién le hago el yappy?", "Voy a cancelar el total por yappy", "quiero cancelar el pedido por yappy",
      "deseo cancelar mi pedido con tarjeta", "cancelar el total, por favor", "Listo para pagar, lo necesito mañana", "sí, le pago ya para que me llegue mañana",
      "Sí, pago ya, que llegue el lunes", "Está caro pero bueno, dale", "esta caro el envío pero sí lo quiero", "No, así está bien", "no, todo está bien",
      "No, nada más, eso es todo", "no nada más, mándeme el enlace", "no tengo efectivo, por yappy", "no puedo por transferencia, mándeme link", "sí lo quiero",
      "Sí, lo quiero", "si mi amor lo quiero", "sí, ese es", "si correcto, talla 4", "Sí, cama queen, correcto", "sí confirmo mi pedido",
      "si todo esta bien con el pedido", "Si esta todo correcto señor muchas gracias", "si está correcto, me avisa", "Hágale", "proceda", "procede por favor",
      "Así mismo es", "aja", "ajá, correcto", "eso mismo", "claro que sí", "Claro q si", "si xfa", "sí x favor", "ok, todo ok", "okay perfecto, gracias",
      "ok, a nombre de Karen", "Sí, ya hice la cuenta, está bien", "listo, ya le mandé mi ubicación", "Sí. Ya le mandé la ubicación",
      "si, ya se lo confirmo, todo correcto", "sí 🤔 creo que sí", "me lo llevo", "lo compro", "lo quiero", "deme el link", "páseme el yappy", "pásame el yappy", "yappy",
      "por yappy", "tarjeta", "con tarjeta", "pago con tarjeta", "le pago con yappy", "voy a pagar con yappy ahora", "quiero pagar hoy mismo", "quiero pagar todo",
      "¿Cómo pago? mañana lo necesito", "el link venció", "se venció", "me sale error", "no abre la página",
    ])
      expect(permisoDeCobro([d], RESUMEN, false).ok, d).toBe(true);
  });

  it("con duda se le pregunta; si ya había dicho que sí, la ubicación o una pregunta no la cierran, y «ya pagué» o «no» sí", () => {
    for (const d of ["¿aceptan yappy?", "¿ya le llegó mi ubicación?", "ya envié mi ubicación", "Ya le mandé la ubicación", "¿hoy mismo llega?", "gracias"]) {
      expect(permisoDeCobro([d], RESUMEN, false), d).toEqual({ ok: false, por: "falta" });
      expect(permisoDeCobro([d], "Marque su casa en el mapa, por favor.", true).ok, d).toBe(true);
    }
    for (const d of ["ya pagué", "¿ya le llegó mi pago?", "no", "mañana le pago", "ya no lo quiero"]) expect(permisoDeCobro([d], "Aquí paga.", true).ok, d).toBe(false);
  });

  it("yaDijoQueSi: vale para ese resumen; uno nuevo empieza de cero", () => {
    const h = (...f: [string, string][]) => f.map(([rol, texto]) => ({ rol, texto }));
    const base = h(["cliente", "quiero la cama"], ["bot", RESUMEN], ["cliente", "sí"]);
    expect(yaDijoQueSi(base)).toBe(true);
    expect(yaDijoQueSi(base.slice(0, 2))).toBe(false);
    expect(yaDijoQueSi([...base, ...h(["bot", "Marque su casa."], ["cliente", "ya la marqué"])])).toBe(true);
    expect(yaDijoQueSi([...base, ...h(["bot", RESUMEN.replace("$44.00*", "$84.00*")])])).toBe(false);
    expect(yaDijoQueSi([...base, ...h(["bot", FRASE], ["cliente", "cancele el pedido"])])).toBe(false);
    expect(yaDijoQueSi(h(["cliente", "hola"], ["vendedora", FRASE]))).toBe(true);
  });

  it("sin permiso ni se le pide a Odoo (él programa un recordatorio de pago); «ya pagué» sí se consulta, y su enlace no pasa", async () => {
    for (const [d, veces] of [["está muy caro", 0], ["¿Hoy mismo llega? Gracias", 0], ["ya le pagué", 1]] as const) {
      const { m, dicho } = await conElResumen();
      m.guion([{ llamadas: [{ nombre: "enlace_de_pago", args: {} }] }, { texto: FRASE }, { texto: FRASE }]);
      await m.conversar(d);
      expect(m.odoo.de("enlace_de_pago"), d).toHaveLength(veces);
      expect(dicho(), d).not.toContain("mi-compra");
      expect(dicho(), d).not.toBe("");
    }
  });

  it("el total que ella vio tiene que ser el que cobra Odoo, también si lo pide el modelo", async () => {
    const { m, dicho } = await conElResumen({ ...LISTO, total: 48, total_texto: "$48.00" });
    m.guion([{ llamadas: [{ nombre: "enlace_de_pago", args: {} }] }, { texto: FRASE }, { texto: "Le armo el resumen de nuevo, un momento." }]);
    await m.conversar("sí");
    expect(dicho()).not.toContain("mi-compra");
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

// Decisión del dueño (2027-01-01): si ya dio el producto y el lugar y quiere comprar, el total y el enlace van en el mismo mensaje.
describe("ya dijo que compra: el total y el enlace van juntos, sin otra confirmación", () => {
  const COTIZADA = { creada: true, cotizacion: "S00209", total: 44, lineas: [{ nombre: "Cama Queen", precio: 40 }], envio: { precio: 4 } };
  const COTIZAR = { llamadas: [{ nombre: "cotizar", args: { lineas: [{ codigo: "CAMA-Q-001", cantidad: 1 }] } }] };
  const ENLACE = { llamadas: [{ nombre: "enlace_de_pago", args: {} }] };
  const mundo = () => {
    const m = crearMundo();
    conHerramienta(m);
    m.odoo.manejadores.cotizar = () => COTIZADA;
    return m;
  };

  it.each(["Hola, quiero la cama queen. Es para Ancón. ¿Cómo le pago?", "Quiero la cama queen, envíemela a Ancón"])("«%s»: cotiza y cobra en el mismo turno", async (dice) => {
    const m = mundo();
    const g = m.guion([COTIZAR, ENLACE, { texto: FRASE }]);
    await m.conversar(dice);
    expect(m.canal.textos.join("\n")).toContain(REAL);
    expect(m.canal.textos.join("\n")).toContain("$44.00");
    expect(m.canal.textos.join("\n")).not.toMatch(/me confirma/i);
    // Odoo se entera de que ya quiere comprar (no le pide confirmar el resumen) y el modelo lo lee en la nota del turno.
    expect(m.odoo.de("cotizar")[0].quiereComprar).toBe(true);
    expect(m.odoo.de("enlace_de_pago")[0].quiereComprar).toBe(true);
    expect(g.prompts()[0]).toContain("[Sistema: paso de la venta en este turno (no lo escribió la clienta; no lo menciones). La clienta ya dijo que compra o preguntó cómo pagar");
  });

  it("«quiero dos» con la cotización de antes sin tocar: el enlace de la vieja no pasa; primero se arma con lo que pidió", async () => {
    const { m, dicho } = await conElResumen();
    m.guion([ENLACE, { texto: FRASE }, { texto: "Con gusto, le armo el total de las dos." }]);
    await m.conversar("quiero dos");
    expect(m.odoo.de("enlace_de_pago")).toHaveLength(0);
    expect(dicho()).not.toContain("mi-compra");
  });

  it("si solo pregunta el precio, o dice que paga después, ni aviso a Odoo ni nota ni enlace", async () => {
    for (const dice of ["¿Cuánto cuesta la cama queen con envío a Ancón?", "Quiero la cama queen para Ancón, pero le pago el viernes"]) {
      const m = mundo();
      const g = m.guion([COTIZAR, ENLACE, { texto: FRASE }, { texto: "La cama queen cuesta $40.00 y el envío a Ancón $4.00." }]);
      await m.conversar(dice);
      expect(m.odoo.de("enlace_de_pago")).toHaveLength(0);
      expect(m.odoo.de("cotizar")[0].quiereComprar).toBeUndefined();
      expect(g.prompts()[0]).not.toContain("ya dijo que compra o preguntó cómo pagar");
      expect(m.canal.textos.join("\n")).not.toContain("mi-compra");
    }
  });
});

