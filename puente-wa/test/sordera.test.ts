import { describe, expect, it } from "vitest";
import { evaluarSordera, inicioDeLaVentana, leerConfigSordera, normalizarSordera, SORDERA_POR_DEFECTO, sorderaNueva } from "../src/sordera";
import { diarioNuevo, normalizarDiario } from "../src/vigilancia";

const MIN = 60_000;
const T0 = Date.UTC(2026, 11, 10, 8, 0, 0);
const cfg = { ilegibles: 5, minutos: 10, reavisoMinutos: 120 };

describe("leerConfigSordera", () => {
  it("por defecto 5 en 10 min; se cambia por variables, con topes sensatos", () => {
    expect(leerConfigSordera({})).toEqual({ ...SORDERA_POR_DEFECTO, reavisoMinutos: 120 });
    expect(leerConfigSordera({ SORDERA_ILEGIBLES: "8", SORDERA_MINUTOS: "30", ALERTA_REAVISO_MINUTOS: "60" })).toEqual({ ilegibles: 8, minutos: 30, reavisoMinutos: 60 });
    // con 1, un solo mensaje raro reiniciaría el contenedor
    expect(leerConfigSordera({ SORDERA_ILEGIBLES: "1", SORDERA_MINUTOS: "0" })).toMatchObject({ ilegibles: 2, minutos: 2 });
    expect(leerConfigSordera({ SORDERA_ILEGIBLES: "abc" }).ilegibles).toBe(5);
  });
});

describe("evaluarSordera", () => {
  it("sano: nada", () => {
    const r = evaluarSordera({ ilegibles: 0, legibles: 10 }, sorderaNueva(), T0, cfg);
    expect(r).toEqual({ estado: sorderaNueva(), accion: "nada", avisos: [] });
  });

  it("menos del umbral, o más legibles que ilegibles, o sin sesión vinculada: nada", () => {
    expect(evaluarSordera({ ilegibles: 4, legibles: 0 }, sorderaNueva(), T0, cfg).accion).toBe("nada");
    expect(evaluarSordera({ ilegibles: 6, legibles: 6 }, sorderaNueva(), T0, cfg).accion).toBe("nada");
    expect(evaluarSordera({ ilegibles: 50, legibles: 0 }, sorderaNueva(), T0, cfg, false).accion).toBe("nada");
  });

  it("sordo por primera vez: reiniciar y avisar (sin pedir QR todavía)", () => {
    const r = evaluarSordera({ ilegibles: 5, legibles: 1 }, sorderaNueva(), T0, cfg);
    expect(r.accion).toBe("reiniciar");
    expect(r.estado).toMatchObject({ reinicioEn: T0, reinicios: 1, avisoQrEn: null, ultimaVezEn: T0 });
    expect(r.avisos.map((a) => a.tipo)).toEqual(["sordera"]);
    expect(r.avisos[0].texto).toContain("5 ilegibles en 10 min");
    expect(r.avisos[0].texto).not.toMatch(/\d{8,}/); // ningún número de teléfono
  });

  it("sigue sordo tras reiniciar: NO reinicia otra vez; pide el QR y lo repite cada reaviso", () => {
    const tras = evaluarSordera({ ilegibles: 5, legibles: 0 }, sorderaNueva(), T0, cfg).estado;
    const r1 = evaluarSordera({ ilegibles: 5, legibles: 0 }, tras, T0 + 3 * MIN, cfg);
    expect(r1.accion).toBe("nada");
    expect(r1.avisos.map((a) => a.tipo)).toEqual(["sordera_qr"]);
    expect(r1.avisos[0].texto).toContain("Hace falta vincular con QR de nuevo");
    const r2 = evaluarSordera({ ilegibles: 9, legibles: 0 }, r1.estado, T0 + 60 * MIN, cfg);
    expect(r2.avisos).toEqual([]);
    const r3 = evaluarSordera({ ilegibles: 9, legibles: 0 }, r2.estado, T0 + 124 * MIN, cfg);
    expect(r3.avisos[0].texto).toMatch(/^Sigue igual\./);
  });

  it("sano un rato entero tras el reinicio: se da por resuelto (y, si había pedido QR, avisa que volvió)", () => {
    const tras = evaluarSordera({ ilegibles: 5, legibles: 0 }, sorderaNueva(), T0, cfg).estado;
    const pronto = evaluarSordera({ ilegibles: 0, legibles: 0 }, tras, T0 + 5 * MIN, cfg);
    expect(pronto.estado.reinicioEn).toBe(T0); // todavía en observación
    const resuelto = evaluarSordera({ ilegibles: 0, legibles: 3 }, tras, T0 + 10 * MIN, cfg);
    expect(resuelto.estado).toMatchObject({ reinicioEn: null, avisoQrEn: null, reinicios: 1 });
    expect(resuelto.avisos).toEqual([]); // el reinicio lo arregló: no hace falta otro aviso
    const conQr = evaluarSordera({ ilegibles: 5, legibles: 0 }, tras, T0 + 2 * MIN, cfg).estado;
    const volvio = evaluarSordera({ ilegibles: 0, legibles: 2 }, conQr, T0 + 15 * MIN, cfg);
    expect(volvio.avisos.map((a) => a.tipo)).toEqual(["sordera_recuperada"]);
  });
});

describe("inicioDeLaVentana", () => {
  it("los últimos `minutos`, pero nunca antes del minuto SIGUIENTE al reinicio (lo que lo causó no cuenta dos veces)", () => {
    expect(inicioDeLaVentana(sorderaNueva(), T0, cfg)).toBe(T0 - 10 * MIN);
    const reinicio = T0 - 3 * MIN + 20_000; // a los 20 s de un minuto
    expect(inicioDeLaVentana({ ...sorderaNueva(), reinicioEn: reinicio }, T0, cfg)).toBe(T0 - 2 * MIN);
    expect(inicioDeLaVentana({ ...sorderaNueva(), reinicioEn: T0 - 60 * MIN }, T0, cfg)).toBe(T0 - 10 * MIN);
  });
});

describe("el diario guarda la sordera y las salidas propias", () => {
  it("un diario de antes (sin estos campos) se normaliza sin NaN", () => {
    const viejo = { ...diarioNuevo() } as any;
    delete viejo.sordera;
    delete viejo.salidasPropias;
    delete viejo.ultimaSalidaPropia;
    const d = normalizarDiario(viejo);
    expect(d.sordera).toEqual(sorderaNueva());
    expect(d.salidasPropias).toBe(0);
    expect(d.ultimaSalidaPropia).toBeNull();
    expect(normalizarSordera({ reinicioEn: "x" as any, reinicios: 3 })).toEqual({ ...sorderaNueva(), reinicios: 3 });
  });
});
