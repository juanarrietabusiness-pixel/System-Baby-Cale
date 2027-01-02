// Un Odoo de mentira que cumple el contrato de docs/JUAN.md y registra todo lo que se le pide.
import type { CanalId } from "../../src/canales/tipos";
import {
  OdooError,
  type CuerpoComentario,
  type CuerpoMensaje,
  type CuerpoUbicacion,
  type ResultadoUbicacion,
  type RespuestaComentario,
  type CuerpoSeguimientoHecho,
  type DefHerramienta,
  type EstadoOdoo,
  type OdooApi,
  type RespuestaMensaje,
  type ResultadoHerramienta,
} from "../../src/odoo/cliente";

/** Odoo contestó 422 con una explicación pensada para el modelo (lo que lanza un `BrianError`). */
export class RechazoDeOdoo extends Error {}

const objeto = (propiedades: Record<string, unknown>, requeridas: string[] = []) => ({ type: "object", properties: propiedades, required: requeridas });
const texto = (description: string) => ({ type: "string", description });

export const HERRAMIENTAS_DE_PRUEBA: DefHerramienta[] = [
  { nombre: "buscar_productos", descripcion: "Busca productos publicados por nombre, medida o categoría.", parametros: objeto({ consulta: texto("Qué busca"), categoria: texto("Categoría"), limite: { type: "number" } }, ["consulta"]) },
  { nombre: "ver_producto", descripcion: "Detalle de un producto por código.", parametros: objeto({ codigo: texto("Código") }, ["codigo"]) },
  { nombre: "listar_categorias", descripcion: "Categorías públicas.", parametros: objeto({}) },
  { nombre: "reglas_socios", descripcion: "Reglas del programa Socios D'CASA.", parametros: objeto({}) },
  { nombre: "horario_y_tienda", descripcion: "Dirección, horario y WhatsApp.", parametros: objeto({}) },
  { nombre: "saldo_puntos", descripcion: "Saldo de puntos de un socio (con PIN).", parametros: objeto({ celular: texto("Celular"), pin: texto("PIN") }, ["celular", "pin"]) },
  { nombre: "crear_oportunidad", descripcion: "Registra una oportunidad para las vendedoras.", parametros: objeto({ resumen: texto("Resumen"), interes: texto("Interés"), presupuesto: { type: "number" }, zona: texto("Zona de entrega"), cuando: texto("Para cuándo") }, ["resumen"]) },
  { nombre: "anotar_conversacion", descripcion: "Nota interna.", parametros: objeto({ nota: texto("Nota") }, ["nota"]) },
  { nombre: "pasar_a_vendedora", descripcion: "Pasa la conversación a una vendedora.", parametros: objeto({ motivo: texto("Motivo"), urgencia: { type: "string", enum: ["normal", "alta"] } }, ["motivo"]) },
  { nombre: "buscar_conocimiento", descripcion: "Busca en la base de conocimiento de la tienda (políticas, garantía, pagos...).", parametros: objeto({ consulta: texto("La pregunta") }, ["consulta"]) },
  {
    nombre: "cotizar",
    descripcion: "Arma la cotización del cliente y deja listo el PDF.",
    parametros: objeto({ lineas: { type: "array", items: objeto({ codigo: texto("Código"), cantidad: { type: "integer" }, opcion: texto("Tamaño o color") }, ["codigo"]) } }, ["lineas"]),
  },
  { nombre: "registrar_pregunta_sin_respuesta", descripcion: "Deja anotada una pregunta que la base de conocimiento no supo contestar.", parametros: objeto({ pregunta: texto("Lo que preguntó el cliente"), resumen: texto("Resumen") }, ["pregunta"]) },
  { nombre: "cotizar_envio", descripcion: "Cuánto cuesta el envío a un lugar, con la promoción vigente.", parametros: objeto({ lugar: texto("Barrio, PH o punto de referencia"), lugar_id: { type: "integer" } }) },
  { nombre: "agregar_envio", descripcion: "Suma el envío a la cotización de esta conversación.", parametros: objeto({ lugar_id: { type: "integer" }, cotizacion: { type: "string" } }, ["lugar_id"]) },
];

/**
 * tallas_de_hoy (2026-12-17) va aparte: con ella en la lista, cada turno de Caleb la pide antes de responder (y las pruebas que cuentan las
 * llamadas a Odoo cambiarían). Las que la prueban la suman a `odoo.defs`.
 */
export const DEF_TALLAS_DE_HOY: DefHerramienta = {
  nombre: "tallas_de_hoy",
  descripcion: "Todas las tallas de la tienda HOY, con su precio, su presentacion y si hay.",
  parametros: objeto({}),
};

/** Los lugares de envío de prueba, con la forma de lo que devuelve Odoo (`_juan_cotizar_envio`): la frase y el respaldo los arma el motor. */
export const ENVIOS = {
  villaLucre: {
    estado: "precio",
    lugar: { lugar_id: 77, nombre: "Villa Lucre", zona: "Zona: José Domingo Espinar · San Miguelito · Panamá" },
    envio_normal: 15,
    envio_normal_texto: "$15",
    envio_lleva_itbms: false,
    promocion: { nombre: "Envío Gratis Todo Noviembre", aplica: false, motivo: "sin_compra", condicional: true },
    frase_para_el_cliente:
      "El envío a Villa Lucre (José Domingo Espinar, San Miguelito) cuesta normalmente $15. Con la promoción de noviembre, en compras de más de $200 sin ITBMS, D'CASA te regala el envío: te sale gratis (te ahorras $15). La promoción es hasta el 30 de noviembre; después, el envío vuelve a su precio normal. No aplica si la compra lleva colchón.",
    cotizacion: null,
    instruccion: "Dile al cliente la frase tal cual.",
    respaldo_envio: {
      lugares: [{ nombres: ["Villa Lucre", "José Domingo Espinar", "San Miguelito"], normal: 15, final: 0, ahorro: 15, gratis: true, condicional: true, minimo: 200, compra: null, cargos: [], lleva_itbms: false }],
      total: null,
    },
  },
  colon: {
    estado: "precio",
    lugar: { lugar_id: 78, nombre: "Barrio Norte", zona: "Zona: Barrio Norte · Colón · Colón" },
    envio_normal: 90,
    envio_normal_texto: "$90",
    envio_lleva_itbms: false,
    promocion: { nombre: "Envío Gratis Todo Noviembre", aplica: false, motivo: "sin_compra", condicional: true },
    frase_para_el_cliente:
      "El envío a Barrio Norte (Colón) cuesta normalmente $90. Con la promoción de noviembre, en compras de más de $200 sin ITBMS, D'CASA te abona $20 del envío: te queda en $70. La promoción es hasta el 30 de noviembre; después, el envío vuelve a su precio normal. No aplica si la compra lleva colchón.",
    cotizacion: null,
    instruccion: "Dile al cliente la frase tal cual.",
    respaldo_envio: {
      lugares: [{ nombres: ["Barrio Norte", "Colón"], normal: 90, final: 70, ahorro: 20, gratis: false, condicional: true, minimo: 200, compra: null, cargos: [], lleva_itbms: false }],
      total: null,
    },
  },
};

/**
 * El envío que Odoo cotiza con el punto que compartió la clienta (`POST /ubicacion` → `resultado.envio`): la misma forma que el resultado
 * de `cotizar_envio`, con `por_ubicacion: true` (docs/UBICACION.md, «Contrato…» §1).
 */
export const ENVIO_POR_UBICACION = {
  estado: "precio",
  por_ubicacion: true,
  lugar: { lugar_id: 91, nombre: "Brisas del Golf", zona: "Zona: Rufina Alfaro · San Miguelito · Panamá" },
  envio_normal: 5,
  envio_normal_texto: "$5",
  envio_lleva_itbms: false,
  promocion: null,
  frase_para_el_cliente: "El envío a Brisas del Golf (Rufina Alfaro, San Miguelito) cuesta $5.",
  cotizacion: null,
  instruccion: "Dile al cliente la frase tal cual.",
  respaldo_envio: {
    lugares: [{ nombres: ["Brisas del Golf", "Rufina Alfaro", "San Miguelito"], normal: 5, final: 5, ahorro: null, gratis: false, condicional: false, minimo: null, compra: null, cargos: [], lleva_itbms: false }],
    total: null,
  },
};
export const ZONA_POR_UBICACION = "Brisas del Golf · Rufina Alfaro · San Miguelito";

/**
 * Las herramientas de la ubicación (docs/UBICACION.md): `enlace_de_ubicacion` (el enlace de un solo uso; en el WhatsApp de la API oficial
 * trae `boton_whatsapp: true`) y `guardar_indicaciones` (el número de casa o las indicaciones para el motorizado, en la ficha). No van en
 * la lista de siempre: la prueba que las usa las agrega.
 */
export const DEF_ENLACE_DE_UBICACION: DefHerramienta = {
  nombre: "enlace_de_ubicacion",
  descripcion: "Un enlace de un solo uso para que el cliente marque su punto de entrega en un mapa.",
  parametros: objeto({}),
};
export const DEF_GUARDAR_INDICACIONES: DefHerramienta = {
  nombre: "guardar_indicaciones",
  descripcion: "Guarda el número de casa o las indicaciones para el motorizado en la ficha de la clienta.",
  parametros: objeto({ texto: texto("Número de casa o indicaciones, como las dijo la clienta") }, ["texto"]),
};
export const ENLACE_DE_UBICACION = "https://babycaleb.com/u/s3cr3t0-de-un-solo-uso";
export const FRASE_DEL_ENLACE = `📍 Marque su casa en el mapa:\n${ENLACE_DE_UBICACION}\n1️⃣ Abra el enlace\n2️⃣ Toque «Mi ubicación» y permita\n3️⃣ Escriba su número de casa y toque «Sí, aquí es»`;

/** La base de conocimiento de prueba: cada entrada responde a ciertas palabras. */
export const CONOCIMIENTO = [
  { titulo: "Garantía y cambios", texto: "Los cambios se aceptan dentro de 8 días con la factura y el producto sin uso.", score: 0.82, palabras: ["garantia", "cambio", "cambios", "devolucion", "devolver"] },
  { titulo: "Formas de pago", texto: "Aceptamos efectivo, Yappy, transferencia y tarjeta.", score: 0.77, palabras: ["pago", "pagar", "yappy", "tarjeta", "efectivo", "transferencia"] },
  { titulo: "Apartados", texto: "Puedes apartar un mueble con un abono mínimo del 50 % de su valor. Tienes un mes para pagar el saldo completo.", score: 0.8, palabras: ["apartado", "apartar"] },
];

export const CATALOGO = [
  { codigo: "CAMA-Q-001", nombre: "Cama Queen Milán", precio: 499, mas_itbms: true, disponibilidad: "disponible", medidas: "160 x 200 cm", url: "/shop/cama-queen-milan", foto: "/web/image/product.template/1/image_1024" },
  { codigo: "SOFA-3P-002", nombre: "Sofá de 3 puestos Roma", precio: 799.5, mas_itbms: true, disponibilidad: "pocas", medidas: "210 x 90 cm", url: "/shop/sofa-roma", foto: "https://dcasapty.com/web/image/product.template/2/image_1024" },
  { codigo: "MESA-C-003", nombre: "Mesa de centro Nórdica", precio: 129, mas_itbms: true, disponibilidad: "agotado", medidas: "100 x 60 cm", url: "/shop/mesa-nordica", foto: "/web/image/product.template/3/image_1024" },
];

/** Odoo siempre manda `nota_para_el_bot` en /mensaje y /estado (`null` si no hay); `campana_correo` solo si el cliente llegó por un correo; `historial_previo` solo si su ficha tiene. */
export const ESTADO_INICIAL = {
  estado: "bot",
  bot_activo: true,
  pausada_hasta: null as string | number | null,
  dentro_de_horario: true,
  nota_para_el_bot: null as string | null,
  campana_correo: undefined as string | null | undefined,
  permiso_correo: undefined as string | null | undefined,
  /** El historial del sistema anterior de la ficha (2026-12-07): solo si la clienta tiene. */
  historial_previo: undefined as string | null | undefined,
};

type Manejador = (args: Record<string, unknown>, odoo: OdooFalso) => unknown;

const MANEJADORES: Record<string, Manejador> = {
  buscar_productos: (a) => {
    const q = String(a.consulta ?? "").toLowerCase();
    const productos = CATALOGO.filter((p) => !q || p.nombre.toLowerCase().includes(q) || p.codigo.toLowerCase().includes(q) || q.includes("cama") && p.nombre.includes("Cama"));
    return { productos: productos.map(({ foto, ...p }) => ({ ...p, foto })) };
  },
  ver_producto: (a) => {
    const p = CATALOGO.find((x) => x.codigo === String(a.codigo));
    if (!p) throw new Error("producto no encontrado");
    return { producto: { ...p, descripcion: "Estructura de madera maciza.", galeria: [p.foto] } };
  },
  listar_categorias: () => ({ categorias: ["Camas", "Sofás", "Comedores"] }),
  reglas_socios: () => ({
    texto: "Ganas 1 punto por cada dólar pagado. Compra mínima de $20. 100 puntos equivalen a $1. El canje mínimo es de 500 puntos.",
    puntos_por_dolar: 1,
    compra_minima_usd: 20,
    puntos_por_dolar_de_descuento: 100,
    canje_minimo_puntos: 500,
  }),
  horario_y_tienda: () => ({
    direccion: "Frente al Parque Libertadores, diagonal a la Discoteca Seven, La Chorrera, Panamá Oeste",
    horario: "8:00 a. m. a 5:00 p. m., todos los días",
    whatsapp: "+507 6026-1919",
  }),
  saldo_puntos: (a) => {
    if (a.pin !== "1234") throw new Error("PIN inválido");
    return { saldo_puntos: 1250 };
  },
  crear_oportunidad: () => ({ oportunidad_id: 301 }),
  anotar_conversacion: () => ({ ok: true }),
  buscar_conocimiento: (a) => {
    const q = String(a.consulta ?? "")
      .toLowerCase()
      .normalize("NFD")
      .replace(/[\u0300-\u036f]/g, "");
    const hallados = CONOCIMIENTO.filter((c) => c.palabras.some((p) => q.includes(p)));
    return { resultados: hallados.map(({ titulo, texto, score }) => ({ titulo, texto, score })) };
  },
  cotizar: (a, odoo) => {
    // Como Odoo (`_juan_cotizar`): apagada = un «no» con el motivo; si no, arma la cotización y devuelve el PDF firmado.
    if (!odoo.cotizacionAutomatica) return { creada: false, motivo: "apagada", mensaje: "Las cotizaciones las prepara una vendedora. Una vendedora se la prepara: llama a pasar_a_vendedora." };
    const lineas = (Array.isArray(a.lineas) ? a.lineas : []) as { codigo?: string; cantidad?: number }[];
    const armadas = lineas.map((l) => {
      const p = CATALOGO.find((x) => x.codigo.toLowerCase() === String(l.codigo ?? "").toLowerCase());
      if (!p) throw new RechazoDeOdoo(`No encuentro el código «${String(l.codigo)}» en el sistema de D'CASA: no lo cotices. Búscalo con buscar_productos y cotiza con el código que devuelva. Por esta búsqueda no le digas al cliente que no lo manejamos: si no das con lo que pide, dile que una vendedora se lo confirma.`);
      return { p, cantidad: l.cantidad ?? 1 };
    });
    const subtotal = Math.round(armadas.reduce((t, x) => t + x.p.precio * x.cantidad, 0) * 100) / 100;
    const itbms = Math.round(subtotal * 7) / 100;
    const total = Math.round((subtotal + itbms) * 100) / 100;
    const dinero = (n: number) => `$${n.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
    odoo.cotizacionesArmadas++;
    const numero = `S${String(7 + odoo.cotizacionesArmadas).padStart(5, "0")}`;
    return {
      creada: true,
      reutilizada: false,
      cotizacion: {
        numero,
        lineas: armadas.map((x) => ({ codigo: x.p.codigo, producto: x.p.nombre, cantidad: x.cantidad, precio_unitario_texto: `${dinero(x.p.precio)} + ITBMS`, subtotal_texto: dinero(x.p.precio * x.cantidad), disponibilidad: x.p.disponibilidad })),
        subtotal,
        subtotal_texto: dinero(subtotal),
        itbms,
        itbms_texto: dinero(itbms),
        total,
        total_texto: dinero(total),
        valida_hasta: null,
      },
      documento: { tipo: "documento", url: `https://dcasa.example/dcasa/adjunto/${40 + odoo.cotizacionesArmadas}/1790000000/${"a".repeat(64)}/Cotizacion-${numero}.pdf`, nombre: `Cotizacion-${numero}.pdf`, mime: "application/pdf" },
      nota: "Es una cotización: no es una venta ni reserva nada.",
    };
  },
  cotizar_envio: (a) => {
    const lugar = String(a.lugar ?? "").toLowerCase();
    if (a.lugar_id === 77 || lugar.includes("villa lucre")) return ENVIOS.villaLucre;
    if (a.lugar_id === 78 || lugar.includes("colon") || lugar.includes("colón")) return ENVIOS.colon;
    return { estado: "no_encontrado", parecidos: [], frase_para_el_cliente: "No encontré ese lugar. ¿Me dices un punto de referencia cercano?", instruccion: "Pide un punto de referencia." };
  },
  agregar_envio: (a, odoo) => {
    // Como Odoo (`_juan_agregar_envio`): suma el envío a la cotización de la conversación y vuelve a armar su PDF.
    if (!odoo.cotizacionesArmadas) return { sumado: false, motivo: "sin_cotizacion", instruccion: "No hay una cotización abierta en esta conversación." };
    const numero = `S${String(7 + odoo.cotizacionesArmadas).padStart(5, "0")}`;
    odoo.enviosSumados.push(a);
    return {
      sumado: true,
      cotizacion: { numero, total: 855.47, total_texto: "$855.47", envio: { lineas: [{ descripcion: "Envío a domicilio: Villa Lucre", monto_texto: "$15" }, { descripcion: "Promoción Envío Gratis Todo Noviembre: envío gratis", monto_texto: "−$15" }], total_envio_texto: "$0" } },
      frase_para_el_cliente: `Listo, te sumé el envío a la cotización ${numero}. ${ENVIOS.villaLucre.frase_para_el_cliente} El total de la cotización queda en $855.47.`,
      // Ya con la compra de la cotización: la promoción aplica (sin condición) y el total de la cotización queda respaldado.
      respaldo_envio: {
        lugares: [{ ...ENVIOS.villaLucre.respaldo_envio.lugares[0], condicional: false }],
        total: 855.47,
      },
      documento: { tipo: "documento", url: `https://dcasa.example/dcasa/adjunto/90/1790000000/${"b".repeat(64)}/Cotizacion-${numero}.pdf`, nombre: `Cotizacion-${numero}.pdf`, mime: "application/pdf" },
      instruccion: "Dile al cliente la frase tal cual y que el PDF va adjunto.",
    };
  },
  enlace_de_ubicacion: (_a, odoo) => ({
    enlace: ENLACE_DE_UBICACION,
    vence_en_horas: 24,
    frase_para_el_cliente: FRASE_DEL_ENLACE,
    instruccion: "Mándale el enlace con la frase.",
    ...(odoo.botonWhatsapp === undefined ? {} : { boton_whatsapp: odoo.botonWhatsapp }),
  }),
  guardar_indicaciones: (a, odoo) => {
    const t = String(a.texto ?? "").trim().slice(0, 200);
    odoo.indicaciones.push(t);
    return { guardado: true, indicaciones: t, instruccion: "Confírmale en una línea que ya quedó para el motorizado." };
  },
  registrar_pregunta_sin_respuesta: (a, odoo) => {
    odoo.preguntasSinRespuesta.push(a);
    return { ok: true, id: odoo.preguntasSinRespuesta.length };
  },
  pasar_a_vendedora: (_a, odoo) => {
    // Como Odoo: pausa al bot y devuelve el texto según el horario.
    odoo.estadoActual = { ...odoo.estadoActual, estado: "humano", bot_activo: false };
    // La forma REAL de Odoo (`_pasar_a_vendedora`): el texto viene en `texto_para_el_cliente`.
    return {
      texto_para_el_cliente: odoo.estadoActual.dentro_de_horario
        ? "Listo, ya avisé a una vendedora. Te escribe por aquí en unos minutos."
        : "Ya dejé tu solicitud. Una vendedora te escribe por aquí cuando abramos, a las 8:00 a. m.",
      dentro_de_horario: odoo.estadoActual.dentro_de_horario,
      urgente: false,
    };
  },
};

export class OdooFalso implements OdooApi {
  mensajes: CuerpoMensaje[] = [];
  llamadas: { nombre: string; args: Record<string, unknown>; conversacion_id: number | null; quiereComprar?: boolean }[] = [];
  hechos: CuerpoSeguimientoHecho[] = [];
  /** Las señales de «escribiendo» que el motor mandó a Odoo (true = empezó, false = terminó). */
  escribiendos: boolean[] = [];
  /** Las fotos de perfil que el motor le mandó a Odoo (o el error que debe lanzar). */
  fotosPerfil: { canal: string; id_externo: string; mime: string; base64: string }[] = [];
  falloFotoPerfil: Error | null = null;
  estadoActual = { ...ESTADO_INICIAL };
  pedidosDeEstado = 0;
  caido = false;
  conversacionId = 12;
  /** El interruptor de Ajustes de Juan: false = `cotizar` contesta que las cotizaciones las prepara una vendedora. */
  cotizacionAutomatica = true;
  cotizacionesArmadas = 0;
  /** Lo que `agregar_envio` sumó a una cotización. */
  enviosSumados: Record<string, unknown>[] = [];
  /** Lo que `enlace_de_ubicacion` devuelve en `boton_whatsapp` (undefined = no lo trae, como un Odoo de antes). */
  botonWhatsapp: unknown = undefined;
  /** Lo que `guardar_indicaciones` guardó en la ficha. */
  indicaciones: string[] = [];
  /** Lo que la dueña de Baby Caleb pone en Ajustes de Juan: el saludo y los prompts salen de aquí, nunca escritos a mano. */
  rawConfig: unknown = { nombre_publico: "el equipo de Baby Caleb" };
  defs: DefHerramienta[] = HERRAMIENTAS_DE_PRUEBA;
  manejadores: Record<string, Manejador> = { ...MANEJADORES };
  /** Cuántas veces se pidió config (para probar la caché). */
  pedidosDeConfig = 0;
  /** Lo que el bot dejó anotado como pregunta sin respuesta. */
  preguntasSinRespuesta: Record<string, unknown>[] = [];
  /** Cuánto tarda cada herramienta (ms reales), para probar que las de un mismo paso corren juntas. */
  retardoMs = 0;
  enCurso = 0;
  maxEnCurso = 0;

  private revisar() {
    if (this.caido) throw new OdooError("Odoo no contesta", 0, true);
  }

  /** Si no es null, `mensaje()` lanza esto (p. ej. un 4xx de Odoo) en lugar de guardar. */
  falloDeMensaje: Error | null = null;

  /** Lo que Odoo sabe de un mensaje citado (su historial); null = no lo tiene (o es un Odoo viejo, que no manda `cita`). */
  citaDe: ((idCanal: string) => { autor: string; texto: string } | null) | null = null;

  async mensaje(cuerpo: CuerpoMensaje): Promise<RespuestaMensaje> {
    this.revisar();
    if (this.falloDeMensaje) throw this.falloDeMensaje;
    if (!this.mensajes.some((m) => m.id_mensaje === cuerpo.id_mensaje)) {
      this.mensajes.push(cuerpo);
      this.orden.push(`mensaje:${cuerpo.autor}`);
    }
    const cita = cuerpo.cita && this.citaDe ? this.citaDe(cuerpo.cita.id_canal) : null;
    return { ok: true, conversacion_id: this.conversacionId, partner_id: 55, ...this.estadoActual, ...(cita ? { cita: { id_canal: cuerpo.cita!.id_canal, ...cita } } : {}) };
  }

  async estado(_canal: CanalId, _id: string): Promise<EstadoOdoo> {
    this.revisar();
    this.pedidosDeEstado++;
    return { ...this.estadoActual };
  }

  async config(): Promise<unknown> {
    this.revisar();
    this.pedidosDeConfig++;
    // Los borradores guionados de estas pruebas tutean (vienen de la plantilla de origen): el pase a usted va apagado salvo en la
    // prueba que lo enciende (`config: { trato_de_usted: true }`). En vivo va encendido de fábrica.
    return { trato_de_usted: false, ...(this.rawConfig as object) };
  }

  async herramientas(): Promise<DefHerramienta[]> {
    this.revisar();
    return this.defs;
  }

  async herramienta(nombre: string, args: Record<string, unknown>, conversacion_id: number | null, quiereComprar?: boolean): Promise<ResultadoHerramienta> {
    if (this.caido) return { ok: false, error: "Odoo no contesta", transitorio: true };
    this.llamadas.push({ nombre, args, conversacion_id, ...(quiereComprar ? { quiereComprar: true } : {}) });
    if (this.retardoMs > 0) {
      this.enCurso++;
      this.maxEnCurso = Math.max(this.maxEnCurso, this.enCurso);
      await new Promise((r) => setTimeout(r, this.retardoMs));
      this.enCurso--;
    }
    const f = this.manejadores[nombre];
    if (!f) return { ok: false, error: `herramienta desconocida: ${nombre}`, transitorio: false };
    try {
      return { ok: true, resultado: f(args, this) };
    } catch (e) {
      const rechazo = e instanceof RechazoDeOdoo ? e.message : undefined;
      return { ok: false, error: e instanceof Error ? e.message : String(e), transitorio: false, ...(rechazo ? { rechazo } : {}) };
    }
  }

  async seguimientoHecho(cuerpo: CuerpoSeguimientoHecho): Promise<void> {
    this.revisar();
    this.hechos.push(cuerpo);
  }

  async fotoPerfil(cuerpo: { canal: string; id_externo: string; mime: string; base64: string }): Promise<{ guardada: boolean }> {
    this.revisar();
    if (this.falloFotoPerfil) throw this.falloFotoPerfil;
    this.fotosPerfil.push(cuerpo);
    return { guardada: true };
  }

  async escribiendo(cuerpo: { activo: boolean }): Promise<void> {
    this.revisar();
    this.escribiendos.push(cuerpo.activo);
  }

  /** Los avisos de comentarios que el motor le mandó (`POST /comentario`), en orden; y si Odoo debe fallar. */
  comentarios: CuerpoComentario[] = [];
  falloDeComentario: Error | null = null;
  /** Lo que llegó a Odoo en orden (mensajes y comentarios), para comprobar que el aviso queda antes de la respuesta. */
  orden: string[] = [];

  async comentario(cuerpo: CuerpoComentario): Promise<RespuestaComentario> {
    this.revisar();
    if (this.falloDeComentario) throw this.falloDeComentario;
    this.comentarios.push(cuerpo);
    this.orden.push(`comentario:${cuerpo.privada}`);
    return { ok: true, conversacion_id: this.conversacionId };
  }

  /** Los puntos de entrega que el motor le mandó (`POST /ubicacion`), en orden; y lo que contesta (por defecto, guardado con su envío). */
  ubicaciones: CuerpoUbicacion[] = [];
  respuestaUbicacion: (c: CuerpoUbicacion) => ResultadoUbicacion = () => ({ ok: true, resultado: { guardada: true, zona: ZONA_POR_UBICACION, envio: ENVIO_POR_UBICACION } });

  async guardarUbicacion(cuerpo: CuerpoUbicacion): Promise<ResultadoUbicacion> {
    // Como el cliente de verdad: nunca lanza.
    if (this.caido) return { ok: false, error: "no se pudo hablar con Odoo", estado: 0 };
    this.ubicaciones.push(cuerpo);
    this.orden.push("ubicacion");
    return this.respuestaUbicacion(cuerpo);
  }

  /** Brian de la tienda: las herramientas que pidió (sin conversación). También quedan en `llamadas` con `conversacion_id: null`. */
  llamadasTienda: { nombre: string; args: Record<string, unknown> }[] = [];

  async herramientaTienda(nombre: string, args: Record<string, unknown>): Promise<ResultadoHerramienta> {
    if (!this.caido) this.llamadasTienda.push({ nombre, args });
    return this.herramienta(nombre, args, null);
  }

  /** Llamadas a una herramienta, para afirmar en las pruebas. */
  de(nombre: string) {
    return this.llamadas.filter((l) => l.nombre === nombre);
  }
}
