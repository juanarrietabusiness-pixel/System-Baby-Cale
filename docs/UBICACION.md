# Ubicación exacta de entrega (`dcasa_ubicacion`)

Pedido del dueño (2026-11-25): «el usuario debería poder poner su ubicación en tiempo real desde el chatbot, desde la
página web, o responderla en texto, pero en texto se presta a errores humanos […] cuando se emite el comprobante de
pago, hay un QR para los motorizados que les abre dos botones, uno de Waze y uno de Google Maps […] y tenemos que tener
algo que confirme que esa dirección está bien puesta y no se preste a confusiones». Mapa: **Google Maps** (decisión del
dueño, 2026-11-25). La idea viene de Nébula (`nebula-storefront` / `nebula-admin`); aquí se rehace sobre Odoo y se
corrigen sus fallas (ver «Qué mejora frente a Nébula»).

## En palabras sencillas

- **En la web**, al poner la dirección de entrega la clienta elige **«Marcar en el mapa»** (con «Usar mi ubicación» o
  moviendo el mapa debajo de un pin fijo, con un buscador de barriadas, PH y lugares conocidos) o **«Escribirla»**. Con el punto, la barriada, el
  corregimiento, el distrito y la provincia se llenan solos con la tabla de la calculadora de envíos y el **precio del
  envío sale solo**. Antes de seguir ve **«¿Es aquí?»** con el mapa de cerca.
- **En el chat**:
  - **WhatsApp y Telegram**: la clienta comparte su ubicación con el clip (📎 › Ubicación). Juan la guarda como su punto
    de entrega y le dice el precio del envío.
  - **Un enlace de Google Maps o de Waze** pegado en cualquier chat también sirve: Juan saca el punto del enlace.
  - **Instagram y Messenger** (no comparten ubicación): Juan manda un **enlace de un solo uso**
    (`https://babycaleb.com/u/…`) amarrado a esa conversación. La clienta marca su punto en el mapa y Juan le escribe
    solo con el precio: **no copia ni pega nada**.
- **El comprobante** lleva un **QR para el motorizado**: abre una página con **«Abrir en Waze»**, **«Abrir en Google
  Maps»**, la dirección, la referencia, quién recibe, la foto de la casa, «Llamar» y «💬 Avisar que llegué». Sirve
  mientras el pedido no se entregue, se cierra 3 días después de entregado (o al cancelar) y no deja cambiar nada.
- **El panel y Brian (MCP)**: la venta muestra el punto con sus dos botones; Brian da la ubicación de una venta, crea
  el enlace para mandarlo a mano y guarda un enlace de Google Maps que la clienta mandó por otro lado.

## La casa en el mapa antes de pagar (2026-12-30)

> Con «Un solo enlace para completar los datos y pagar» encendido (de fábrica), la casa se marca **dentro** del enlace de pago y
> el asistente ya no manda antes el del mapa ([ENLACE_DE_COMPRA.md](ENLACE_DE_COMPRA.md)). Lo de abajo vale para los datos para
> transferencia y con ese interruptor apagado.

Pedido del dueño: «prefiero que el bot le mande el link de dirección al cliente antes de que se cierre una venta». Antes salía
primero el enlace de pago y la ubicación se pedía después: de las 10 últimas ventas del asistente, 5 quedaron sin punto.

- Confirmado el resumen, `enlace_de_pago` (y `datos_de_transferencia` y `pagar_con_tarjeta`) devuelve `falta_ubicacion` con el
  enlace del mapa y nada con qué pagar. Lo exige Odoo (`models/antes_de_pagar.py`), no la memoria del modelo.
- Al marcarla en la página, el mensaje de la tienda ya trae el total y el enlace de pago. Si la comparte con el clip, Caleb se lo
  da en ese mismo turno. Solo se confirma otra vez si cambió el total.
- **Sin su casa no hay con qué pagar** (el dueño, 2026-12-30: «sin eso no puede enviar link de pago»): ni enlace, ni tarjeta, ni la
  cuenta para transferir, ni el enlace en el último aviso de una cotización por vencer. Si dice que no puede (`sin_ubicacion=true`)
  o se le pidió tres veces, la ayuda una persona; con el punto puesto, Caleb cobra. El equipo sí puede cobrar a mano.
- Si ya la dio en este chat, no se pide; si es de otra compra, se le pregunta si es ahí. Por la agencia o a retiro, no se pide.
- Se apaga en *Ajustes de Juan › Pedir la ubicación antes de cobrar* (encendida de fábrica).

## El mapa a pantalla completa (opción B, 2026-12-27)

Pedido del dueño: el botón de confirmar quedaba debajo del mapa y no se veía. Se trajo la «opción B» de D'CASA, con la
marca de Baby Caleb y los textos de usted. **Donde las secciones de abajo hablen del mapa dentro del formulario, manda
esta.**

- **En el formulario** queda un resumen: «Paso 1 de 2», el botón **«Marcar en el mapa»** y, con el punto aceptado, la
  zona, el precio del envío y «Cambiar punto». «Paso 2 de 2» es el número de casa.
- **La capa** es un `<dialog>` a pantalla completa (en la computadora, centrado y en dos columnas): buscador arriba, el
  mapa con el pin fijo y «Mi ubicación» redondo, y abajo una hoja que dice siempre qué falta y, con la zona, muestra la
  zona, el precio y **«Sí, aceptar»**, apagado mientras no haya zona. Ahí viven el aviso de otro distrito y «Sin señal».
- **Lo que se mueve en la capa es un borrador:** el punto entra al formulario solo con «Sí, aceptar» o «📍 Es aquí».
  «Volver» y Escape no aceptan nada. «Confirmar» ya no da por bueno un punto movido a mano: dice «Falta su punto».
- **El gesto de «atrás» del teléfono** cierra la capa igual que «Volver»: abrirla agrega un paso al historial y cerrarla lo
  gasta. Así no se sale del checkout ni se pierde lo escrito (Safari, Instagram y Facebook no avisan con Escape).
- En la capa el mapa se mueve con un dedo; y desde el 2026-12-30 también en la página del enlace del chat (`/u`).
- No cambiaron las zonas, los precios ni lo que se guarda (`controllers/checkout.py`).
- **Sin comprobar en un aparato de verdad:** el mapa real de Google con la capa y el teclado del teléfono sobre el
  buscador. Las pruebas (`tests/test_capa_mapa.py`) usan un mapa de mentira.

## Cerrar la brecha del envío (2026-11-25, segunda vuelta)

El dueño: «el dolor número uno son los pedidos devueltos». Lo que se agregó:

- **El número de casa y las indicaciones van siempre**, como en PedidosYa: en el checkout (con el mapa o escrita), en la
  página del enlace y en el chat (Juan las pregunta y las guarda con `guardar_indicaciones`; Andrés muestra un campo
  «🏠 Número de casa e indicaciones»).
- **Andrés (chat de la web)**: «Usar mi ubicación actual» ahora es precisa (antes, a propósito, unos 100 m: solo para el
  precio). Si la clienta escribe el número de casa, el punto y las indicaciones se guardan en SU carrito
  (`POST /dcasa/brian/v1/carrito/ubicacion`) y el checkout los trae: solo toca «Sí, aquí es».
- **El link de pago** (la página del pedido) y **«¡Gracias por su compra!»**: si va a domicilio y falta la casa (sin
  punto confiable o sin número de casa), una tarjeta «📍 Marcar mi casa en el mapa» (`/u/pedido/<id>?access_token=…`,
  con el permiso del pedido). Al confirmar, el envío del pedido se recalcula **solo si es un carrito o una cotización
  sin pago en curso (también uno recién abierto que la pasarela tiene en borrador, como Tilopay) y sin un envío que
  puso una persona**; si no, el equipo recibe una nota con el precio de la tabla.
  «Volver a mi pedido» solo sale si llegó desde la página del pedido.
- **El enlace del chat**: el mensaje trae tres pasos (1️⃣ abra, 2️⃣ «Mi ubicación» y permita, 3️⃣ casa y «Sí, aquí es»),
  la vista previa muestra un pin en un mapa y, en WhatsApp de la API oficial, además sale el **botón nativo «Enviar
  ubicación»** (`location_request_message`). Si algo falla, la página ofrece **«Copiar mi ubicación»** y **«Mandarla por
  WhatsApp»** (un enlace de Google Maps que Juan sabe leer).
- **El equipo lo ve en el chat de Odoo**: cuando llega la ubicación, un aviso interno con la zona, la calle, la casa, el
  envío y de dónde salió el punto (sin coordenadas: la ruta está en la ficha y en la venta).
- **Sin mapa no se acepta un GPS impreciso** (más de 100 m: en una computadora el «GPS» sale de la conexión a internet y
  puede errar por kilómetros): «📍 Su teléfono no da la ubicación exacta. Active la ubicación precisa y toque «Mi
  ubicación» en su puerta, o busque su barriada 👇», y no se muestra el precio. Andrés tampoco guarda un GPS impreciso.
- **En el checkout, «Confirmar» cuenta como el «Sí, aquí es»** si el punto es bueno; si falta algo, la página baja al
  bloque, dice qué falta y lleva el foco. El bloque solo sale (y solo se exige) en la dirección de entrega, no en la de
  facturación. «Escribir» no borra un punto confiable guardado, salvo que lo escrito nombre otro distrito o sea otra
  calle (se mudó: el punto viejo ya no es su casa).

| Canal | Ubicación fija | En tiempo real | Botón «Enviar ubicación» | Enlace de Maps o Waze | Enlace de un solo uso |
|---|---|---|---|---|---|
| WhatsApp (API oficial) | Sí | No (Meta no la entrega) | Sí (nativo) | Sí | Sí |
| WhatsApp (QR) | Sí | Sí (el primer punto) | No (sin botones) | Sí | Sí |
| Telegram | Sí | Sí | No | Sí | Sí |
| Instagram / Messenger | No | No | No | Sí | Sí |
| Chat de la web (Andrés) | — | — | «Usar mi ubicación actual» | — | — |

## Lo que vive la clienta en el navegador (2026-11-25, auditoría 2)

- **El aviso de cruce ya no se salta**: si escribió otro distrito (el regalo para la mamá en San Miguelito) y el punto
  cae en otro (tocó «Mi ubicación» en La Chorrera), «Confirmar» baja a la tarjeta con **«📍 Es aquí» / «🏠 Es otra
  casa»** en lugar de «Sí, aquí es». El servidor también lo exige (`dcasa_ubic_cruce_ok`). Bajo «Mi ubicación», «¿Es
  para otra casa? Búsquela 👇». Sin mapa, el aviso dice «busque la barriada», no «mueva el mapa».
- **Un arrastre sin querer no cambia la casa**: en el teléfono el mapa se mueve con dos dedos (`cooperative`; con uno
  baja la página), es más bajo (300 px como mucho) y tras el GPS o una búsqueda la página deja el pin y la tarjeta
  encima de la barra fija de «Confirmar». Si el pin se movió más de 30 m después de un «Sí» o de un GPS bueno,
  «Confirmar» pregunta «👆 Movió el pin. ¿Es aquí?». Cambiar a Satélite no quita el «sí».
- **Sin señal no se traba**: «📶 Sin señal. Toque para reintentar»; «Confirmar» y volver la conexión piden la zona otra
  vez. En `/u`, «Ese punto no sirve» solo cuando de verdad no sirve. Pasado el tope de visitas, las páginas salen con
  su plantilla, «Reintentar» y WhatsApp.
- **Con cuenta, el punto del chat de la tienda llega**: Odoo no pasa por el formulario si ya tiene dirección, así que
  `/shop/checkout` pregunta arriba «¿Le entregamos ahí?» («Sí» abre su dirección con ese punto; «No» lo olvida).
  «Agregar dirección» no lo trae. Andrés ya no promete «al pagar ya estará marcada», y con un GPS impreciso guarda al
  menos la casa que escribió.
- **WhatsApp sin «�»**: todos los enlaces del sistema son `api.whatsapp.com/send` (`dcasa_base/whatsapp.py`: también
  los de abonos, «Enviar por WhatsApp» de la cotización, Mi cuenta y Socios); `wa.me` cambiaba los
  emojis en WhatsApp Web y en Instagram.
- **Sin callejones**: sin permiso de ubicación, lo que falta es buscar la barriada (y una línea de cómo permitirla); si
  la barriada no está en la tabla, «💬 Mándenos su dirección por WhatsApp» con lo que buscó y su casa.
- **La invitada que vuelve atrás** desde «Método de entrega» vuelve a SU dirección (con el punto, la casa y quién
  recibe), no a una vacía.
- **El link de pago**: «Marcar mi casa» va antes de «Aceptar y firmar» / «Pagar»; «Cambiar» es un botón de 48 px.
- **«Escribir»**: la calle se llama «Barriada o calle» (el número va aparte), el número de casa se pide después de la
  ciudad y «Departamento, suite» vacío no sale.
- **El motorizado**: con un punto aproximado, «Llamar» arriba como sin punto; de usted y sin «tienda».
- **Lo que encontró la compra en staging (2026-11-26)**: (1) con un punto «Fuera de nuestra lista» (lejos de todos
  los lugares, o sin tabla de lugares) el mapa no llena «Barriada o calle» ni «Ciudad»; «Confirmar» no avanzaba y el
  aviso del navegador quedaba detrás de la barra fija. Ahora la página trae ese campo al centro con el foco. (2) Si
  escribía la calle justo antes de «Confirmar», la página volvía a mirar la zona («⏳ Un momento») y había que tocar
  «Confirmar» otra vez; ahora sigue sola cuando llega la zona. **Sin la tabla de lugares cargada, todo punto sale
  «Fuera de nuestra lista» y el envío «se lo confirmamos»**: se carga en Envíos › Tarifa › «Cargar lugares y tarifa
  desde el archivo» (`docs/ENVIOS.md`).

## Claridad del formulario de dirección (traída de D'CASA, 2026-11-30)

D'CASA, al llevarse este módulo, recorrió el formulario a 390 px como alguien que nunca compró en línea (auditoría de
claridad, 2026-11-28, su `docs/UBICACION.md`) y lo mejoró. El dueño pidió traerlo («ellos mejoraron la intuitividad»).
Se trajo con el trato de usted de Baby Caleb y sus colores:

| Qué confundía | Qué se hizo |
|---|---|
| Dos pestañas («Mapa» y «Escribir») sin decir cuál usar, y la calle y la ciudad más abajo parecían pendientes | Una instrucción de una línea arriba: «Toque «Mi ubicación» y listo: su calle y su ciudad se llenan solas. Solo falta su número de casa.» (se esconde con el «Listo») |
| Después del «Listo» seguían a la vista «Barriada o calle», «Ciudad» y el código postal | Con el punto confirmado y la calle y la ciudad llenadas por el mapa, esas filas se esconden y un renglón dice «Su dirección: …, …. Solo falta su número de casa.» con «Corregir». Nunca esconde un campo vacío ni lo que escribió la clienta, ni en «Escribir» |
| Un correo o celular repetido salía como un titular rojo enorme, sin salida | Un aviso legible (caja con borde rojo oscuro) y dos botones: «Entrar a mi cuenta» y «Escribirnos por WhatsApp». El texto del mensaje no cambia (no dice de quién es el dato) |
| Un punto a más de 25 km de cualquier lugar de la tabla decía «no está en Panamá» | «Ese punto queda lejos de donde entregamos (o está en el mar). Revise el mapa y marque el lugar de entrega; si es correcto, escríbanos por WhatsApp.» |

Lo fijan `test_auditoria_clienta.py` (el resumen, la calle escondida con el punto y a la vista sin él, la instrucción) y
`test_modelos.py` (el texto del punto lejano). Código: `checkout_ubicacion.js` (`resumirDireccion`, `vigilarErrores`),
`checkout_templates.xml` y `ubicacion.scss`.

## De dónde sale cada punto (y qué tan fiable es)

| Origen | Cómo se ve | Fiable |
|---|---|---|
| `gps` | «Ubicación del teléfono (±N m)» | Sí, si la precisión es de 100 m o menos |
| `pin` | «Marcada en el mapa» | Sí |
| `whatsapp` | «Compartida por WhatsApp» (o Telegram) | Sí |
| `enlace` | «De un enlace de Google Maps o Waze» | Sí |
| `busqueda` | «Buscada en el mapa» (una dirección de Google sin mover el pin) | Regular: se le pide confirmar |
| `escrita` | «Escrita a mano» | No: el motorizado llama antes |

## Cómo se confirma que está bien puesta

1. **«¿Es aquí?»**: el mapa a nivel de calle con el pin, la zona deducida y el precio. Hasta que la clienta toca «Sí,
   aquí es», el punto no cuenta como confirmado.
2. **Precisión del GPS**: si el teléfono da más de 100 m de error, se le pide mover el mapa hasta su puerta.
3. **Lo escrito contra el punto**: si escribió una barriada o un distrito y el pin cae en otro distrito, se le avisa
   («Su punto está en San Miguelito y escribió Arraiján: ¿cuál es?»).
4. **Dentro de Panamá y de la cobertura**: fuera de Panamá no se acepta; más lejos de lo que se envía («Cotizar aparte
   desde»), se acepta pero el envío se confirma por WhatsApp.
5. **La referencia** («casa verde de portón negro, frente al chino») es obligatoria con el mapa.

## Los avisos de la entrega (2026-11-25, tercera vuelta: `models/avisos.py`)

El dueño: «la gente no lee: íconos y pocas palabras»; «lo que priorizamos es lo más fácil para el cliente».

- **Al comprar, si su casa no está en el mapa** (escrita a mano, buscada sin mover el pin, GPS de más de 100 m o sin
  punto) y la venta va a domicilio, al confirmarla se le pide **una vez**: el asistente le escribe «🛍️ ¡Gracias por su
  compra! 📍 Para que el motorizado llegue directo a su casa, márquela aquí: …» con el enlace de un solo uso ligado a la
  venta. Si no puede escribirle, la vendedora (o el responsable por defecto de Ajustes de Juan) recibe el pendiente
  «📍 Pedirle la ubicación de entrega» y en la venta tiene **«📲 Pedir ubicación por WhatsApp»** (WhatsApp con el
  mismo texto). El pendiente se cierra solo cuando la clienta marca un punto confiable. Nunca hace fallar la venta ni el pago.
  **Se apaga en *Ajustes de Juan › Pedir la ubicación sola al confirmar*** (encendida de fábrica; el dueño, 2026-12-11 y
  2026-12-14, `docs/PLAN_INTERRUPTORES.md`): apagada, el asistente no le escribe y siempre queda el pendiente. El botón,
  «Sale hoy» y Brian siguen igual. Por Brian/MCP: `ver_mensajes_automaticos` y `cambiar_mensajes_automaticos(mensaje="mapa")`.
- **Con la venta ya confirmada**, el «listo» no habla de precio: «✅ ¡Listo! Ya tenemos su casa: Villa Lucre, San
  Miguelito. 🏠 Casa 24. 🛵 Su pedido S00042 irá a esa dirección.» Lo cobrado no se cambia: si la tabla da otro envío
  para esa zona, queda una nota en la venta para que el equipo decida.
- **Antes de comprar**, el «listo» del enlace dice el precio de la tabla solo si no hay promoción de envío para esa
  zona; si la promoción ya aplica (con la cotización abierta del chat), no dice cifra («🚚 Su envío tiene promoción:
  ¿le confirmo cuánto le queda?») y Juan la da con su frase; si depende de la compra, dice «(precio normal)» y que hay
  promoción.
- **El día de la entrega**, una persona toca **«🚚 Sale hoy: avisarle»** (en la venta, en la entrega, para varias desde
  Acciones de la lista, o Brian): «🚚 ¡Hoy le llega su pedido S00042 a Villa Lucre! ¿Habrá alguien en casa para
  recibirlo? ✅ Sí / 📍 Cambiar» (sin punto, con el enlace del mapa). Una vez por venta y por día. Juan entiende la
  respuesta: si dice que sí, agradece; si no habrá nadie o quiere otro día u hora, la pasa a una vendedora (la fecha la
  confirma siempre una vendedora); si quiere cambiar el lugar, le manda el enlace, que queda ligado a esa venta, y el
  equipo recibe un pendiente para que el motorizado abra otra vez la ruta. Si el mensaje no se pudo enviar (Worker
  caído), se puede volver a avisar ese mismo día.
- **¿Cuándo le escribe sola?** WhatsApp por QR y Telegram, siempre; WhatsApp de la API oficial, Instagram y Messenger,
  solo dentro de las 24 horas desde su último mensaje (fuera de eso Meta pide una plantilla aprobada, que no hay; se
  deja una hora de margen). Además: el canal y el asistente encendidos, el Worker configurado y la clienta sin «No
  contactar». Si no, la persona lo manda por WhatsApp. El mensaje va a nombre del asistente (`autor: "bot"`) y queda «por
  enviar»: sale con el cron que manda lo pendiente (que se adelanta), nunca dentro de la confirmación de la venta (ni
  dentro de la petición de la página del enlace: antes hacía COMMIT a mitad). Los avisos le escriben a quien compró,
  nunca a la persona que recibe un regalo. Cancelar la venta cierra el pendiente «📍 Pedirle la ubicación».
- **Brian / MCP**: `pedir_ubicacion_al_cliente` y `avisar_que_sale_hoy` (dicen qué pasó: por el chat o el enlace de
  WhatsApp para abrir), sin coordenadas.

## La casa: quién recibe, otro teléfono, la foto y «para otra casa» (2026-11-25)

- **Quién recibe y un teléfono de respaldo** (opcionales, chicos, debajo del número de casa) en el checkout y en
  `/u/`; Juan los guarda con `guardar_quien_recibe` solo si la clienta los dice (no los pregunta: más preguntas, más
  fricción); Brian con `poner_quien_recibe`. Los ve el motorizado (con «Llamar» y WhatsApp al respaldo), el
  comprobante, la venta y la ficha.
- **La foto de la fachada** (opcional, en `/u/`: cámara o galería). El servidor la abre con PIL, rechaza lo que pase de
  12,6 MP antes de decodificar (una «foto» de 190 KB podía ocupar cientos de MB), la endereza, la deja en 1280 px y
  guarda un JPEG nuevo **sin EXIF ni GPS**; dos a la vez por proceso y cinco por enlace. La ve el motorizado por
  `/entrega/<secreto>/fachada` (sin caché, `noindex`, CSP `sandbox`) y el equipo en la ficha («Quitar la foto»).
- **«💬 Avisar que llegué»** en la página del motorizado: WhatsApp a la clienta con «Hola Rosa, soy el motorizado de
  Baby Caleb 🛵. Ya llegué con su pedido S00042 📦». Sin punto, primero «Llamar» y «🔎 Buscar la dirección en Google
  Maps» con lo escrito.
- **«Para otra casa»** (un regalo, la abuela, el trabajo): `enlace_de_ubicacion(para_otra_casa=true)` crea una
  **dirección aparte** («Otra casa de Ana», hija de la clienta, **de tipo «otra»** y con `dcasa_otra_casa`) y el punto
  va ahí: su casa no se toca (antes la pisaba y el QR de su venta ya confirmada mandaba al motorizado a la casa de la
  mamá). No es de tipo «entrega» a propósito: Odoo la tomaría como la dirección por defecto de toda venta nueva de la
  clienta. Una por regalo pendiente; al marcarla se llama «Otra casa de Ana (Villa Lucre)». Sin botón nativo (mandaría
  la ubicación del teléfono). Durante 24 horas, lo que Juan cotiza sin lugar, el número de casa y quién recibe van a esa
  ficha (`dcasa.conversacion._dcasa_ubic_destino`); un punto nuevo del clip, solo mientras el enlace siga sin usar
  (después, la ubicación que comparte es la suya). El aviso al equipo dice que elijan esa dirección en la venta.

## Privacidad (cambia una regla de D'CASA)

D'CASA, a propósito, **nunca guardaba la dirección exacta** (issue #25: Juan solo pide el barrio). Ahora el punto de
entrega **sí se guarda**, porque sin él no hay QR para el motorizado. Reglas:

- Se guarda solo en la **dirección de entrega** de la clienta (`res.partner`) y en la entrega de esa venta
  (`dcasa.ubicacion.entrega`). Nunca en el texto de la conversación, en el registro del servidor ni en lo que ve el
  modelo de IA: el modelo solo recibe la zona («Brisas del Golf, San Miguelito») y el precio. El Worker tapa **todo**
  enlace de mapa con el punto escrito y las coordenadas escritas a mano dentro de Panamá antes del modelo.
- **La auditoría de Brian** (`brian.accion`, no se edita ni se borra): las herramientas de la ubicación van marcadas
  `privado=True` (`dcasa_brian/models/registro.py`): al cerrarse la acción, argumentos, resultado, error y resumen se
  guardan pasados por `tapar` (sin coordenadas —también `!3d…!4d…` de Google y el geohash de Waze—, secretos de `/u/` y
  `/entrega/`, teléfonos ni lo escrito de la casa).
  Mientras espera confirmación los argumentos siguen enteros (con ellos se corre). `ubicacion_de_entrega` no le da al
  modelo los botones de Waze/Maps (llevan el punto) ni la página del motorizado: un «abrir» a la venta.
- El enlace de un solo uso vence a las 24 horas y hay uno vivo por pedido; la página del motorizado sirve mientras haya
  una salida sin entregar (nunca más de 90 días desde la compra), se cierra a los 3 días de entregada o al cancelar
  (con secreto nuevo) y, cerrada, no revive. Fotos de la casa: cinco por enlace y diez por ficha y día. El punto que
  dio en el chat de la tienda se borra de un carrito abandonado a los 30 días. Los
  secretos del enlace se guardan como huella (SHA-256); el de la entrega, en un campo que solo lee ventas y contabilidad.
- `Referrer-Policy: strict-origin` (Google valida la clave del mapa por el dominio y el secreto del camino nunca sale).
- **La política de privacidad** (`website_dcasa/views/legal_templates.xml`) lo dice desde el 2026-11-25 (el dueño dio
  su «sí»): qué se guarda del punto de entrega, para qué, que el punto no pasa por la IA (lo que la clienta escribe,
  como el número de casa, sí) y que lo ve Google.
- **Riesgo aceptado**: los registros de invocación de Cloudflare (Workers Logs, 7 días) guardan la URL de cada visita,
  con el secreto. Solo los ve el dueño de la cuenta y los secretos vencen solos; apagarlos dejaría sin cómo investigar
  una caída.

## Las claves de Google

| Nombre (Cloudflare, Worker `sistemabk` y `sistemabk-staging`) | Para qué | Límites que se le ponen en Google Cloud |
|---|---|---|
| `GOOGLE_MAPS_CLAVE_NAVEGADOR` | El mapa en el navegador (se ve en la página: es normal) | Sitios: `babycaleb.com/*`, `www.babycaleb.com/*`, `sistemabk.juanarrietabusiness.workers.dev/*` (producción hasta el día del dominio), `sistemabk-staging.juanarrietabusiness.workers.dev/*` · APIs: Maps JavaScript |
| `GOOGLE_MAPS_CLAVE_SERVIDOR` | La dirección de calle a partir del punto (Geocoding), desde Odoo | APIs: solo Geocoding |

El buscador del mapa **no usa Google**: busca en la tabla de lugares de la calculadora (barriadas, PH, lugares
conocidos, como los dice la gente). Google ya no da su buscador viejo a proyectos nuevos y el nuevo (Places API New)
no hace falta; si un día se quiere, se activa aparte.

**Sin claves, todo sigue funcionando**: «Usar mi ubicación» (GPS) y la dirección escrita no las necesitan; la zona y
el precio salen de la tabla de la calculadora, nunca de Google. Sin la clave del navegador no se ve el mapa; sin la del
servidor no se llena la calle.

## Contrato entre Odoo y el Worker de Juan

Lo que el Worker de Juan (`juan/`, `puente-wa/`) le manda a Odoo y lo que recibe. Las coordenadas viajan del canal a
Odoo **sin pasar por el modelo**.

### 1. `POST /dcasa/juan/v1/ubicacion` (nuevo)

Misma autenticación que `/herramienta` (`Authorization: Bearer <JUAN_ODOO_TOKEN>`). Lo llama el Worker cuando entra un
mensaje con ubicación (WhatsApp, Telegram, Messenger) o con un enlace de mapa que ya resolvió a coordenadas.

```json
{"conversacion_id": 123, "lat": 9.0012345, "lon": -79.5123456, "origen": "whatsapp",
 "nombre_lugar": "Super 99 Brisas", "direccion": "Vía Domingo Díaz"}
```

- `origen`: `whatsapp` (también Telegram y Messenger: ubicación compartida en el chat) o `enlace` (un enlace de Google
  Maps, Waze o Apple Maps). `nombre_lugar` y `direccion` (opcionales, hasta 120 y 200 letras) son los que trae WhatsApp
  cuando la clienta elige un lugar en vez de su ubicación actual.
- Respuesta `200`: `{"ok": true, "resultado": {"guardada": true, "zona": "Brisas del Golf · Rufina Alfaro · San
  Miguelito", "envio": {…}}}`. `envio` tiene **la misma forma que el resultado de `cotizar_envio`** (con
  `por_ubicacion: true`): el Worker lo pone como consulta previa de `cotizar_envio` para que el modelo conteste con el
  precio, igual que «Usar mi ubicación» del chat de la tienda.
- `422` `{"ok": false, "error": "…", "motivo": "fuera_de_panama" | "coordenadas"}`: el punto no sirve; el Worker le
  dice al modelo «(la ubicación que mandó no es de Panamá)» y el modelo le pide otra.
- `404`: no existe la conversación. Envíos apagados: `200` con `envio` = la respuesta de apagado.
- Odoo nunca escribe las coordenadas en el registro ni en la auditoría.

### 2. La herramienta `enlace_de_ubicacion` (nueva, la usa el modelo)

Parámetro opcional `para_otra_casa` (booleano); necesita conversación. Devuelve `{"enlace": "https://…/u/<token>",
"vence_en_horas": 24, "frase_para_el_cliente": "…", "instruccion": "…"}` (los tres pasos, uno por línea) y, en el
WhatsApp de la API oficial y si no es para otra casa, `"boton_whatsapp": true`: el Worker manda además el botón nativo
«Enviar ubicación» (`location_request_message`) y el modelo nunca ve esa clave. Cuando la clienta confirma su punto en esa página, **Odoo** le escribe por el mismo canal
(`POST /odoo/enviar` del Worker con `"autor": "bot"`) con la zona y el precio del envío, y deja el punto guardado.
Con `autor: "bot"` el Worker lo manda **como el asistente**: no da la conversación por tomada (sin eso, Juan se callaría
como cuando escribe una vendedora) y lo guarda en la historia como mensaje del asistente, para que el modelo lo vea en el
siguiente turno. Cualquier otro valor (o ninguno) es una vendedora, como siempre.

### 3. `cotizar_envio` sin lugar

Si la clienta ya tiene un punto de entrega guardado (o, en las últimas 24 horas, el de la otra dirección que marcó por
un enlace de esta conversación), `cotizar_envio()` sin `lugar` ni `lugar_id` mira de cuándo es:

* **De este chat** (se puso hace menos de 24 horas: el clip, el enlace o la web de hoy; o la clienta ya confirmó en el
  chat, en ese tiempo, que el envío va ahí): cotiza con ese punto (`por_ubicacion: true` y `zona_de_entrega`).
* **De antes** (una compra de hace semanas): `{"estado": "confirmar_ubicacion", "ubicacion_guardada": "Villa Lucre, San
  Miguelito"}`, sin precio ni vendedora (2026-12-02: «me mudé…» y se cotizó con la dirección de antes). Juan pregunta
  «¿Se lo llevamos a …, como la vez pasada?» y, solo si dice que sí, vuelve a llamar con `confirmada: true` (queda en la
  conversación: `dcasa_ubic_confirmada_el`). Si dijo que se mudó o pide su ubicación actual, el Worker no deja usar la de
  antes y Juan se la pide según el canal.

Con la ubicación, la frase nombra **su** zona (la barriada, o el corregimiento y el distrito: «Envío a Villa Lucre, San
Miguelito: $X.»), no el lugar de la tabla que pone el precio, que puede ser un sitio conocido cercano (si ese lugar ya es
su barriada, se nombra como siempre); esa zona va entre los nombres de `respaldo_envio` para la guardia del Worker. El
precio no cambia.
Sin punto devuelve `{"estado": "sin_ubicacion"}` (no es un error: que le pida la ubicación según el canal). Así, cuando
contesta «sí, súmelo» al mensaje del enlace, el modelo vuelve a cotizar sin pedirle nada y llama a `agregar_envio` con el
`lugar_id` que sale.

### 4. Enlaces de mapa en el texto (lo resuelve el Worker)

Se reconocen: `maps.app.goo.gl/…`, `goo.gl/maps/…`, `google.com/maps/…` (`@lat,lon`, `?q=lat,lon`, `ll=`,
`!3dLAT!4dLON`), `waze.com/ul?ll=lat,lon` y `maps.apple.com/?ll=` o `?q=`. Los cortos se siguen **solo** a hosts de
Google (`maps.app.goo.gl`, `goo.gl`, `maps.google.com`, `www.google.com`, `google.com`), como mucho 3 saltos, 5 s y sin
leer el cuerpo; solo 3 cortos por mensaje se siguen por la red, pero **todos** los que traen el punto escrito se tapan.
Del lado de Odoo (Brian), cada salto se revisa con el mismo analizador que hace la petición (urllib3): https, sin
usuario, sin puerto raro ni «\\». Un enlace sin coordenadas (una búsqueda por nombre) no se adivina.

### 5. `guardar_indicaciones(texto)` y `guardar_quien_recibe(nombre?, telefono?)`

Las usa el modelo; guardan en la ficha de destino de la conversación. Devuelven `{guardado, indicaciones|recibe,
instruccion}`; el Worker las trata como escritura (dos llamadas iguales en un turno van a Odoo una vez).

## Qué mejora frente a Nébula

| Nébula | Aquí |
|---|---|
| Teselas de CARTO sin clave (su propio admin dice que no aguantan una tienda pública) | Google Maps con clave limitada a los sitios |
| Dirección de Nominatim (calle y ciudad); sin distrito, corregimiento ni barriada | Zona de la tabla de la calculadora (la misma que pone el precio) y la calle de Google |
| Sin paso de confirmar; la precisión del GPS no se usa | «¿Es aquí?» obligatorio, precisión ≤ 100 m o mover el pin, aviso si lo escrito no cuadra |
| Un punto fuera de Panamá es solo un aviso | No se acepta |
| Nada para el chat | Ubicación de WhatsApp y Telegram, enlaces de mapa y enlace de un solo uso amarrado a la conversación |
| El QR abre una página **permanente** que deja marcar «entregado» sin iniciar sesión | La página se cierra tras la entrega y no cambia nada |
| El precio de la zona no entra en la cotización | El precio del envío del checkout sale del punto |

## Revisión de la pasarela de envíos (2026-12-01)

- **Sumar el envío con la casa ya marcada** (Juan con `agregar_envio`, Andrés con «sumar envío») fallaba con «El registro
  no existe» si además aplicaba la promoción de envío: la línea se marcaba dos veces. Ahora `_dcasa_envio_poner` pone el
  envío con una marca del servidor y la entrega a domicilio no la vuelve a marcar; queda el lugar que se pidió.
- **«Marcar mi casa» del link de pago no quita la promoción prometida.** Si el envío del sistema ya es el del lugar y el
  precio del punto, no se toca. Si cambia, se rehace y la promoción prometida vuelve mientras valga (mismo distrito y la
  compra cumple sus términos); si no, la de hoy. Si cambia lo que paga por el envío, queda una nota en el pedido
  («🚚 El envío del pedido cambió con la casa que marcó la clienta: antes …, ahora …»).
- **El lugar guardado que ya no está** (archivado, o el punto se marcó antes de cargar la tabla) se vuelve a buscar con el
  punto y se guarda: antes el envío quedaba «por cotizar» con un lugar con precio al lado.
- **Google** espera a lo sumo 1,5 s para conectar y 2,5 s para leer (antes, 4 y 4).
- **La página del motorizado** se arma sin poder hacer fallar la confirmación de la venta ni la factura (un error queda en
  el registro y se arma después).
- **«La entrega la hace un proveedor externo.»**: una línea discreta debajo de la entrega a domicilio en el checkout
  (`entrega_con_precio_del_punto`), nunca en «Retiro en tienda», la factura, los PDF, los correos ni el portal.

Lo fija `tests/test_revision_pasarela.py`.

## La página del enlace (`/u`) a pantalla completa (traída de D'CASA, 2026-12-30)

La página que abre la clienta desde WhatsApp o Instagram («marque su casa») usa ahora el patrón de la opción B, el
mismo del carrito. La hizo primero D'CASA (su PR 192, 2026-12-28); aquí va con los colores de Baby Caleb y de usted. El motivo es el mismo: quien movía el mapa a mano no veía «Sí, aquí es», que quedaba al
final de una página larga (con el mapa, el buscador, la tarjeta, el número de casa y lo opcional encima). **No cambió
nada del servidor**: las rutas, lo que mandan y reciben, las zonas, los precios y los textos de precio son los mismos;
los estados «tope», «usado» y «ya no sirve» y la página del motorizado no se tocaron.

**Con mapa (el enlace vigente y la clave de Google):** la página ocupa la pantalla y **no se desplaza**. De arriba
abajo:

1. La franja crema con el nombre de la tienda (más baja que antes).
2. **El buscador** de barriadas. Sus resultados caen sobre el mapa: no lo empujan ni le cambian el tamaño.
3. **El mapa**, en todo lo que queda, con el pin fijo al centro y **encima del pin una etiqueta** con lo que el sistema
   lee: «Mueva el mapa», «Viendo su zona…» o la barriada. Se mueve con **un dedo** (no hay página que bajar debajo).
4. **«② Mi ubicación» flota sobre el mapa**, abajo a la derecha, **con su nombre a la vista** (en el carrito es un
   botón redondo sin texto). Aquí el mensaje del chat dice «2️⃣ Toque «Mi ubicación» y permite»: el botón tiene que
   leerse igual.
5. **La hoja**, siempre a la vista, pegada abajo. Arriba, un sitio de alto fijo: la pregunta «¿Dónde le entregamos?»
   mientras no hay zona y, con la zona, **la zona y el precio del envío**. Debajo, el paso 3. Y un **pie que nunca se
   desplaza**: el error, la línea de **qué falta** («👆 Mueva el mapa hasta su puerta», «🔍 Acérquese más en el mapa»,
   «🏠 Escriba su número de casa»…) y **«Sí, aquí es»**, apagado hasta que no falte nada.

**Dónde vive el número de casa (el paso 3 del chat).** En la hoja, entre la zona y el botón. En el teléfono **sale
cuando el sistema reconoce la zona por primera vez** y ya no se esconde: mientras la clienta mueve el mapa, el mapa
tiene todo el sitio; cuando ya hay zona y precio, la hoja crece y muestra «③ Número de casa e indicaciones» con su
campo, y «Sí, aquí es» sigue a la vista debajo. No hay un toque intermedio: los pasos siguen siendo los del mensaje
(abrir, «Mi ubicación», escribir la casa y «Sí, aquí es»). También sale si hay que mandar la dirección por WhatsApp
(sin permiso de ubicación o barriada que no está en la tabla), porque ese mensaje lleva la casa. En la computadora y
sin mapa está desde el principio.

**Lo opcional** (quién recibe, otro teléfono, la foto) va plegado en el teléfono detrás de un renglón, «＋ Quién
recibe, teléfono y foto»; abierto, se desplaza **dentro** de la hoja y el botón no se va. En la computadora va abierto.

**El teclado.** `dvh` no cuenta el teclado del teléfono. La página escucha `visualViewport` y, con el teclado afuera,
toma el alto del área que de verdad se ve: la hoja (el campo y el botón) queda encima del teclado; mientras se escribe
en la hoja, la franja crema y el buscador ceden su sitio. «Listo» en el teclado suelta el campo.

**El punto no se corre cuando el mapa cambia de tamaño.** El pin va al centro de la caja del mapa; si la caja cambia
de tamaño (la hoja crece, sale el teclado) y el mapa conserva su esquina en vez de su centro, la casa marcada cambiaría
sin que nadie tocara nada. `mapa_entrega.js` tiene `alCambiarElTamano()`: vuelve a poner el punto que había y, durante
un momento, un «idle» que traiga otro centro se devuelve a ese punto sin avisar un punto nuevo. Con el dedo en el mapa
no hace nada. La hoja no se monta sobre el mapa (no tapa el logo ni la letra chica de Google) y deja al mapa unos
200 px como mínimo.

**Si «guardar» falla**, el respaldo («Copiar mi ubicación», «Mandarla por WhatsApp») sale en la hoja, justo **encima**
del pie, y el error dice «Mándenos su ubicación aquí arriba 👆». El botón no se mueve. Sin mapa sigue **debajo** del
botón y el texto dice «aquí abajo 👇», como antes.

**En la computadora (desde 992 px)** y en un teléfono acostado: el mapa grande a la izquierda y un panel de 420 px a
la derecha con el buscador y la hoja. Los botones miden lo que el panel.

**Sin mapa** (sin la clave de Google, o Google no cargó: `body.sin-mapa`) vuelve a ser una página que baja con scroll,
en el mismo orden: el título, el buscador, «② Mi ubicación» como botón grande, «¿Es para otra casa? Búsquela arriba 👆»,
la zona y el precio, el número de casa, lo opcional y el botón. El pie va **pegado al borde de abajo** mientras la
página baja, así que «Sí, aquí es» también está siempre a la vista.

**Tres cosas que cambiaron de sitio y por qué:**

- El buscador subió. El aviso del mapa vive en la hoja, debajo: las flechas de «busque su barriada» ahora apuntan 👆
  (`buscadorArriba`), y «¿Es para otra casa? Búscala» dice «arriba 👆» y solo sale sin mapa.
- El aviso del mapa y la línea de «qué falta» decían casi lo mismo («Ahora mueva el mapa hasta su puerta» / «Mueve el
  mapa hasta su puerta»). En la hoja no cabe repetirlo: cuando los dos dicen lo mismo se ve solo «qué falta».
- La página lleva `viewport-fit=cover` y respeta las zonas seguras del iPhone (`env(safe-area-inset-*)`). Solo esta
  página y solo con el enlace vigente; sus estilos van en una plantilla aparte (`marcar_estilos`) que la del motorizado no
  carga.

**Pruebas** (`tests/test_enlace_pantalla.py`, en Chrome, a 320 × 640, 390 × 844 y 1366 × 650, y una a 844 × 390):
recién abierta nada se desplaza ni se desborda y el botón está a la vista, apagado, con lo que falta; tras mover el
mapa a mano el botón sigue dentro de la pantalla, y con la zona se ven a la vez el número de casa y el botón; con la
casa se enciende y guarda; el punto no se corre cuando el mapa cambia de tamaño (y el mismo corrimiento sin cambio de
tamaño sí cuenta); con el teclado simulado, el campo y el botón quedan en lo que se ve; si «guardar» falla, el respaldo
sale sin mover el botón; lo buscado cae sobre el mapa y pide moverlo; y sin mapa sirve con el buscador y «Mi
ubicación». Las pruebas que ya había de `/u` (`test_auditoria_clienta`, `test_auditoria_2_clienta`) siguen sin cambios.

**Lo que no está comprobado:** el mapa de Google de verdad (cómo se porta al cambiar de tamaño y dónde quedan sus
controles; aquí se usa un mapa de mentira), Safari de iPhone y un teléfono físico, y **el teclado de verdad** (el de la
prueba es simulado: `visualViewport` se encoge a mano). Hay que verlo en staging en un iPhone y un Android antes de
darlo por bueno. Si el truco del teclado no funcionara en algún navegador, el campo se ve igual (el navegador lo trae
a la vista) y el botón aparece al cerrar el teclado.

**Desventajas:** la hoja crece una vez (al llegar la primera zona) y el mapa se encoge en ese momento; en una pantalla
muy baja (320 × 640 con las barras del navegador) el mapa queda en unos 200 px cuando ya se ve el número de casa; y un
dedo que roza el mapa mueve el punto (la hoja lo dice enseguida: la etiqueta, la zona y el precio cambian).

## Dónde está cada cosa

| Pieza | Archivo |
|---|---|
| Motor (punto, zona, avisos, botones, enlaces de mapa) | `addons/dcasa_ubicacion/motor/geo.py`, `motor/enlaces_mapa.py` |
| Zona, precio y calle de Google | `models/zona.py` (`dcasa.ubicacion`) |
| El punto en la ficha | `models/res_partner.py` |
| Enlace de un solo uso | `models/enlace.py` (`dcasa.ubicacion.enlace`), página `/u/<secreto>` en `controllers/publico.py` y `views/paginas_templates.xml` |
| Entrega y QR del motorizado | `models/entrega.py` (`dcasa.ubicacion.entrega`), `views/reporte_templates.xml`, página `/entrega/<secreto>` |
| Precio en el checkout | `models/delivery.py`, `controllers/checkout.py`, `views/checkout_templates.xml`, `static/src/interactions/checkout_ubicacion.js` |
| El mapa (navegador) | `static/src/lib/mapa_entrega.js` |
| Juan y Brian | `models/herramientas.py`, `models/herramientas_casa.py`, `controllers/juan.py`; la auditoría tapada en `dcasa_brian/models/{registro,accion}.py` |
| Quién recibe, teléfono, foto y «Avisar que llegué» | `motor/casa.py`, `models/res_partner.py`, `views/casa_views.xml`, `views/casa_iconos_templates.xml` |
| Pruebas | `tests/` (`test_motor`, `test_modelos`, `test_rutas`, `test_brecha_envio`, `test_avisos`, `test_casa_motorizado`, `test_auditoria_datos`, `test_auditoria_clienta` con el checkout por HTTP y el navegador) |
| Los avisos de la entrega (pedir el punto al comprar, «🚚 Sale hoy») | `models/avisos.py`, `models/herramientas_avisos.py`, `views/avisos_views.xml`, `data/avisos_data.xml`; la respuesta en `juan/src/dcasa/prompt.ts` |
| Borde | `edge/src/routing.ts` (sin caché, secreto fuera del registro), `edge/src/handler.ts` (las dos claves) |
| Para copiarlo a D'CASA | [UBICACION_PARA_DCASA.md](UBICACION_PARA_DCASA.md) |
