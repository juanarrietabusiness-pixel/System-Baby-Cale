/**
 * Cuánto calla el asistente cuando una persona atiende (2026-12-19, «Caleb pelea con Yuli»): la configuración que manda Odoo
 * (`pausa_al_atender` / `pausa_al_pasar`) y hasta cuándo dura cada modo (`finDePausa`).
 */
import { describe, expect, it } from "vitest";
import { CONFIG_POR_DEFECTO, finDePausa, MAX_PAUSA_MINUTOS, normalizarConfig } from "../src/config";

describe("pausa del asistente en la configuración", () => {
  it("un Odoo viejo (sin las claves nuevas): son los minutos de siempre, para atender y para pasar", () => {
    expect(CONFIG_POR_DEFECTO.pausa_al_atender).toEqual({ modo: "minutos", minutos: 120 });
    const c = normalizarConfig({ pausa_por_defecto_minutos: 15 });
    expect(c.pausa_al_atender).toEqual({ modo: "minutos", minutos: 15 });
    expect(c.pausa_al_pasar).toEqual({ modo: "minutos", minutos: 15 });
  });

  it("lee los tres modos; al pasar, sin clave, igual que al atender", () => {
    expect(normalizarConfig({ pausa_al_atender: { modo: "hasta_devolver", minutos: 0 } }).pausa_al_pasar).toEqual({ modo: "hasta_devolver", minutos: 0 });
    const c = normalizarConfig({ pausa_al_atender: { modo: "resto_del_dia", minutos: 0 }, pausa_al_pasar: { modo: "minutos", minutos: 240 } });
    expect(c.pausa_al_atender).toEqual({ modo: "resto_del_dia", minutos: 0 });
    expect(c.pausa_al_pasar).toEqual({ modo: "minutos", minutos: 240 });
  });

  it("lo que no se entiende no deja al asistente mudo ni hablando encima: queda lo de antes", () => {
    const c = normalizarConfig({ pausa_por_defecto_minutos: 30, pausa_al_atender: { modo: "siempre" }, pausa_al_pasar: "x" });
    expect(c.pausa_al_atender).toEqual({ modo: "minutos", minutos: 30 });
    expect(c.pausa_al_pasar).toEqual({ modo: "minutos", minutos: 30 });
    expect(normalizarConfig({ pausa_al_atender: { modo: "minutos", minutos: -5 } }).pausa_al_atender).toEqual({ modo: "minutos", minutos: 1 });
    expect(normalizarConfig({ pausa_al_atender: { modo: "minutos", minutos: 10 ** 9 } }).pausa_al_atender.minutos).toBe(MAX_PAUSA_MINUTOS);
  });
});

describe("finDePausa", () => {
  const zona = "America/Panama";
  it("unos minutos", () => {
    const t = Date.parse("2026-10-09T15:00:00Z");
    expect(finDePausa({ modo: "minutos", minutos: 15 }, t, zona)).toBe(t + 15 * 60_000);
  });

  it("el resto del día: hasta la medianoche de Panamá (05:00 UTC), la misma que calcula Odoo", () => {
    expect(finDePausa({ modo: "resto_del_dia", minutos: 0 }, Date.parse("2026-10-09T15:00:00Z"), zona)).toBe(Date.parse("2026-10-10T05:00:00Z"));
    expect(finDePausa({ modo: "resto_del_dia", minutos: 0 }, Date.parse("2026-10-10T04:30:20Z"), zona)).toBe(Date.parse("2026-10-10T05:00:00Z"));
    expect(finDePausa({ modo: "resto_del_dia", minutos: 0 }, Date.parse("2026-10-10T05:00:00Z"), zona)).toBe(Date.parse("2026-10-11T05:00:00Z"));
  });

  it("hasta que la devuelvan: el tope de dos semanas (la devuelve Odoo)", () => {
    const t = Date.parse("2026-10-09T15:00:00Z");
    expect(finDePausa({ modo: "hasta_devolver", minutos: 0 }, t, zona)).toBe(t + 14 * 24 * 3600_000);
  });
});
