/**
 * `enviar_video_producto(codigo)` (2026-12-17): herramienta local, como la de la foto. Odoo pone `video` en la ficha del producto solo
 * si tiene (`dcasa_video`, publicado); el Worker guarda ese enlace y al modelo le deja `tiene_video: true`. Solo sale un video que Odoo
 * devolvió para ese código, uno por respuesta, y por el canal que lo sabe mandar (si no, su enlace en el texto).
 */
import { describe, expect, it } from "vitest";
import { procesarResultado, RegistroDelTurno } from "../../src/motor/herramientas";
import type { CanalId, Entrante, ResultadoEnvio, Saliente } from "../../src/canales/tipos";
import { CATALOGO } from "../helpers/odooFalso";
import { crearMundo, type Mundo } from "../helpers/mundo";

const RUTA = "/web/content/product.template/1/dcasa_video/video.mp4?unique=abc123";
const ENLACE = `https://dcasapty.com${RUTA}`;
const ver = (codigo: string) => ({ nombre: "ver_producto", args: { codigo } });
const video = (codigo: string) => ({ nombre: "enviar_video_producto", args: { codigo } });

/** El Odoo falso con la Cama Queen con video (la ficha y la búsqueda lo traen, como `_j_ficha_corta`). */
function mundoConVideo(op: Parameters<typeof crearMundo>[0] = {}): Mundo {
  const m = crearMundo({ canal: "whatsapp_qr", ...op });
  m.canal.cap = { ...m.canal.cap, videos: true };
  const conVideo = (p: (typeof CATALOGO)[number]) => (p.codigo === "CAMA-Q-001" ? { ...p, video: RUTA } : p);
  m.odoo.manejadores.ver_producto = (a) => {
    const p = CATALOGO.find((x) => x.codigo === String(a.codigo));
    if (!p) throw new Error("producto no encontrado");
    return { producto: { ...conVideo(p), galeria: [p.foto] } };
  };
  m.odoo.manejadores.buscar_productos = () => ({ productos: CATALOGO.map(conVideo) });
  return m;
}

describe("el video de un producto sale por el canal como video", () => {
  it("el modelo solo sabe que hay (tiene_video), y el video sale con el nombre de pie, sin copia en Odoo", async () => {
    const m = mundoConVideo();
    const g = m.guion([{ llamadas: [ver("CAMA-Q-001")] }, { llamadas: [video("CAMA-Q-001")] }, { texto: "Te lo envío por aquí." }]);
    await m.conversar("¿tienes un video de la cama queen?");
    const loQueVio = g.prompts()[1];
    expect(loQueVio).toContain("tiene_video");
    expect(loQueVio).not.toContain("dcasa_video");
    expect(m.canal.medios).toEqual([
      { tipo: "video", url: ENLACE, nombre: "Cama Queen Milán", pie: "Cama Queen Milán", mime: "video/mp4", sinCopia: true },
    ]);
    expect(m.canal.ultimaSalida!.burbujas.join("\n")).toContain("Te lo envío por aquí");
    await m.pasar(1_000);
    const saliente = m.odoo.mensajes.filter((x) => x.autor === "bot").at(-1)!;
    expect(saliente.texto).toContain("[Video enviado: Cama Queen Milán]");
    expect(saliente.adjuntos ?? []).toEqual([]);
  });

  it("también sirve el video que trajo buscar_productos (y el código en minúsculas)", async () => {
    const m = mundoConVideo();
    m.guion([{ llamadas: [{ nombre: "buscar_productos", args: { consulta: "cama" } }] }, { llamadas: [video("cama-q-001")] }, { texto: "Ahí va." }]);
    await m.conversar("video de la cama");
    expect(m.canal.medios.map((x) => x.url)).toEqual([ENLACE]);
  });

  it("consultado en un turno anterior: el Worker le pregunta a Odoo otra vez (el enlace cambia con el video)", async () => {
    const m = mundoConVideo();
    m.guion([{ llamadas: [ver("CAMA-Q-001")] }, { texto: "La Cama Queen Milán está disponible." }]);
    await m.conversar("¿tienen la cama queen?");
    const antes = m.odoo.de("ver_producto").length;
    m.guion([{ llamadas: [video("CAMA-Q-001")] }, { texto: "Te lo envío." }]);
    await m.conversar("¿me la muestras en video?");
    expect(m.odoo.de("ver_producto").length).toBe(antes + 1);
    expect(m.canal.medios.map((x) => x.tipo)).toEqual(["video"]);
  });
});

describe("el modelo no puede mandar cualquier video", () => {
  it("un producto sin video: no sale nada y se le dice que no lo prometa", async () => {
    const m = mundoConVideo();
    const g = m.guion([{ llamadas: [ver("SOFA-3P-002")] }, { llamadas: [video("SOFA-3P-002")] }, { texto: "Ese no tiene video; te mando la foto." }]);
    await m.conversar("video del sofá");
    expect(m.canal.medios).toHaveLength(0);
    expect(g.prompts()[2]).toContain("no tiene video");
  });

  it("un código inventado o una dirección en vez del código no mandan nada", async () => {
    const m = mundoConVideo();
    m.guion([{ llamadas: [video("https://malo.example/virus.mp4"), video("INVENTADO-999")] }, { texto: "No tengo ese video." }]);
    await m.conversar("mándame el video");
    expect(m.canal.medios).toHaveLength(0);
  });

  it("un video por respuesta", async () => {
    const m = mundoConVideo();
    m.odoo.manejadores.buscar_productos = () => ({
      productos: CATALOGO.slice(0, 2).map((p, i) => ({ ...p, video: `/web/content/product.template/${i + 1}/dcasa_video/video.mp4?unique=v${i}` })),
    });
    const g = m.guion([{ llamadas: [{ nombre: "buscar_productos", args: { consulta: "" } }] }, { llamadas: [video("CAMA-Q-001"), video("SOFA-3P-002")] }, { texto: "Te mando el de la cama." }]);
    await m.conversar("videos de la cama y del sofá");
    expect(m.canal.medios.filter((x) => x.tipo === "video")).toHaveLength(1);
    expect(g.prompts()[2]).toContain("Ya va un video en esta respuesta");
  });

  it("procesarResultado: el enlace va al registro y no al modelo; sin código no es un producto", () => {
    const reg = new RegistroDelTurno();
    const salida = procesarResultado({ productos: [{ codigo: "cama-q-001", nombre: "Cama", video: RUTA }, { video: "https://x.example/v.mp4" }] }, reg, "https://dcasapty.com") as {
      productos: Record<string, unknown>[];
    };
    expect(salida.productos[0]).toEqual({ codigo: "cama-q-001", nombre: "Cama", tiene_video: true });
    expect(reg.videos.get("CAMA-Q-001")).toEqual({ url: ENLACE, nombre: "Cama" });
    expect(salida.productos[1]).toEqual({ video: "https://x.example/v.mp4" });
    expect(reg.videos.size).toBe(1);
    // Una dirección que no es https ni del sitio no se guarda, y tampoco le llega al modelo.
    const otro = new RegistroDelTurno();
    expect(procesarResultado({ codigo: "X", video: "http://inseguro.example/v.mp4" }, otro, undefined)).toEqual({ codigo: "X" });
    expect(otro.videos.size).toBe(0);
  });
});

describe("el canal que no manda videos y el eco", () => {
  it("sin la capacidad de video, sale su enlace en el texto", async () => {
    const m = mundoConVideo();
    m.canal.cap = { ...m.canal.cap, videos: false };
    m.guion([{ llamadas: [ver("CAMA-Q-001")] }, { llamadas: [video("CAMA-Q-001")] }, { texto: "Te lo envío." }]);
    await m.conversar("video de la cama");
    expect(m.canal.medios).toHaveLength(0);
    expect(m.canal.ultimaSalida!.burbujas.join("\n")).toContain(`Cama Queen Milán: ${ENLACE}`);
  });

  it("Messenger: el video que manda el bot vuelve como eco sin texto, y no es una vendedora", async () => {
    const m = mundoConVideo({ canal: "messenger", idExterno: "PSID-1", config: { canales_activos: { messenger: true } } });
    m.canal.cap = { ...m.canal.cap, ventana24h: true, maxTexto: 1900 };
    m.guion([{ llamadas: [ver("CAMA-Q-001")] }, { llamadas: [video("CAMA-Q-001")] }, { texto: "Te mando el video." }]);
    const acciones: string[] = [];
    const enviar = m.canal.enviar.bind(m.canal);
    m.canal.enviar = async (canal: CanalId, salida: Saliente): Promise<ResultadoEnvio> => {
      for (const _ of salida.medios) {
        const eco: Entrante = m.entrante(undefined, { propio: true, id_mensaje: `m_eco_video_${acciones.length}`, nombre: undefined, adjuntos: [{ tipo: "video", url: "https://cdn.fbsbx.com/eco.mp4" }] });
        acciones.push((await m.motor.ingest(eco)).accion);
      }
      return enviar(canal, salida);
    };
    await m.conversar("¿me mandas el video de la cama?");
    expect(acciones).toEqual(["eco"]);
    expect(m.motor.silencio()).toBe(false);
  });
});
