// El reloj del examen: el Worker corre «el día del examen» (EXAMEN_DESFASE_MS = fecha del examen − ahora), igual que el Odoo de al
// lado (scripts/examen_caleb_reloj.py). El reloj sigue andando; solo está corrido. Los temporizadores no cambian.
const desfase = Number(process.env.EXAMEN_DESFASE_MS ?? 0);
if (desfase) {
  const Real = Date;
  class Corrida extends Real {
    constructor(...a: unknown[]) {
      if (a.length === 0) super(Real.now() + desfase);
      else super(...(a as [number]));
    }
    static now(): number {
      return Real.now() + desfase;
    }
  }
  globalThis.Date = Corrida as DateConstructor;
}
export {};
