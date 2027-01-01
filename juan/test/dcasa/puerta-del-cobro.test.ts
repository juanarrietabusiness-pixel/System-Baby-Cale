// La puerta del cobro con las frases de la revision final (2026-12-31): escritas por quien no habia visto las reglas, como escribe la gente.
// Un elemento con varias frases son varias burbujas seguidas.
import { describe, expect, it } from "vitest";
import { conElTotalDelResumen, confirmaElResumen, permisoDeCobro, totalesDichos, yaDijoQueSi } from "../../src/dcasa/enlaces";

const RESUMEN =
  "Su pedido S00209:\n• 1 × Cama Queen: $40.00\n• Envío a domicilio: Ancón: $4.00\n\n*Total: $44.00*\n\n¿Me confirma que todo está correcto (producto, envío y total)?";
type Frase = string | string[];
const abre = (f: Frase, bot = RESUMEN, antes = false) => confirmaElResumen([f].flat(), bot) || permisoDeCobro([f].flat(), bot, antes).ok;

const NO_ES_UN_SI: Frase[] = [
  "dejame ver y te aviso", "deja q lo hable con mi esposo", "le escribo mas tardecita", "ahorita no tengo plata", "todavia no me pagan", "pago el viernes q es quincena",
  "cuanto demora en llegar?", "y el envio esta incluido?", "eso es por paca o por caja?", "ta caro", "uy muy caro el envio", "no era talla 4, era talla 5",
  "eran 2 cajas no una", "me equivoque de direccion", "la direccion no es esa", "es en arraijan no en ancon", "tienen de otra marca?",
  "y si compro dos me hacen descuento?", "si pero cuanto sale sin envio?", "ok y a que hora llegaria?", "ok deja preguntarle a mi mama", "si dejame revisar",
  "ok gracias luego le escribo", "ok lo voy a pensar", "gracias por la info", "muchas gracias por la información", "ah ok", "ya te hice el yappy", "ya le pague ayer",
  "acabo de yapearle", "ya te mande la captura", "listo ya transferi", "yo pago cuando me llegue", "solo pago contra entrega", "prefiero efectivo",
  "se puede pagar en efectivo al motorizado?", "me pueden dar numero de cuenta para ach?", "quien habla?", "esto es una estafa?", "son de confianza?",
  "donde estan ubicados?", "tienen local para ir a ver?", "ya no los quiero", "mejor cancelalo", "cancela eso porfa", "no gracias ya consegui", "ya compre en otro lado",
  "no me escriban mas", "numero equivocado", "yo no pedi eso", "jajaja", "??", "a", "hola", "buenas tardes tienen wipes?", "cuantos trae la caja?",
  "mi bebe pesa 22 libras cual talla es", "no se si le quede esa talla", "creo q esa le queda pequeña", "quiero agregar unas toallitas", "agregame un paquete de wipes",
  "cambiame la talla a la XL", "y para san miguelito cuanto es el envio?", "puede ser para el lunes?", "la quincena me los llevo", "para el 15 si dios quiere",
  "despues le confirmo", "le confirmo en la noche", "te confirmo mañana temprano", "no puedo confirmar ahora estoy trabajando", "estoy en el trabajo ahora",
  "no he podido ver el mensaje", "si me interesa pero ahorita no puedo", "si pero quite el envio que yo paso", "ok pero yo queria la de 40 unidades",
  "dale pero cambiame la direccion", "si, pero esa no es la direccion", "si pero me falta una caja", "ok pero esta mal el total", "👎", "🤔", "😂😂", "❤️",
  ["hola", "disculpe", "cuanto es q sale la caja?"], ["ok", "pero espere", "tengo q preguntarle a mi marido"], ["si", "ah no espera", "era talla 6"],
  ["ok", "cuanto trae cada caja"], ["si", "a que hora llega?"], "(nota de voz) hola mi amor mira yo quería saber si eso me lo pueden traer hoy mismo o cómo es",
  "(nota de voz) ay no mira eso me sale muy caro déjame y yo veo si consigo por acá",
  "(nota de voz) buenas sí mira este es que todavía no me han pagado apenas me paguen yo le escribo", "mi esposo es el que paga, el le escribe", "no tengo yappy",
  "no me llego la foto", "q tal es la calidad?", "los sampers son buenos?", "manda foto de la caja", "tienes promo?", "lo dejamos pa enero", "no me alcanza",
  "solo tengo 30", "solo tengo 20 dolares ahorita", "me lo guardas hasta el sabado?", "apartamelo porfa", "cual es el total de dos cajas?",
  "si claro, pero primero dígame cuando llega", "ok, y si no le queda me lo cambian?", "mandamelo por correo la cotizacion", "una pregunta", "sí, tengo una duda",
  "si tengo una pregunta", "ok una pregunta", "si todavia estoy decidiendo", "sigo viendo opciones", "no esta correcto", "incorrecto", "no, el nombre está mal",
  "nada olvidalo", "olvídelo",
];
const EMPIEZA_COMO_UN_SI: Frase[] = [
  "no esta correcto", "no esta bien", "no esta correcta la direccion", "no es correcto", "no, no esta bien", "no esta bien el total", "no esta todo", "no confirmo",
  "no confirmo todavia", "no estoy de acuerdo", "no me parece", "si pero no es esa talla", "ok pero no es en ancon", "si pero la direccion es otra",
  "ok pero son dos cajas", "si pero son 2", "ok pero quiero la XL", "si espera", "ok espera", "si un momento", "ok dame un momento", "si dejame ver",
  "ok dejame consultarlo", "si luego", "ok luego", "ok gracias luego te escribo", "ok despues", "ok mas tarde", "si mas tarde", "ok yo le escribo",
  "ok yo te escribo cuando tenga la plata", "ok le aviso", "ok deja reviso mis cuentas", "ok deja que cobre", "ok esta caro", "si esta caro", "ok muy caro",
  "esta bien gracias, voy a ver en otro lado", "esta bien, lo pienso", "ok lo hablo con mi esposo", "si mi esposo decide", "ok entonces no", "ok ya no",
];
const ACEPTA_O_PIDE_PAGAR: Frase[] = [
  "si", "sii", "siii todo bien", "sip", "sí señora", "si señor", "si todo correcto", "si esta bien", "sí, está perfecto", "todo bien", "todo ok", "todo correcto",
  "correcto", "asi es", "así mismo es", "ok", "okey", "okok", "oki", "ok perfecto", "dale", "dale pues", "dale va", "dele", "dele nomas", "claro", "claro que si",
  "claro q si", "perfecto", "perfecto gracias", "listo", "listo mi amor", "confirmo", "confirmado", "si confirmo", "le confirmo q todo esta bien", "esta bien",
  "ta bien", "ta bien", "tabien", "de acuerdo", "va", "vale", "exacto", "eso es", "eso mismo", "aja", "ajá si", "simon", "seep", "si porfa", "si por favor",
  "si x favor", "si mamita", "sí mi reina", "si dios mediante", "si gracias", "👍", "👍🏼", "👌", "✅", "🙏", "si 👍", "ok 👍🏻", "como pago", "como le pago", "como se paga?",
  "como hago para pagar", "cómo cancelo?", "x donde pago", "donde pago", "a q numero hago el yappy", "a que numero yapeo", "numero de yappy", "me das el yappy",
  "pasame el yappy", "cual es el yappy de ustedes", "me manda el link", "mandame el link", "manda link", "link", "pasa el enlace porfa", "el enlace?", "quiero pagar",
  "quiero pagar ya", "ya voy a pagar", "listo para pagar", "voy a pagar ahora mismo", "te pago ahora", "le pago de una vez", "se puede pagar con yappy?",
  "puedo pagar con tarjeta?", "aceptan yappy?", "tarjeta", "yappy", "con yappy", "por yappy", "x yappy", "con tarjeta porfa", "visa", "si y como pago?",
  "ok y como hago el pago?", "si, me manda el enlace", "si mandemelo", "mandelo", "envielo", "si envielo", "sí mándame", "si mandame", "hagale", "hágale pues",
  "proceda", "adelante", "si adelante", "me lo llevo", "los quiero", "si los quiero", "lo quiero", "si lo compro", ["si", "todo bien"], ["ok", "como pago?"],
  ["buenas", "si esta correcto"], ["si", "gracias"], ["Hola", "si", "mandeme el link"], "(nota de voz) sí mi amor todo está bien mándeme para pagarle",
  "(nota de voz) sí sí está todo correcto dígame cómo le hago el pago", "(nota de voz) ok perfecto entonces me manda el enlace y yo le pago ahora", "si es correcto",
  "si es correcta la direccion", "si, talla 4 y la direccion es esa", "si esa es la direccion", "si todo eso", "sí, es para ancon", "si, todo bien, cuando me llega?",
  "si, cuando llega?", "ok me avisa cuando salga", "si esta bien, a que hora llega mas o menos?", "si no hay problema", "no hay problema", "no todo bien",
  "no, todo está correcto", "no tengo dudas, todo bien", "si no le cambie nada", "si pa hoy porfa", "si para mañana porfa", "si mañana me lo trae?",
  "si, lo necesito para mañana", "si hoy mismo pago", "ok ya le pago", "ya le pago", "ya mismo pago", "ahora te hago el yappy", "ahorita le pago",
  "deme un minuto y pago", "no me abre el link", "no me llego el enlace", "se vencio el enlace", "me puede repetir el link", "no puedo pagar me sale error",
  "esta bien asi", "asi esta bien", "Sí, confirmo producto envío y total", "SI TODO CORRECTO", "Si.", "S", "yes", "ok si", "bueno", "bueno dale", "ta bueno", "pues si",
  "si pues", "obvio", "cobreme", "cobrame de una vez", "me puedes cobrar", "si amiga todo bien", "si bella", "muy bien", "excelente", "súper", "de una", "facturame",
  "si 😊", "❤️ si", "si, y la factura a nombre de Maria Perez porfa", "mi direccion es casa 24 calle 3", "si, casa 24 calle 3 ancon",
];
const EL_ENLACE_NO_LE_SIRVE: Frase[] = [
  "ese link ya no sirve", "ya no me abre el link", "el link ya no funciona", "ya no abre", "el enlace ya no sirve", "no me abre", "no me sirve el link",
  "no abre la pagina", "el link esta malo", "sale error", "me da error", "no funciona", "ya vencio", "se me vencio el link", "mandame otro link", "me pasa otro enlace",
  "no puedo pagar", "no puedo pagar me sale error", "no me deja pagar", "no me carga", "no me deja poner la tarjeta", "la tarjeta no pasa", "no me llego",
  "perdi el link", "no lo encuentro", "dice que el enlace no es valido", "no se como pagar", "no se pagar por ahi", "no se como hacerlo", "no entiendo como se paga",
];

describe("la puerta del cobro con frases de verdad", () => {
  it("no se le cobra a quien no dijo que si", () => {
    for (const f of [...NO_ES_UN_SI, ...EMPIEZA_COMO_UN_SI]) expect(abre(f), String(f)).toBe(false);
  });

  it("a quien acepta o pide pagar se le da el enlace o, como mucho, se le pregunta: nunca se le trata como un no", () => {
    const preguntan = ACEPTA_O_PIDE_PAGAR.filter((f) => !abre(f));
    for (const f of preguntan) expect(permisoDeCobro([f].flat(), RESUMEN, false), String(f)).toEqual({ ok: false, por: "falta" });
    expect(preguntan.length).toBeLessThan(ACEPTA_O_PIDE_PAGAR.length * 0.2);
  });

  it("ya tenia su enlace y no le sirve, no le llego o no sabe usarlo: se le da otra vez", () => {
    for (const f of EL_ENLACE_NO_LE_SIRVE) expect(abre(f, "Aquí paga su pedido.", true), String(f)).toBe(true);
  });

  it("«ya cobré, mándame el link» quiere pagar (en quincena se leía como «paga después»)", () => {
    for (const f of [
      "hola ya cobre, mandame el link", "ya cobre pasame el link", "ya cobré, quiero pagar", "ya me cayo la quincena, mandame el link", "hoy cobre, mandame el enlace",
      "sí buenas mira ya me pagaron la quincena entonces mándame el enlace para pagarte de una vez", "ya cobre la quincena, mandame el link", "ya me pagaron la quincena, quiero pagar",
      "ya me depositaron la quincena mandame el enlace", "ya salio la quincena mandame el link", "cobre ayer, mandame el link",
      "no lo encuentro, me lo reenvias", "no lo veo, mandamelo otra vez", "no me aparece el link", "me equivoque de tarjeta, mandame el link otra vez", "Cambie de celular, me mandas el link",
    ])
      for (const antes of [false, true]) expect(abre(f, RESUMEN, antes), f).toBe(true);
    for (const f of [
      "cuando cobre le escribo", "espero la quincena", "cobro el viernes", "ya cobré pero le pago mañana", "ya cobré pero la talla está mal", "me equivoqué de talla, mándame el link", "ya me llegó", "ya cobré",
      "no mandes el link todavia", "no me mandes link", "no me envies el enlace aun que no tengo saldo", "no me lo mandes", "ya me lo mandaste no me lo reenvies", "ya cobre pero no me alcanza", "todavia no me pagan la quincena", "no me pases el link todavia",
    ])
      expect(abre(f), f).toBe(false);
  });

  it("si Caleb repite la pregunta sin el monto, su si cuenta: vale el total del ultimo resumen", () => {
    for (const q of [
      "Le llega en 24 a 48 horas. ¿Me confirma que todo está correcto (producto, envío y total)?",
      "El total ya incluye el envío. ¿Me confirma que todo está correcto?",
      "¿Me confirma que todo está correcto?",
    ]) {
      expect(totalesDichos(conElTotalDelResumen(q, 44)), q).toEqual([44]);
      expect(confirmaElResumen(["si"], conElTotalDelResumen(q, 44)), q).toBe(true);
    }
    // «¿Le parece bien?» a secas puede ser de otra cosa, y sin resumen no hay total que valga.
    expect(conElTotalDelResumen("¿Le parece bien?", 44)).toBe("¿Le parece bien?");
    expect(conElTotalDelResumen("¿Me confirma que todo está correcto?", undefined)).toBe("¿Me confirma que todo está correcto?");
    expect(abre("si", "Le armo el total de las dos camas. ¿Le parece bien?")).toBe(false);
  });
});

// Decisión del dueño (2027-01-01): si ya dijo que compra y el pedido está entero, el total y el enlace van juntos, sin otra confirmación.
describe("dice que quiere comprar: el total y el enlace van juntos", () => {
  const SIN_RESUMEN = "¿A qué barriada o sector se lo enviamos?";
  const permiso = (f: Frase, bot = SIN_RESUMEN) => permisoDeCobro([f].flat(), bot, false);

  it.each([
    "quiero la caja talla S, es para Chitré por Ferguson", "Hola, quiero la promo de toallitas de $40", "me la llevo", "la quiero", "envíemela a Arraiján",
    "quiero comprar dos cajas talla XL", "necesito una caja de RN para mañana", "voy a pedir el combo de pants", "quisiera hacer un pedido",
    "mándeme 2 cajas talla S a La Chorrera", "quiero dos", ["quiero el combo", "para Santiago por Ferguson"], "quiero la caja talla S para Chitré, ¿cuánto sería con el envío?",
  ])("«%s» dice que compra", (f) => {
    expect(permiso(f)).toEqual({ ok: true, por: "compra" });
  });

  it.each([
    "quiero saber el precio", "quiero más información", "quisiera ver qué tallas tienen", "mándeme información", "envíeme fotos por favor", "mándeme el precio de la caja",
    "quiero preguntar por los pañales", "¿cuánto cuesta la caja talla S con envío a Chitré?", "precio?", "me interesa", "necesito saber si tienen talla M",
    "quiero la caja pero pago el viernes", "ya no la quiero", "no quiero nada", "la quiero pero contra entrega", "quiero pensarlo", "quiero consultarlo con mi esposo",
    "apártemelo porfa", "quiero la lista de precios",
  ])("«%s» no abre el cobro", (f) => {
    expect(permiso(f).ok).toBe(false);
  });

  it("«¿cómo le pago?» sigue siendo pedir el pago, y un «quiero» de antes no cuenta como un sí a un resumen", () => {
    expect(permiso("Hola, quiero la promo de toallitas. Es para Santiago, por Ferguson. ¿Cómo le pago?")).toEqual({ ok: true, por: "pide" });
    for (const f of ["la quiero", "me la llevo", "sí, la quiero"]) expect(permisoDeCobro([f], RESUMEN, false)).toEqual({ ok: true, por: "si" });
    expect(permisoDeCobro(["quiero dos"], RESUMEN, false)).toEqual({ ok: true, por: "compra" });
    expect(yaDijoQueSi([{ rol: "cliente", texto: "quiero dos" }, { rol: "bot", texto: "Le sumo la otra y le paso el total." }])).toBe(false);
  });
});

