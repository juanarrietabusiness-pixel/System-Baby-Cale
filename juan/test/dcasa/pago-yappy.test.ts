/**
 * Cerrar la venta por el chat con Yappy (decisión del dueño, 2026-12-02: el 95 % de las clientas paga con Yappy y casi todas las ventas
 * se cierran por WhatsApp).
 *
 *   · La configuración trae `enlace_pago_yappy`: el Worker solo acepta `https://link.yappy.com.pa/…`.
 *   · `enlace_de_pago` (Odoo) da el enlace y el total que calcula Odoo; si el enlace no es el de la configuración, no llega al modelo.
 *   · La guardia de salida deja salir ese enlace (ningún otro de pago) y el total solo si es el de la herramienta.
 *   · La captura de un pago: un mensaje y el traspaso en el mismo turno, que nada frena (tampoco «recién devuelta»).
 *   · El mismo día: «si el pago entra antes de …, sale hoy» solo con la condición y la hora que trae la base de conocimiento.
 *   · El prompt: el cierre, Yappy primero (transferencia → datos_de_transferencia, 2026-12-04; tarjeta → la tienda en línea o una
 *     vendedora), los comprobantes.
 */
import { describe, expect, it } from "vitest";
import { CONFIG_POR_DEFECTO, enlaceDeYappy, normalizarConfig } from "../../src/config";
import { HERRAMIENTAS_DEL_CONTRATO, promptEstable, promptSeguimiento } from "../../src/dcasa/prompt";
import { analizar, daElEnlaceSinPedirlo, enlacesDePagoAjenos, mismoDiaSinRespaldo, type ContextoRevision } from "../../src/dcasa/salvaguardas";
import { conElEnlaceDePago, MOTIVO_DEL_COMPROBANTE, motivoParaVolverAPasar, RegistroDelTurno } from "../../src/motor/herramientas";
import type { LecturaImagen } from "../../src/motor/vision";
import type { DefHerramienta } from "../../src/odoo/cliente";
import { crearMundo, type Mundo } from "../helpers/mundo";
import { ESTADO_INICIAL } from "../helpers/odooFalso";

const ENLACE = "https://link.yappy.com.pa/stc/PruebaInventada123";
const OTRO = "https://link.yappy.com.pa/stc/OtroInventado456";
const TOTAL = 52.75;
const RESULTADO_LISTO = {
  estado: "listo",
  enlace: ENLACE,
  cotizacion: "S00042",
  total: TOTAL,
  total_texto: "$52.75",
  envio_incluido: true,
  frase_para_el_cliente: `El total de su pedido (S00042) es $52.75. Para pagar con Yappy, abra este enlace: ${ENLACE}, ponga exactamente $52.75 y, al terminar, envíenos por aquí la captura del comprobante.`,
  instruccion: "Dele el total exacto y el enlace; dígale que abra el enlace, ponga ese monto exacto en Yappy y al terminar le envíe la captura del comprobante por aquí.",
};
const DEF_ENLACE_DE_PAGO: DefHerramienta = {
  nombre: "enlace_de_pago",
  descripcion: "El enlace de pago de Yappy y el total de la cotización de esta conversación.",
  parametros: { type: "object", properties: { cotizacion: { type: "string", description: "Número de la cotización" } } },
};

function conEnlace(m: Mundo, resultado: unknown = RESULTADO_LISTO) {
  m.odoo.defs = [...m.odoo.defs, DEF_ENLACE_DE_PAGO];
  m.odoo.manejadores.enlace_de_pago = () => resultado;
}

const ctx = (extra: Partial<ContextoRevision> = {}): ContextoRevision => ({ preciosProducto: new Set(), cifrasConocidas: new Set([TOTAL]), ...extra });
const graves = (texto: string, extra: Partial<ContextoRevision> = {}) => analizar(texto, ctx(extra)).graves.map((g) => `${g.tipo}:${g.detalle}`);

describe("la configuración: solo un enlace de cobro de Yappy", () => {
  it.each([
    ["http://link.yappy.com.pa/stc/x"],
    ["https://link.yappy.com.pa"],
    ["https://link.yappy.com.pa/"],
    ["https://link.yappy.com.pa.estafa.com/stc/x"],
    ["https://otro@link.yappy.com.pa/stc/x"],
    ["https://link.yappy.com.pa:8443/stc/x"],
    ["https://link.yappy.com.pa/stc/x y"],
    ["https://estafa.example/pagar"],
    [42],
  ])("no: %s", (v) => expect(enlaceDeYappy(v)).toBe(""));

  it("sí: el de Yappy, tal cual (sin espacios alrededor)", () => {
    expect(enlaceDeYappy(`  ${ENLACE} `)).toBe(ENLACE);
    expect(normalizarConfig({ enlace_pago_yappy: ENLACE }).enlace_pago_yappy).toBe(ENLACE);
    expect(normalizarConfig({ enlace_pago_yappy: "https://estafa.example/pagar" }).enlace_pago_yappy).toBe("");
    expect(CONFIG_POR_DEFECTO.enlace_pago_yappy).toBe("");
  });
});

describe("enlace_de_pago en el chat", () => {
  it("el modelo da el total y el enlace de la herramienta, y salen tal cual", async () => {
    const m = crearMundo({ config: { enlace_pago_yappy: ENLACE } });
    conEnlace(m);
    m.guion([{ llamadas: [{ nombre: "enlace_de_pago", args: {} }] }, { texto: RESULTADO_LISTO.frase_para_el_cliente }]);
    await m.conversar("listo, ¿cómo le pago?");
    const dicho = m.canal.textos.join("\n");
    expect(dicho).toContain(ENLACE);
    expect(dicho).toContain("$52.75");
    expect(m.odoo.de("enlace_de_pago")).toHaveLength(1);
  });

  it("si el enlace de Odoo no es el de la configuración, no le llega al modelo: cobra una vendedora", async () => {
    const m = crearMundo({ config: { enlace_pago_yappy: ENLACE } });
    conEnlace(m, { ...RESULTADO_LISTO, enlace: OTRO, frase_para_el_cliente: `Pague aquí: ${OTRO}` });
    const g = m.guion([{ llamadas: [{ nombre: "enlace_de_pago", args: {} }] }, { texto: "Le paso con una vendedora." }]);
    await m.conversar("¿cómo pago?");
    const visto = JSON.stringify(g.doGenerateCalls.at(-1)?.prompt ?? []);
    expect(visto).not.toContain(OTRO);
    expect(visto).toContain("sin_enlace");
    expect(conElEnlaceDePago(RESULTADO_LISTO, ENLACE)).toBe(RESULTADO_LISTO);
    expect(conElEnlaceDePago(RESULTADO_LISTO, "")).toMatchObject({ estado: "sin_enlace" });
    expect(conElEnlaceDePago({ estado: "sin_cotizacion" }, ENLACE)).toEqual({ estado: "sin_cotizacion" });
  });

  it("la guardia: solo sale el enlace de la tienda, y el total solo si es el de la herramienta", () => {
    const bueno = `El total es $52.75. Pague aquí: ${ENLACE}`;
    expect(graves(bueno, { enlacePago: ENLACE })).toEqual([]);
    expect(graves(bueno)).toContain(`enlace_de_pago:${ENLACE}`);
    expect(graves(`Pague aquí: ${OTRO}`, { enlacePago: ENLACE })).toContain(`enlace_de_pago:${OTRO}`);
    expect(graves("Pague aquí: https://paypal.me/alguien", { enlacePago: ENLACE })).toContain("enlace_de_pago:https://paypal.me/alguien");
    expect(graves(`El total es $49.99. Pague aquí: ${ENLACE}`, { enlacePago: ENLACE })).toContain("precio_inventado:$49.99");
    // El enlace de un producto de la tienda no es un enlace de pago.
    expect(enlacesDePagoAjenos("Véalo aquí: https://babycaleb.com/shop/panal-talla-m-12", ENLACE)).toEqual([]);
  });

  it("está en el contrato y en el prompt, con el resumen confirmado antes del enlace", () => {
    expect(HERRAMIENTAS_DEL_CONTRATO).toContain("enlace_de_pago");
    const p = promptEstable(CONFIG_POR_DEFECTO);
    expect(p).toContain("8. enlace_de_pago: el enlace para pagar SU cotización y el total exacto a pagar");
    expect(p).toMatch(/Cerrar la venta .*\(1\) confirma los productos, la talla y la cantidad; \(2\) confirma a dónde se entrega .*\(3\) arma la cotización con cotizar y cotiza el envío con cotizar_envio \(o envio_por_agencia\): el envío va siempre en la cotización; \(4\) si ya te dijo que quiere comprar o preguntó cómo pagar .*en ese mismo turno llama a enlace_de_pago y mándale el resumen con el total y con qué pagar en el mismo mensaje, sin pedirle otra confirmación; si solo preguntó el precio o el total, mándale el resumen .*y pregúntale si se lo prepara para pagar, todavía sin ningún enlace/);
    // Con tarjeta (2026-12-08): el enlace de SU cotización, solo de pagar_con_tarjeta; la tienda en línea si no cobra con tarjeta.
    expect(p).toMatch(/Formas de pago: por defecto, solo el enlace de enlace_de_pago; no le enumeres otras\. Solo si no puede o no quiere pagar por ahí, o pide otra forma: para transferir, llama a datos_de_transferencia[^\n]*si pide pagar con tarjeta, llama a pagar_con_tarjeta y dale su frase con el enlace de SU pedido tal cual \(si dice que la tienda no cobra con tarjeta, invítala a la tienda en línea con el enlace del producto/);
    expect(p).not.toContain("No cierras ventas ni cobras");
    expect(p).toContain("No confirmas pagos ni despachas pedidos");
    expect(p).toMatch(/Cuando el cliente quiere comprar, cierras tú la venta/);
  });
});

describe("el enlace propio de la cotización (2026-12-24)", () => {
  const PROPIO = "https://tienda.example/my/orders/42?access_token=0f0e0d0c-1111-2222-3333-444455556666&allow_payment=yes";
  const EN_LINEA = {
    ...RESULTADO_LISTO,
    modo: "en_linea",
    enlace: PROPIO,
    frase_para_el_cliente: `El total de su pedido (S00042) es $52.75, con el envío. Lo puede pagar en línea con Yappy o tarjeta en este enlace: ${PROPIO} El enlace ya lleva el monto exacto y vale por 8 horas.`,
    instruccion: "Dale la frase con el enlace tal cual.",
  };

  it("sale tal cual, con su total y su vigencia, aunque haya un enlace fijo de Yappy en la configuración", async () => {
    const m = crearMundo({ config: { enlace_pago_yappy: ENLACE } });
    conEnlace(m, EN_LINEA);
    m.guion([{ llamadas: [{ nombre: "enlace_de_pago", args: {} }] }, { texto: EN_LINEA.frase_para_el_cliente }]);
    await m.conversar("sí, todo correcto");
    const dicho = m.canal.textos.join("\n");
    expect(dicho).toContain(PROPIO);
    expect(dicho).toContain("$52.75");
    expect(dicho).toContain("vale por 8 horas");
    expect(dicho).not.toContain(ENLACE);
  });

  it("solo la página de un pedido, por https y con su llave; otro enlace no le llega al modelo", () => {
    const reg = new RegistroDelTurno();
    expect(conElEnlaceDePago(EN_LINEA, ENLACE, reg)).toBe(EN_LINEA);
    expect(reg.enlacesPortal).toEqual([PROPIO]);
    const malos = [
      PROPIO.replace("https", "http"),
      "https://tienda.example/my/orders/42",
      "https://estafa.example/pagar?access_token=x",
      "https://tienda.example/my/invoices/42?access_token=x",
      OTRO,
    ];
    for (const enlace of malos) {
      const otro = new RegistroDelTurno();
      expect(conElEnlaceDePago({ ...EN_LINEA, enlace }, ENLACE, otro)).toMatchObject({ estado: "sin_enlace" });
      expect(otro.enlacesPortal).toEqual([]);
    }
    // Sin decir que es el propio de la cotización, vale la regla de siempre: solo el de la configuración.
    expect(conElEnlaceDePago({ ...EN_LINEA, modo: "yappy" }, ENLACE, new RegistroDelTurno())).toMatchObject({ estado: "sin_enlace" });
  });

  it("el enlace único para completar los datos y pagar (/mi-compra/) vale igual, solo tal cual lo arma Odoo", () => {
    const firma = "0a1b2c3d".repeat(4);
    const unico = `https://tienda.example/mi-compra/12/${firma}`;
    const reg = new RegistroDelTurno();
    const resultado = { ...EN_LINEA, enlace: unico };
    expect(conElEnlaceDePago(resultado, ENLACE, reg)).toBe(resultado);
    expect(reg.enlacesPortal).toEqual([unico]);
    const malos = [
      unico.replace("https", "http"), unico.slice(0, -1), `${unico}/pagar`, `${unico}?x=1`, `${unico}#x`,
      `https://a@tienda.example/mi-compra/12/${firma}`, `https://tienda.example/mi-compra/doce/${firma}`,
    ];
    for (const enlace of malos) {
      const otro = new RegistroDelTurno();
      expect(conElEnlaceDePago({ ...EN_LINEA, enlace }, ENLACE, otro), enlace).toMatchObject({ estado: "sin_enlace" });
      expect(otro.enlacesPortal).toEqual([]);
    }
  });

  it("falta confirmar: el modelo recibe el resumen y ningún enlace", async () => {
    const m = crearMundo({ config: { enlace_pago_yappy: ENLACE } });
    conEnlace(m, { estado: "falta_confirmar", cotizacion: "S00042", resumen_para_el_cliente: "Total: $52.75", instruccion: "Mándale el resumen y espera su sí." });
    const g = m.guion([{ llamadas: [{ nombre: "enlace_de_pago", args: {} }] }, { texto: "¿Me confirma que todo está correcto?" }]);
    await m.conversar("¿cómo pago?");
    expect(JSON.stringify(g.doGenerateCalls.at(-1)?.prompt ?? [])).toContain("falta_confirmar");
    expect(m.canal.textos.join("\n")).not.toContain("http");
  });

  // Conversación 487 (2026-12-24): con el enlace ya en el chat, el modelo lo copiaba sin llamar a la herramienta y la guardia lo quitaba.
  describe("si el modelo da el enlace sin pedirlo, lo pide el Worker", () => {
    const yaLoDio = async (m: Mundo) => {
      m.guion([{ llamadas: [{ nombre: "enlace_de_pago", args: {} }] }, { texto: EN_LINEA.frase_para_el_cliente }]);
      await m.conversar("sí, todo correcto");
      return m.canal.textos.length;
    };
    const mundo = () => {
      const m = crearMundo({ config: { enlace_pago_yappy: ENLACE } });
      conEnlace(m, EN_LINEA);
      return m;
    };
    const dichoDesde = (m: Mundo, n: number) => m.canal.textos.slice(n).join("\n");

    it("cambió la talla y volvió a decir que sí: sale el enlace, pedido a Odoo", async () => {
      const m = mundo();
      await yaLoDio(m);
      m.guion([
        { llamadas: [{ nombre: "cotizar", args: { lineas: [{ codigo: "CAMA-Q-001", cantidad: 1 }] } }] },
        { texto: "Le actualicé la talla. ¿Me confirma que todo está correcto?" },
      ]);
      await m.conversar("perdón, mejor la XXL");
      const n = m.canal.textos.length;
      m.guion([{ texto: `Listo, el total es $52.75. Aquí está el enlace para pagar:\n\n${PROPIO}` }]);
      await m.conversar("sí");
      expect(m.odoo.de("enlace_de_pago")).toHaveLength(2);
      expect(dichoDesde(m, n)).toContain("Aquí está el enlace para pagar");
      expect(dichoDesde(m, n)).toContain(PROPIO);
    });

    it("«¿dónde?»: lo anuncia y no lo pone, sale la frase de Odoo con el enlace", async () => {
      const m = mundo();
      const n = await yaLoDio(m);
      m.guion([{ texto: "Aquí está el enlace para pagar:" }]);
      await m.conversar("¿dónde?");
      expect(m.odoo.de("enlace_de_pago")).toHaveLength(2);
      expect(dichoDesde(m, n)).toContain(PROPIO);
      expect(dichoDesde(m, n)).toContain("vale por 8 horas");
    });

    it("el enlace venció y lo copia de arriba: Odoo lo renueva y sale", async () => {
      const m = mundo();
      const n = await yaLoDio(m);
      m.guion([{ texto: `Con gusto, aquí lo tiene: ${PROPIO}` }]);
      await m.conversar("me dice que el enlace venció");
      expect(m.odoo.de("enlace_de_pago")).toHaveLength(2);
      expect(dichoDesde(m, n)).toContain(PROPIO);
    });

    it.each([
      ["sin el «sí» de la clienta", { estado: "falta_confirmar", cotizacion: "S00042", resumen_para_el_cliente: "Total: $52.75" }, "¿Me confirma que todo está correcto?"],
      ["ya pagado", { estado: "ya_pago", cotizacion: "S00042" }, "Una compañera le ayuda con ese pedido."],
    ])("%s: Odoo no da enlace, el modelo se entera y no sale ninguno", async (_caso, respuesta, contesta) => {
      const m = mundo();
      const n = await yaLoDio(m);
      m.odoo.manejadores.enlace_de_pago = () => respuesta;
      const g = m.guion([{ texto: `Aquí está el enlace para pagar:\n\n${PROPIO}` }, { texto: contesta }]);
      await m.conversar("ok");
      expect(JSON.stringify(g.doGenerateCalls.at(-1)?.prompt ?? [])).toContain(respuesta.estado);
      expect(dichoDesde(m, n)).toContain(contesta.slice(0, 20));
      expect(dichoDesde(m, n)).not.toContain("http");
    });

    it("un enlace de otro pedido nunca sale: en su lugar, el de ella", async () => {
      const m = mundo();
      m.guion([{ texto: `Pague aquí: ${PROPIO.replace("orders/42", "orders/99")}` }]);
      await m.conversar("¿cómo pago?");
      expect(m.canal.textos.join("\n")).not.toContain("orders/99");
      expect(m.canal.textos.join("\n")).toContain(PROPIO);
    });

    it("solo cuando va a dar el enlace: hablar del pago o de otro enlace no pide nada", () => {
      for (const t of ["Puede pagar con Yappy o tarjeta.", "Cuando me confirme, le mando el enlace para pagar.", "El enlace para pagar ya se lo mandé arriba.", "Le comparto el enlace del producto: https://tienda.example/shop/panal"])
        expect(daElEnlaceSinPedirlo(t)).toBe(false);
      expect(daElEnlaceSinPedirlo("Puede pagar en este enlace:")).toBe(true);
      expect(daElEnlaceSinPedirlo(`Aquí: ${PROPIO}`)).toBe(true);
      expect(daElEnlaceSinPedirlo(`Aquí: ${PROPIO}`, [PROPIO])).toBe(false);
    });
  });

  it("el prompt: enlace vencido, cambios después de pagar y compra aparte", () => {
    const p = promptEstable(CONFIG_POR_DEFECTO);
    expect(p).toContain("Si el enlace venció, no le abre o dice que ya pagó, llama otra vez a enlace_de_pago");
    expect(p).toContain("Si ya pagó y quiere cambiar algo de esa compra, no cambies ni cobres nada: pásala a una vendedora");
    expect(p).toContain("si es otra compra aparte, cotízala con compra_aparte=true");
  });
});

describe("la captura de un pago: un mensaje y el traspaso en el mismo turno", () => {
  const COMPROBANTE: LecturaImagen = { tipo: "comprobante", codigos: [], categoria: null, talla: null, parece_pago: true, parece_identidad: false } as unknown as LecturaImagen;
  const BYTES = new Uint8Array([0xff, 0xd8, 0xff, 0xe0, 1, 2, 3, 4, 5, 6, 7, 8]);
  const imagen = () => ({ adjuntos: [{ tipo: "imagen" as const, mime: "image/jpeg", nombre: "yappy.jpg", bytes: BYTES }] });

  it("el modelo recibe qué hacer: agradecer, nunca confirmar, el correo solo si falta y pasar_a_vendedora con su motivo", async () => {
    const m = crearMundo({ mirarImagen: async () => COMPROBANTE });
    const g = m.guion([
      { llamadas: [{ nombre: "pasar_a_vendedora", args: { motivo: MOTIVO_DEL_COMPROBANTE, urgencia: "alta" } }] },
      { texto: "¡Muchas gracias! El equipo valida su pago y coordina el despacho. Listo, ya avisé a una vendedora. Le escribe por aquí en unos minutos." },
    ]);
    await m.conversar("ya pagué", imagen());
    const visto = g.prompts()[0];
    expect(visto).toContain("el equipo valida el pago y coordina el despacho");
    expect(visto).toContain("NUNCA lo des por recibido ni por confirmado");
    expect(visto).toContain("solo si su ficha");
    expect(visto).toContain(`«${MOTIVO_DEL_COMPROBANTE}», sin esperar el correo`);
    expect(m.odoo.de("pasar_a_vendedora").map((l) => l.args.motivo)).toEqual([MOTIVO_DEL_COMPROBANTE]);
    expect(m.canal.textos.join("\n")).toContain("El equipo valida su pago y coordina el despacho.");
  });

  it("nada frena ese traspaso: tampoco «recién devuelta» (ni en el turno del correo)", async () => {
    const m = crearMundo();
    await m.motor.fijarEstado({ estado: "humano" });
    m.odoo.estadoActual = { ...ESTADO_INICIAL };
    await m.motor.fijarEstado({ estado: "bot" });
    m.guion([{ llamadas: [{ nombre: "pasar_a_vendedora", args: { motivo: MOTIVO_DEL_COMPROBANTE } }] }, { texto: "Gracias." }]);
    await m.conversar("ana@example.com");
    expect(m.odoo.de("pasar_a_vendedora")).toHaveLength(1);
    const sin = { textoDelCliente: "ok", ultimoDelBot: "Gracias.", trajoArchivo: false };
    expect(motivoParaVolverAPasar(sin, { motivo: MOTIVO_DEL_COMPROBANTE }, new RegistroDelTurno())).toBe(true);
    expect(motivoParaVolverAPasar({ ...sin, trajoArchivo: true }, { motivo: "Validar" }, new RegistroDelTurno())).toBe(true);
  });

  it("agradecer y decir que el equipo lo valida no es dar el pago por confirmado; «recibimos su pago» sí", () => {
    expect(graves("¡Muchas gracias! El equipo valida su pago y coordina el despacho.")).toEqual([]);
    expect(graves("Ya recibimos su pago, gracias.")).toContain("promesa:pago confirmado");
  });
});

describe("el mismo día: solo con la condición y la hora de la base de conocimiento", () => {
  // Lo que trajo buscar_conocimiento en el turno (las horas del texto de la herramienta): `numerosEnTexto`.
  const conLaRegla: Partial<ContextoRevision> = { mismoDia: true, numerosEnTexto: new Set([1, 0, 12, 8]) };
  const promesa = (o: string, extra: Partial<ContextoRevision> = conLaRegla) => mismoDiaSinRespaldo(o, ctx(extra));

  it("con la condición del pago y la hora de la herramienta, sale", () => {
    for (const o of [
      "Si el pago entra antes de la 1:00 p. m., su pedido sale hoy mismo.",
      "Si su pago entró antes de la 1:00 p. m., sale hoy.",
      "El pedido pagado hasta la 1:00 p. m. sale ese mismo día.",
      "Si paga antes de las 12:00 m., se lo enviamos hoy.",
    ]) {
      expect(promesa(o), o).toBe(false);
      expect(graves(o, conLaRegla), o).toEqual([]);
    }
  });

  it("sin la condición, sin la regla de este turno o con otra hora, no sale", () => {
    expect(promesa("Su pedido sale hoy.")).toBe(true);
    expect(promesa("Se lo enviamos hoy mismo.")).toBe(true);
    expect(promesa("Si el pago entra antes de la 1:00 p. m., sale hoy.", {})).toBe(true);
    expect(promesa("Si el pago entra antes de las 3:00 p. m., sale hoy.")).toBe(true);
    expect(graves("Su pedido sale hoy.", conLaRegla)).toContain("promesa:plazo de entrega");
  });

  it("que le LLEGA hoy o a qué hora, nunca (aunque lleve la condición)", () => {
    expect(graves("Si el pago entra antes de la 1:00 p. m., le llega hoy.", conLaRegla)).toContain("promesa:plazo de entrega");
    expect(graves("Se lo entregamos hoy.", conLaRegla)).toContain("promesa:plazo de entrega");
    expect(graves("Se lo enviamos mañana.", conLaRegla)).toContain("promesa:plazo de entrega");
  });

  it("en el chat: con la regla de buscar_conocimiento en el turno, la frase con la condición sale", async () => {
    const m = crearMundo();
    m.odoo.manejadores.buscar_conocimiento = () => ({
      resultados: [{ titulo: "Horario de los envíos", texto: "De lunes a viernes, el pedido pagado hasta la 1:00 p. m. sale ese mismo día.", score: 0.9 }],
    });
    m.guion([{ llamadas: [{ nombre: "buscar_conocimiento", args: { consulta: "¿me llega hoy?" } }] }, { texto: "Si su pago entra antes de la 1:00 p. m., su pedido sale hoy mismo." }]);
    await m.conversar("¿me llega hoy?");
    expect(m.canal.textos.join("\n")).toContain("Si su pago entra antes de la 1:00 p. m., su pedido sale hoy mismo.");
  });

  it("en el chat: sin consultar la base de conocimiento, «sale hoy» no sale", async () => {
    const m = crearMundo();
    m.guion([{ texto: "Si su pago entra antes de la 1:00 p. m., su pedido sale hoy mismo." }, { texto: "La fecha se la confirma una vendedora." }]);
    await m.conversar("¿me llega hoy?");
    expect(m.canal.textos.join("\n")).not.toContain("sale hoy");
  });

  it("la regla 3 del prompt lo dice con la condición y nunca la hora de llegada", () => {
    const p = promptEstable(CONFIG_POR_DEFECTO);
    expect(p).toContain("que lo pagado antes de la hora límite sale ese mismo día, SIEMPRE con la condición y la hora tal cual («si el pago entra antes de …, sale hoy»); nunca que le llega hoy ni a qué hora llega.");
  });
});

describe("el recordatorio de pago (Odoo, una vez) y el seguimiento de las 5 h no se repiten", () => {
  it("el seguimiento no repite el total ni el enlace aunque estén en la conversación (si los trae, no sale)", async () => {
    const m = crearMundo({ config: { enlace_pago_yappy: ENLACE } });
    conEnlace(m);
    m.guion([{ llamadas: [{ nombre: "enlace_de_pago", args: {} }] }, { texto: `El total es $52.75. Pague aquí: ${ENLACE}` }]);
    await m.conversar("listo, ¿cómo le pago?");
    const ultimo = m.ahora();
    const antes = m.canal.textos.length;
    expect(m.canal.textos.join("\n")).toContain(ENLACE);
    await m.pasar(5 * 3600_000);
    m.guion([{ texto: `Hola, le recuerdo que su total es $52.75 y puede pagar aquí: ${ENLACE}. ¿Le ayudo con algo más?` }]);
    const r = await m.motor.seguimiento({ conversacion_id: 12, numero: 1, contexto: { interes: "pañales", ultimo_mensaje_ts: new Date(ultimo).toISOString() } });
    // 2026-12-17: un seguimiento con algo que la revisión no deja ya no sale a medias; no sale.
    expect(r).toMatchObject({ ok: true, resultado: "descartado" });
    const despues = m.canal.textos.slice(antes).join("\n");
    expect(despues).not.toContain(ENLACE);
    expect(despues).not.toContain("52.75");
    expect(m.canal.textos).toHaveLength(antes);
  });

  it("el prompt del seguimiento lo dice", () => {
    const p = promptSeguimiento(CONFIG_POR_DEFECTO, { numero: 1, interes: "pañales", ahora: 0 });
    expect(p).toContain("No repitas un total, un enlace de pago ni un recordatorio de pago que ya esté en la conversación");
  });
});
