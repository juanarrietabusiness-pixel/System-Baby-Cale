/**
 * Lote del jefe (rescate de 6269f41, 2026-12-08):
 *   · 3.1  Venta 100 % en línea: con la frase de Ajustes (`venta_solo_en_linea`) Caleb la dice tal cual y la guardia de salida no deja
 *          ofrecer un local, una visita, «pasar a buscar» ni «cómo llegar».
 *   · 3.2  El seguimiento retoma la compra: no ofrece «¿o prefiere que le atienda una vendedora?».
 *   · 3.8  Una nota de voz que Whisper no entendió (vacía, «[Música]», «Subtítulos realizados por…», otro alfabeto) no se le pasa al
 *          modelo como si la clienta lo hubiera dicho: se le pide que lo escriba, sin pasar la conversación a una vendedora.
 */
import { describe, expect, it } from "vitest";
import { CONFIG_POR_DEFECTO, normalizarConfig } from "../../src/config";
import { promptEstable, promptParaFugas, reglaVentaEnLinea } from "../../src/dcasa/prompt";
import { analizar, detectarOfreceVendedora, detectarTiendaFisica, notaDeCorreccion } from "../../src/dcasa/salvaguardas";
import { transcripcionLegible } from "../../src/motor/transcribir";
import { crearMundo, type Mundo } from "../helpers/mundo";

const FRASE = "Baby Caleb vende únicamente por internet, con entrega a domicilio en Panamá. No tenemos local ni atención en persona.";
const ctxBase = { textoDelPrompt: "", cifrasConocidas: new Set<number>(), preciosProducto: new Set<number>() };

describe("transcripcionLegible (3.8)", () => {
  it("deja pasar lo que se entiende, sin espacios sobrantes", () => {
    expect(transcripcionLegible("  busco pañales   talla 3  ")).toBe("busco pañales talla 3");
    expect(transcripcionLegible("¿Cuánto cuesta el envío a Arraiján?")).toBe("¿Cuánto cuesta el envío a Arraiján?");
    expect(transcripcionLegible("Thank you, I need diapers size 2")).toBe("Thank you, I need diapers size 2");
  });

  it("vacía, nula o sin letras no se entiende", () => {
    for (const t of [null, undefined, "", "   ", "...", "¿?", "a", "1 2 3"]) expect(transcripcionLegible(t)).toBeNull();
  });

  it("las frases de relleno de Whisper (ruido, silencio, música) no son lo que dijo la clienta", () => {
    for (const t of [
      "Subtítulos realizados por la comunidad de Amara.org",
      "[Música]",
      "(risas)",
      "Gracias por ver el video.",
      "¡Gracias!",
      "Thanks for watching!",
      "Suscríbete al canal",
    ]) {
      expect(transcripcionLegible(t), t).toBeNull();
    }
  });

  it("letras de otros alfabetos o las raras que salen con ruido tampoco (caso real, la conversación 22)", () => {
    for (const t of ["Привет как дела", "你好你好", "þæð þæð", "مرحبا بك"]) expect(transcripcionLegible(t), t).toBeNull();
  });

  it("una frase normal que trae «gracias» no se confunde con el relleno", () => {
    expect(transcripcionLegible("Gracias, quiero la talla 4")).toBe("Gracias, quiero la talla 4");
  });
});

describe("la nota de voz ilegible en el motor (3.8)", () => {
  const AUDIO = { adjuntos: [{ tipo: "audio" as const, mime: "audio/ogg", nombre: "nota.ogg", bytes: new Uint8Array([1, 2, 3, 4]) }] };

  function conTranscripcion(dice: string): Mundo {
    return crearMundo({ transcribir: async () => dice });
  }

  it("una transcripción de relleno no llega al modelo: se le pide que lo escriba y no se pasa a una vendedora", async () => {
    const m = conTranscripcion("Subtítulos realizados por la comunidad de Amara.org");
    const g = m.guion([{ texto: "Disculpe, no logré entender bien su nota de voz. ¿Me lo puede escribir, por favor?" }]);
    await m.conversar("", AUDIO);
    const visto = g.prompts().at(-1)!;
    expect(visto).not.toContain("Amara");
    expect(visto).toContain("nota de voz que no puedes escuchar o que no se entendió");
    expect(visto).toContain("No pases la conversación a una vendedora por esto");
    expect(visto).not.toContain("dile que una vendedora la escucha");
    expect(m.odoo.de("pasar_a_vendedora")).toHaveLength(0);
  });

  it("una transcripción que se entiende llega tal cual, sin la nota de pedir que lo escriba", async () => {
    const m = conTranscripcion("busco toallitas húmedas");
    const g = m.guion([{ texto: "Con gusto, le busco las toallitas." }]);
    await m.conversar("", AUDIO);
    const visto = g.prompts().at(-1)!;
    expect(visto).toContain("busco toallitas húmedas");
    expect(visto).not.toContain("que no se entendió");
  });
});

describe("venta_solo_en_linea en la configuración (3.1)", () => {
  it("de fábrica vacía (hay tienda): sin regla en el prompt", () => {
    expect(CONFIG_POR_DEFECTO.venta_solo_en_linea).toBe("");
    expect(normalizarConfig({}).venta_solo_en_linea).toBe("");
    expect(reglaVentaEnLinea(CONFIG_POR_DEFECTO)).toBe("");
    expect(promptEstable(CONFIG_POR_DEFECTO)).not.toContain("Venta solo en línea");
  });

  it("se normaliza: espacios de más, tope de 400 caracteres y nada que no sea texto", () => {
    expect(normalizarConfig({ venta_solo_en_linea: `  ${FRASE.replace(/ /g, "   ")}\n` }).venta_solo_en_linea).toBe(FRASE);
    expect(normalizarConfig({ venta_solo_en_linea: "x".repeat(500) }).venta_solo_en_linea).toHaveLength(400);
    expect(normalizarConfig({ venta_solo_en_linea: 42 }).venta_solo_en_linea).toBe("");
  });

  it("con la frase, el prompt la trae tal cual y prohíbe ofrecer un local; decirla no cuenta como fuga", () => {
    const cfg = normalizarConfig({ nombre_publico: "el equipo de Baby Caleb", venta_solo_en_linea: FRASE });
    const p = promptEstable(cfg);
    expect(p).toContain(`«${FRASE}»`);
    expect(p).toMatch(/Nunca ofrezcas visitar, pasar a buscar, retirar ni «cómo llegar»/);
    expect(promptParaFugas(cfg)).not.toContain(FRASE);
  });
});

describe("detectarTiendaFisica (3.1)", () => {
  it("encuentra la invitación a un local, «cómo llegar» y la página Visítanos", () => {
    for (const t of [
      "Puede pasar a buscarlo a nuestra tienda cuando guste.",
      "Visite nuestro local en Vía España.",
      "Le dejo cómo llegar: https://maps.example.com/x",
      "Encuentre la dirección en /visitanos",
      "Tenemos una tienda en Albrook.",
      "Estamos ubicados frente al parque.",
    ]) {
      expect(detectarTiendaFisica(t).length, t).toBeGreaterThan(0);
    }
  });

  it("deja pasar lo negado, la tienda en línea, la web y el local de la agencia del interior", () => {
    for (const t of [
      FRASE,
      "No tenemos local: todo es con entrega a domicilio.",
      "No es posible pasar a retirar.",
      "Puede verlo en la tienda en línea.",
      "Visite la página de la tienda para ver las fotos.",
      "El paquete se retira en el local de la agencia de envíos.",
    ]) {
      expect(detectarTiendaFisica(t), t).toEqual([]);
    }
  });

  it("solo cuenta como grave cuando el negocio vende solo en línea", () => {
    const texto = "Con gusto. Puede pasar a buscarlo a nuestra tienda.";
    expect(analizar(texto, { ...ctxBase, soloEnLinea: true }).graves.map((g) => g.tipo)).toContain("tienda_fisica");
    expect(analizar(texto, ctxBase).graves.map((g) => g.tipo)).not.toContain("tienda_fisica");
    expect(notaDeCorreccion([{ tipo: "tienda_fisica", detalle: "pasar a buscar" }])).toMatch(/no hay tienda física/);
  });
});

describe("detectarOfreceVendedora (3.2)", () => {
  it("encuentra la oferta de pasarle con una persona", () => {
    for (const t of [
      "¿O prefiere que le atienda una vendedora?",
      "Si gusta, le paso con alguien del equipo.",
      "Una asesora le escribe en un momento.",
      "¿Desea hablar con una persona?",
    ]) {
      expect(detectarOfreceVendedora(t).length, t).toBeGreaterThan(0);
    }
  });

  it("no confunde a quien recibe el pedido ni el «persona» de una pregunta suelta", () => {
    for (const t of [
      "¿Desea que alguien más lo reciba?",
      "¿Le preparo la cotización para la persona que lo recibe?",
      "Quedo atenta para enviarle el enlace de pago.",
      "Y si prefieres, escríbeme *persona*.",
    ]) {
      expect(detectarOfreceVendedora(t), t).toEqual([]);
    }
  });

  it("solo es grave en un seguimiento (sinOfrecerPersona)", () => {
    const texto = "¿Pudo ver los pañales? ¿O prefiere que le atienda una vendedora?";
    expect(analizar(texto, { ...ctxBase, sinOfrecerPersona: true }).graves.map((g) => g.tipo)).toContain("ofrece_vendedora");
    expect(analizar(texto, ctxBase).graves.map((g) => g.tipo)).not.toContain("ofrece_vendedora");
  });
});

describe("el seguimiento con la guardia nueva (3.1 y 3.2)", () => {
  const pedir = (m: Mundo, ultimo: number) =>
    m.motor.seguimiento({ conversacion_id: 12, numero: 1, contexto: { interes: "pañales", ultimo_mensaje_ts: new Date(ultimo).toISOString() } });

  async function interesada(m: Mundo) {
    m.guion([{ texto: "Tenemos pañales en varias tallas. ¿Para qué talla los busca?" }]);
    await m.conversar("hola, busco pañales");
    return m.ahora();
  }

  it("se quita la oración que ofrece una vendedora y lo demás sale", async () => {
    const m = crearMundo();
    const ultimo = await interesada(m);
    await m.pasar(5 * 3600_000);
    m.guion([{ texto: "¿Pudo ver los pañales que le mostré? ¿O prefiere que le atienda una vendedora?" }]);
    const r = await pedir(m, ultimo);
    expect(r).toMatchObject({ ok: true });
    const enviado = m.canal.textos.at(-1) ?? "";
    expect(enviado).not.toMatch(/vendedora/);
  });

  it("sin tienda física se quita la invitación a pasar por el local", async () => {
    const m = crearMundo({ config: { venta_solo_en_linea: FRASE } });
    const ultimo = await interesada(m);
    await m.pasar(5 * 3600_000);
    m.guion([{ texto: "¿Pudo ver los pañales? También puede pasar a buscarlos a nuestra tienda." }]);
    await pedir(m, ultimo);
    const enviado = m.canal.textos.at(-1) ?? "";
    expect(enviado).not.toMatch(/nuestra tienda/);
  });
});
