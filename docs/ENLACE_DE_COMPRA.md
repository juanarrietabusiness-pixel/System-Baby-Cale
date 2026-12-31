# Un solo enlace para completar los datos, confirmar la dirección y pagar (`dcasa_compra`, 2026-12-30)

Pedido del dueño: «vamos a fusionar el link de pago con la dirección y ubicación». Antes iban dos enlaces (el del mapa y
después el de pago). Ahora, con *Ajustes de Juan › Un solo enlace para completar los datos y pagar* (encendido de fábrica),
el enlace de pago de una cotización es `/mi-compra/<id>/<firma>`. Traído de D'CASA (`compra_cliente.py`) y adaptado.

## Qué ve la clienta

1. **Si le falta algo** (nombre y apellido, documento, correo o su casa en el mapa): la página se lo pide y le avisa «Esto se
   llena una sola vez». Queda en su ficha. La casa se marca en la página del mapa de siempre (`/u/…`), que vuelve sola.
2. **Si ya está todo:** «¿Este pedido va para esta dirección?». **Sí** → paga. **No, a otra** → el mapa, y se guarda como una
   dirección aparte: la suya no se pisa. Una casa que acaba de marcar con este enlace ya cuenta como confirmada.
3. **El aviso de la hora de corte**, antes de pagar: «Si paga después de la 1:00 p. m., lo más probable es que su pedido salga
   al día siguiente. Según la logística, la entrega puede tomar unas 24 horas». Pasada la hora, lo dice en presente. Por la
   agencia habla de la salida hacia la agencia y no promete 24 horas. No sale en un retiro. No frena el pago. Sale también en
   la página del pedido y dentro de su ventana de pagar. Los sábados el corte es otro (12:00), y si mañana es domingo o está en
   «Días sin envíos» (Ajustes de Juan) dice el día en que sale: «el sábado 2 de enero».
4. **Pagar** lleva a la página de pago del pedido, por el total que vio. Si el total cambió, primero se lo enseña.

Lo guardado sale tapado. Nombre y documento guardados no se cambian: «Está mal» le avisa al equipo. El correo y la dirección sí
se cambian, solo para ese pedido si ya había otros.

## La puerta (la cierra el servidor)

`sale.order._dcasa_compra_por_que_no_paga` decide, y la preguntan la página de la compra, la del pedido (también con
`payment_amount` en la dirección), `/my/orders/<id>/transaction` y `payment.transaction.create`. Solo para cotizaciones a las que
se les sacó el enlace único. **Nunca frena ni cambia un pago que ya empezó.**

- A domicilio pide siempre un punto confiable (`_dcasa_ubic_confiable`) y la dirección confirmada. Lo confirmado es una huella
  de la ficha, el punto y las indicaciones: si algo cambia, se pregunta otra vez.
- Por la agencia o a retiro no se pide punto ni se pregunta; en la agencia se enseña a dónde va.
- **Lugar vetado** (`sale.order._dcasa_lugar_vetado`): lo dice, ofrece otra dirección y no deja pagar.
- **Casa sin tarifa de envío:** no paga hasta que el equipo ponga el envío o toque «Cobrar sin envío» en la venta. Le queda una
  tarea a quien la atiende.
- **Un envío con precio puesto por una persona** no cambia de dirección solo: avisa al equipo. Si ella marca su casa por primera
  vez, el precio se queda y sale la tarea «Revisar el precio del envío»; no frena el pago (eso lo decide el dueño).
- **Un pago a medio abrir** (`draft`, menos de 2 horas): puede llenar el nombre, el documento o el correo si faltan, porque no
  cambian el total; la entrega no. Si el pago lo abrió con el enlace de antes, se le sigue dando ese enlace.
- **Un pago en camino** (`pending`): no se abre otro. Ni la página, ni la del pedido, ni el asistente.
- **Si no aprobó Yappy a tiempo, puede pagar otra vez a los 7 minutos** (`VIDA_DE_UNA_ORDEN_DE_YAPPY`: Yappy cierra la orden a
  los 5; 2 de margen), por el mismo total y con el aviso «si ya le descontaron, no pague otra vez y escríbanos». Si Yappy avisa
  rechazo, cancelación o expiración, enseguida. La página pregunta sola cada 15 segundos (hasta 10 minutos) y saca el botón.
- El total y la entrega siguen cerrados mientras exista ese `pending`: su aviso puede llegar tarde. Si llega, paga y confirma una
  sola vez; el segundo cobro va a revisión de una persona. Si el equipo cambió el total, también va a revisión.
- **Si el dinero entró y lo mira una persona** (`dcasa_yappy_revision`, `dcasa_tilopay_revision`): las dos páginas avisan «no pague
  otra vez» sin frenar, y el asistente la pasa a una persona. Esa marca no se quita nunca: el aviso se va cuando alguien de
  Gerencia marca como hecha la tarea del cobro (o el pedido queda pagado). Se cierra al resolverlo, no antes.
- Un `pending` que no es de Yappy frena sin límite de tiempo. Tilopay no usa `pending`: sus intentos quedan en `draft`.
- **Si el enlace venció y el equipo le dio más tiempo a la venta**, la página del pedido y el mapa dan un enlace único nuevo.

## Quién lo saca

El asistente (`enlace_de_pago`, `pagar_con_tarjeta`, el recordatorio de pago y el último aviso de la cotización), «Enlace de pago» en
Conversaciones, `sacar_enlace_de_pago_en_linea` y el botón **«Enlace de pago»** de la Zona de Ataque (copiar o mandarlo por el chat).
Todos dan el mismo. Con el enlace único el asistente ya no manda antes el del mapa; **los datos para transferencia sí siguen
pidiendo la casa primero**. El asistente recibe el enlace, nunca los datos: al chat solo llega «completó sus datos», sin valores;
el detalle queda en la nota del pedido.

Una venta ya confirmada, o sin pasarela en línea, sigue con el enlace de antes. Apagado el interruptor, todo vuelve a como era y
los enlaces únicos ya mandados dejan de abrir (se saca otro).

## Seguridad

Firma HMAC con una sal propia, vence con el enlace de pago (pasar a pagar no da más tiempo), 60 peticiones por minuto por IP, 2 KB
por cuerpo, `no-store`, sin indexar, CSP con nonce y sin marcos. El `GET` no lleva ningún dato (WhatsApp lo abre para la vista
previa). Dos pestañas no se pisan (`version`). Un documento que ya es de otra ficha no se guarda, no se une y no se le dice a la
clienta: queda en la venta para que el equipo lo revise. Con un correo de otra ficha, la página se ve igual que con uno libre
(«Solo para este pedido», la huella, la versión y el enlace siguiente).

Sin sesión, la página del pedido (`/my/orders/<id>?access_token=…`) de una venta con enlace único no da sus datos ni por otro lado:
el reporte (`report_type` pdf, html o text), el XML, las guías de entrega y los mensajes con la cotización adjunta. Con su sesión o
siendo del equipo, todo sale entero. El portal no lee `dcasa_compra_cedula` ni la excepción de envío. El Worker del borde no guarda `/mi-compra/` ni escribe la firma en el
registro.

## Sin resolver

- Con un pago a medio abrir y sin la casa, sigue esperando hasta 2 horas o que el equipo le ayude: moverla cambiaría el total.
- Un correo del equipo se rechaza (la ficha no lo acepta) sin decir de quién es, pero se nota que no se aceptó.
- En OTRO pedido, a quien dio un dato que era de otra ficha se le vuelve a pedir: ahí sí podría sospecharlo.
- Una clienta de Instagram o Messenger sin celular: la página no se lo pide.
- El mapa de Google y el teclado, sin probar en un teléfono de verdad.
