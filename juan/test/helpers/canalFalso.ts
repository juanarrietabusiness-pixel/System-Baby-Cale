// Un canal de mentira: guarda lo que el bot le manda al cliente.
import { EnvioDudosoError, EnvioParcialError, type AdaptadorCanal, type Capacidades, type CanalId, type ComentarioEntrante, type RespuestasAComentarios, type ResultadoEnvio, type ResultadoWebhook, type Saliente } from "../../src/canales/tipos";

export class CanalFalso implements AdaptadorCanal {
  canales: readonly CanalId[];
  ruta = "/webhooks/falso";
  salidas: Saliente[] = [];
  escribiendoVeces = 0;
  dejarDeEscribirVeces = 0;
  /** En qué orden pasó cada cosa en el canal: «escribiendo», «enviar», «foto», «dejar». */
  orden: string[] = [];
  /** Cuántos envíos fallan antes de funcionar. */
  fallar = 0;
  /**
   * Cuántos envíos terminan «sin saber si salió» (`EnvioDudosoError`, 3.4): el canal no contestó a tiempo. Con `dudosoSale`, el mensaje
   * sí le llegó al cliente (queda en `salidas`), como cuando el contenedor del puente se cae después de mandarlo.
   */
  dudoso = 0;
  dudosoSale = true;
  /**
   * El dudoso del puente QR cuando mandó y no pudo guardar sus llaves (2026-12-10): estas burbujas y archivos salieron SEGURO antes del
   * dudoso, y el error lo dice (`EnvioDudosoError.enviado`). El dudoso mismo llega al cliente si `dudosoSale`.
   */
  dudosoTrasEnviar: { burbujas: number; medios?: number } | null = null;
  /** Cada intento de envío tal como lo pidió el motor (también los que fallaron): para ver el `idEnvio` de cada uno. */
  intentos: Saliente[] = [];
  /** Lo que dice el error de un envío que falla (para probar que /salud no repite direcciones ni claves). */
  motivoDeFallo = "el canal falló";
  cap: Capacidades = { imagenes: true, documentos: true, ventana24h: false, maxTexto: 3500 };
  idsDevueltos = true;
  /** El próximo envío se corta a la mitad: salen solo estas burbujas y archivos y luego falla, como un canal que se cae a media respuesta. */
  cortarEn: { burbujas: number; medios?: number } | null = null;
  /** Mientras exista, el envío espera a que se resuelva (para probar dos envíos a la vez). */
  puerta: Promise<void> | null = null;
  /** Cuántas veces el motor pidió la foto de perfil, y qué contesta el canal (lanza si es un Error, `null` = sin foto). */
  fotosPedidas = 0;
  foto: { bytes: Uint8Array; mime: string } | Error | null = null;
  /** Cuántas veces el motor pidió el nombre, y qué contesta el canal (lanza si es un Error, `null` = no se pudo). */
  nombresPedidos = 0;
  nombre: string | Error | null = null;
  private n = 0;
  /** Las respuestas a comentarios que salieron (privadas y públicas), y lo que contesta Meta si falla (un Error) o la publicación. */
  privadas: { comentario: ComentarioEntrante; texto: string }[] = [];
  publicas: { comentario: ComentarioEntrante; texto: string }[] = [];
  falloPrivada: Error | null = null;
  falloPublica: Error | null = null;
  /** Mientras exista, la respuesta privada espera a que se resuelva (para simular que el objeto se cae a mitad del envío). */
  puertaPrivada: Promise<void> | null = null;
  /** A quién dice Meta que le llegó la privada (por defecto, a quien comentó). */
  destinatarioPrivada: string | null = null;
  publicacion: { texto?: string; enlace?: string } | null = { texto: "Sofá Roma de 3 puestos, tela gris. Pregunta por el tuyo.", enlace: "https://www.instagram.com/p/C0d1g0/" };
  publicacionesLeidas = 0;
  /** Los botones «Enviar ubicación» que salieron (su texto), y si el canal los rechaza (como Meta con un error: el resto sí sale). */
  botonesDeUbicacion: string[] = [];
  rechazarBotonDeUbicacion = false;

  readonly comentarios: RespuestasAComentarios = {
    privada: async (_canal, comentario, texto) => {
      if (this.puertaPrivada) await this.puertaPrivada;
      if (this.falloPrivada) throw this.falloPrivada;
      this.privadas.push({ comentario, texto });
      return { id: `priv${++this.n}`, destinatario: this.destinatarioPrivada ?? undefined };
    },
    publica: async (_canal, comentario, texto) => {
      if (this.falloPublica) throw this.falloPublica;
      this.publicas.push({ comentario, texto });
      return { id: `pub${++this.n}` };
    },
    publicacion: async () => {
      this.publicacionesLeidas++;
      return this.publicacion;
    },
  };

  constructor(canal: CanalId = "whatsapp_qr") {
    this.canales = [canal];
  }

  capacidades(): Capacidades {
    return this.cap;
  }
  faltantes(): string[] {
    return [];
  }
  configurado(): boolean {
    return true;
  }
  async recibir(): Promise<ResultadoWebhook> {
    throw new Error("no se usa en las pruebas del motor");
  }
  async enviar(_canal: CanalId, salida: Saliente): Promise<ResultadoEnvio> {
    this.orden.push("enviar");
    this.intentos.push(salida);
    if (this.puerta) await this.puerta;
    if (this.cortarEn) {
      const corte = this.cortarEn;
      this.cortarEn = null;
      const parte: Saliente = { ...salida, burbujas: salida.burbujas.slice(0, corte.burbujas), medios: salida.medios.slice(0, corte.medios ?? 0) };
      this.salidas.push(parte);
      throw new EnvioParcialError("el canal se cortó a la mitad", { burbujas: parte.burbujas.length, medios: parte.medios.length, ids: parte.burbujas.map(() => `m${++this.n}`) });
    }
    if (this.dudoso > 0) {
      this.dudoso--;
      const antes = this.dudosoTrasEnviar;
      if (antes) {
        // Salen seguro las primeras; la siguiente sale «dudosa» (llega, pero el canal no lo sabe); lo demás no sale.
        const seguro = { burbujas: salida.burbujas.slice(0, antes.burbujas), medios: salida.medios.slice(0, antes.medios ?? 0) };
        const dudosa = salida.burbujas.slice(antes.burbujas, antes.burbujas + 1);
        this.salidas.push({ ...salida, burbujas: [...seguro.burbujas, ...(this.dudosoSale ? dudosa : [])], medios: seguro.medios });
        throw new EnvioDudosoError("el puente mandó y no pudo guardar sus llaves", { burbujas: seguro.burbujas.length, medios: seguro.medios.length, ids: seguro.burbujas.map(() => `m${++this.n}`) });
      }
      if (this.dudosoSale) this.salidas.push(salida);
      throw new EnvioDudosoError("el canal no contestó a tiempo");
    }
    if (this.fallar > 0) {
      this.fallar--;
      throw new Error(this.motivoDeFallo);
    }
    this.salidas.push(salida);
    const ids = this.idsDevueltos ? salida.burbujas.map(() => `m${++this.n}`) : [];
    // Como WhatsApp Cloud: el botón va al final, solo si el canal lo tiene; si se rechaza, el resto ya salió y no es un error.
    if (salida.pedirUbicacion && this.cap.pedirUbicacion && !this.rechazarBotonDeUbicacion) {
      this.botonesDeUbicacion.push(salida.pedirUbicacion);
      if (this.idsDevueltos) ids.push(`m${++this.n}`);
      return { ids, ubicacionPedida: true };
    }
    return { ids };
  }
  async escribiendo(): Promise<void> {
    this.escribiendoVeces++;
    this.orden.push("escribiendo");
  }

  async dejarDeEscribir(): Promise<void> {
    this.dejarDeEscribirVeces++;
    this.orden.push("dejar");
  }

  async fotoDePerfil(): Promise<{ bytes: Uint8Array; mime: string } | null> {
    this.fotosPedidas++;
    this.orden.push("foto");
    if (this.foto instanceof Error) throw this.foto;
    return this.foto;
  }

  async nombreDePerfil(): Promise<string | null> {
    this.nombresPedidos++;
    if (this.nombre instanceof Error) throw this.nombre;
    return this.nombre;
  }

  /** Un canal sin foto de perfil (WhatsApp Cloud): se le quita el método. */
  sinFotoDePerfil(): this {
    (this as { fotoDePerfil?: unknown }).fotoDePerfil = undefined;
    return this;
  }

  /** Un canal sin «escribiendo…»: se le quitan los métodos. (WhatsApp por QR lo tiene desde el 2026-12-02.) */
  sinEscribiendo(): this {
    (this as { escribiendo?: unknown }).escribiendo = undefined;
    (this as { dejarDeEscribir?: unknown }).dejarDeEscribir = undefined;
    return this;
  }

  /** Todo el texto enviado, burbuja por burbuja. */
  get textos(): string[] {
    return this.salidas.flatMap((s) => s.burbujas);
  }
  get ultimaSalida(): Saliente | undefined {
    return this.salidas[this.salidas.length - 1];
  }
  get medios() {
    return this.salidas.flatMap((s) => s.medios);
  }
}
