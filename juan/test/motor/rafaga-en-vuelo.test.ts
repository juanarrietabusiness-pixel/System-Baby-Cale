// Incidente del 2026-12-14 (conversación 318, WhatsApp por QR): el bot pidió la ubicación, la clienta contestó con una dirección EN
// EL MISMO MINUTO y Juan se quedó callado 5 minutos, hasta que ella escribió «Hola??». Odoo guardó el mensaje a tiempo: la espera fue
// dentro de Juan. Estas pruebas reproducen las causas (con el reloj de mentira del mundo) y fijan el arreglo:
//   · la IA falló en ese turno y el motor reintentaba EN SILENCIO a 1 y a 5 min: el «Hola??» adelantó el de los 5 min;
//   · las llamadas a la IA no tenían plazo: un proveedor colgado frenaba el turno (y la conversación entera) sin pasar al respaldo;
//   · si la clienta escribía mientras ese turno fallaba, el reintento empujaba su ráfaga de 7 s a 1 o 5 min.
// Y descartan la otra sospecha: un mensaje que llega mientras el bot todavía manda sus burbujas NO se queda esperando.
// Los datos son de ejemplo: nada de la clienta real.
import { describe, expect, it } from "vitest";
import { PLAZO_DEL_TURNO_MS, PLAZO_POR_INTENTO_MS, REINTENTOS_DE_IA } from "../../src/motor/conversacion";
import { TEXTO_FALLO_TECNICO } from "../../src/dcasa/textos";
import { crearMundo } from "../helpers/mundo";

const PIDE_UBICACION = "Tiene razón, disculpe. ¿Me comparte su ubicación?";
const DIRECCION = "Edificio Ejemplo, San Francisco";
const LUGARES = "Para esa zona tenemos estos lugares de entrega: punto A o punto B. ¿Cuál le queda mejor?";

/** Cuándo quedó registrada como enviada la burbuja del bot que contiene `texto` (el reloj del mundo solo avanza; se mide aquí). */
function cuandoSalio(m: ReturnType<typeof crearMundo>, texto: string): number {
  const fila = m.motor.mensajes.ultimos(50).find((f) => f.rol === "bot" && f.texto.includes(texto));
  if (!fila) throw new Error(`no salió: ${texto}`);
  return fila.ts;
}

/** La primera parte del incidente: la clienta escribe, el bot le pide la ubicación (y la presentación sale delante). */
async function hastaPedirLaUbicacion() {
  const m = crearMundo();
  m.guion([{ texto: PIDE_UBICACION }]);
  await m.conversar("Quiero que me lo envíen");
  expect(m.canal.textos.join("\n")).toContain(PIDE_UBICACION);
  return m;
}

describe("incidente del 2026-12-14: la clienta contesta y Juan no se queda minutos callado", () => {
  it("si la IA falla en ese turno, en menos de un minuto la clienta recibe la disculpa honesta y pasa a una vendedora (antes: 5 min de silencio)", async () => {
    const m = await hastaPedirLaUbicacion();
    const enviadasAntes = m.canal.textos.length;
    m.guion([{ error: new Error("overloaded") }]); // el principal y su último intento fallan, en los dos turnos
    await m.escribir(DIRECCION);
    const escrito = m.ahora();
    await m.pasar(60_000);
    const nuevas = m.canal.textos.slice(enviadasAntes);
    expect(nuevas).toEqual([TEXTO_FALLO_TECNICO]);
    // 15 s de ráfaga (la del mundo de pruebas) + el reintento de los 20 s: la disculpa sale a los 35 s, no a los 6 min.
    expect(cuandoSalio(m, TEXTO_FALLO_TECNICO) - escrito).toBe(15_000 + REINTENTOS_DE_IA[0]);
    await m.pasar(60_000); // la cola le entrega el aviso a Odoo
    expect(m.odoo.de("pasar_a_vendedora")).toHaveLength(1);
    expect(String(m.odoo.de("pasar_a_vendedora")[0].args.motivo)).toMatch(/Falla técnica/);
  });

  it("si la IA falla una vez y vuelve, contesta en el reintento de los 20 s, sin que la clienta tenga que escribir «Hola??»", async () => {
    const m = await hastaPedirLaUbicacion();
    const enviadasAntes = m.canal.textos.length;
    m.guion([{ error: new Error("overloaded") }]);
    await m.escribir(DIRECCION);
    const escrito = m.ahora();
    await m.pasar(16_000); // la ráfaga: el turno falla
    expect(m.canal.textos.length).toBe(enviadasAntes);
    m.guion([{ texto: LUGARES }]);
    await m.pasar(REINTENTOS_DE_IA[0] + 1_000);
    expect(m.canal.textos.slice(enviadasAntes)).toEqual([LUGARES]);
    expect(cuandoSalio(m, LUGARES) - escrito).toBe(15_000 + REINTENTOS_DE_IA[0]);
    expect(cuandoSalio(m, LUGARES) - escrito).toBeLessThan(60_000); // antes: 15 s + 1 min
    // Y no sale nada más después (ni la disculpa ni la respuesta otra vez).
    await m.pasar(10 * 60_000);
    expect(m.canal.textos.slice(enviadasAntes)).toEqual([LUGARES]);
  });

  it("un proveedor colgado se corta a su plazo (45 s) y contesta el siguiente intento (antes esperaba sin límite)", async () => {
    const m = await hastaPedirLaUbicacion();
    const enviadasAntes = m.canal.textos.length;
    m.guion([{ cuelga: true, alColgar: () => m.vencerPlazo() }, { texto: LUGARES }]);
    await m.escribir(DIRECCION);
    const escrito = m.ahora();
    const plazosAntes = m.plazos.length;
    await m.pasar(16_000);
    expect(m.plazos.slice(plazosAntes).map((p) => p.ms)[0]).toBe(PLAZO_POR_INTENTO_MS.anthropic);
    expect(m.canal.textos.slice(enviadasAntes)).toEqual([LUGARES]);
    // 15 s de ráfaga + 45 s colgado: la respuesta sale al minuto, no a los 5.
    expect(cuandoSalio(m, LUGARES) - escrito).toBe(15_000 + PLAZO_POR_INTENTO_MS.anthropic);
    expect(m.registros.some((r) => r.nivel === "error" && /falló/.test(r.mensaje))).toBe(true);
  });

  it("si todos los intentos se cuelgan, el turno entero no pasa de PLAZO_DEL_TURNO_MS y, tras un reintento, sale la disculpa", async () => {
    const m = await hastaPedirLaUbicacion();
    const enviadasAntes = m.canal.textos.length;
    m.guion([{ cuelga: true, alColgar: () => m.vencerPlazo() }]);
    // Cuatro preguntas: nivel «inteligente» → inteligente, rápido y el último intento (tres llamadas en el mismo turno).
    await m.escribir("¿Llega hoy? ¿Cuánto cuesta el envío? ¿A qué hora? ¿Puedo pagar al recibir?");
    const escrito = m.ahora();
    const plazosAntes = m.plazos.length;
    await m.pasar(16_000);
    const delPrimerTurno = m.plazos.slice(plazosAntes).map((p) => p.ms);
    expect(delPrimerTurno).toEqual([45_000, 45_000, PLAZO_DEL_TURNO_MS - 90_000]);
    expect(delPrimerTurno.reduce((a, b) => a + b, 0)).toBe(PLAZO_DEL_TURNO_MS);
    expect(m.canal.textos.length).toBe(enviadasAntes);
    // El reintento (a los 20 s) también se cuelga: entonces la disculpa y una vendedora, todo en menos de 4 min.
    await m.pasar(4 * 60_000);
    expect(m.canal.textos.slice(enviadasAntes)).toEqual([TEXTO_FALLO_TECNICO]);
    // 15 s de ráfaga + 100 s colgado + 20 s + otros 100 s colgado = 235 s.
    expect(cuandoSalio(m, TEXTO_FALLO_TECNICO) - escrito).toBe(15_000 + PLAZO_DEL_TURNO_MS + REINTENTOS_DE_IA[0] + PLAZO_DEL_TURNO_MS);
    expect(cuandoSalio(m, TEXTO_FALLO_TECNICO) - escrito).toBeLessThan(4 * 60_000);
  });

  it("si la clienta escribe mientras un turno falla, su ráfaga de 7 s no se empuja al reintento: se contestan juntos enseguida", async () => {
    const m = await hastaPedirLaUbicacion();
    m.deps.bufferMs = 7_000; // la ráfaga de producción (BUFFER_SEGUNDOS_POR_DEFECTO)
    const enviadasAntes = m.canal.textos.length;
    let escritoHola = 0;
    m.guion([
      {
        error: new Error("overloaded"),
        alGenerar: async () => {
          escritoHola = m.ahora();
          await m.escribir("Hola??");
        },
      },
      { error: new Error("overloaded") },
    ]);
    await m.escribir(DIRECCION);
    await m.pasar(8_000); // la ráfaga de la dirección: el turno falla y, mientras, llega «Hola??»
    expect(escritoHola).toBeGreaterThan(0);
    expect(m.motor.kv.numero("t_rafaga")).toBe(escritoHola + 7_000);
    m.guion([{ texto: LUGARES }]);
    await m.pasar(8_000);
    expect(m.canal.textos.slice(enviadasAntes)).toEqual([LUGARES]);
    // El modelo vio la dirección y el «Hola??» en el mismo turno.
    const ultimo = m.modelo.prompts().at(-1) ?? "";
    expect(ultimo).toContain(DIRECCION);
    expect(ultimo).toContain("Hola??");
  });

  it("un mensaje que llega mientras el bot todavía manda sus burbujas se contesta en su ráfaga, sin esperar a otro mensaje", async () => {
    const m = crearMundo();
    m.guion([{ texto: PIDE_UBICACION }, { texto: LUGARES }]);
    await m.escribir("Quiero que me lo envíen");
    // El canal se queda «enviando» (el puente QR manda burbujas con pausas de escritura).
    let abrir!: () => void;
    m.canal.puerta = new Promise<void>((r) => (abrir = r));
    const turno = m.pasar(16_000);
    for (let i = 0; i < 50 && m.canal.intentos.length === 0; i++) await new Promise((r) => setTimeout(r, 0));
    expect(m.canal.intentos.length).toBe(1);
    // La dirección llega con la alarma en curso (Cloudflare no corre otra a la vez).
    await m.escribir(DIRECCION);
    const escrito = m.ahora();
    m.canal.puerta = null;
    abrir();
    await turno;
    // Al terminar, la alarma queda fijada para la ráfaga de la dirección (no se perdió con el «procesando»).
    expect(m.alarmaProgramada()).not.toBeNull();
    expect(m.alarmaProgramada()!).toBeLessThanOrEqual(escrito + m.deps.bufferMs);
    await m.pasar(m.deps.bufferMs + 1_000);
    expect(m.canal.textos.join("\n")).toContain(LUGARES);
    expect(m.modelo.prompts().at(-1) ?? "").toContain(DIRECCION);
  });
});
