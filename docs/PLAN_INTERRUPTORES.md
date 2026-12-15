# Plan: interruptores de los mensajes automáticos (mapa y comprobante)

> Guardado el 2026-12-11. **Programado el 2026-12-14, sin desplegar** (va en el mismo despliegue largo que la fase B
> de `docs/PLAN_INSTAGRAM.md`). Auditoría hecha en modo lectura el 2026-12-11 (producción en `0c613cf`).
>
> **Cambio del dueño (2026-12-14): las dos casillas vienen ENCENDIDAS** («por defecto deben estar activadas»). Lo de
> hoy sigue igual hasta que Gerencia apague una. Donde abajo dice que la del mapa viene apagada, manda esto.

## Cómo quedó (2026-12-14)

- **«Pedir la ubicación sola al confirmar»** (`ubicacion_automatica`, `dcasa_ubicacion/models/ajustes.py`, en el
  formulario con `views/ajustes_views.xml`): encendida de fábrica. Apagada, `_dcasa_pedir_ubicacion_al_confirmar`
  (`avisos.py`) no le escribe a la clienta: anota `dcasa_ubic_pedida_el` y deja «📍 Pedirle la ubicación de entrega»
  con la nota «en Ajustes de Juan está apagado…». El botón, «Sale hoy» y `pedir_ubicacion_al_cliente` no cambian.
- **«Mandar solo el comprobante de pago por WhatsApp»** (`comprobante_automatico`,
  `dcasa_conversaciones/models/mensajes_automaticos.py`, junto a «Recordarle el pago una vez»): encendida de fábrica.
  Apagada, `_dcasa_cron_comprobantes_por_whatsapp` devuelve 0 sin mandar nada (y `ver_factura` dice por qué). Al
  volver a encenderla, `write` mueve `dcasa_conversaciones.comprobante_wa_desde` a «ahora».
- **Bases que ya existían:** Odoo crea las dos columnas al actualizar y las llena con el valor de fábrica (`True`,
  `_init_column`); no hace falta subir la versión ni una migración. Lo prueban
  `test_encendida_de_fabrica_tambien_en_una_base_que_ya_existia` en los dos módulos.
- **MCP:** `ver_mensajes_automaticos` (lectura) y `cambiar_mensajes_automaticos(mensaje, activo)` (construcción),
  solo Gerencia como `cambiar_recordatorio_de_pago`. Cubren `mapa`, `comprobante`, `recordatorio_pago` y `recompra`
  («Volver a pedir», que también sale solo). Anotadas en `docs/BRIAN.md`.
- **Guía:** `juan-mensajes-automaticos` y una línea más en `envio-pedir-ubicacion-venta`.
- **Después del despliegue:** revisar en Ajustes de Juan que las dos casillas quedaron encendidas.

## Por qué

El dueño, 2026-12-11: al darle «Pago correcto» a una venta a domicilio sin punto confiable, Caleb le manda solo a la
clienta «🛍️ ¡Gracias por su compra! 📍 Para que el motorizado llegue directo a su casa, márquela aquí: …», aunque la
vendedora ya sepa dónde es. **«No queremos que se mande solo.»** Hoy no hay casilla para apagarlo.

- El mensaje del mapa sale al **confirmar** la venta (`addons/dcasa_ubicacion/models/avisos.py:256` y `:276`), no solo
  con «Pago correcto». Existe desde el 2026-11-25 (`2933200`). Solo lo frenan: punto confiable en la dirección de entrega,
  «No contactar», el canal o Caleb apagados, o un mensaje del equipo a la clienta en los últimos 30 min (`e1007b9`).
- El comprobante en PDF automático es nuevo del 2026-12-10 (`addons/dcasa_conversaciones/models/comprobante_whatsapp.py:202`,
  llamado desde el mantenimiento de 5 min, `conversacion.py:874`). Texto: «¡Muchas gracias! 👼🏻 Ya validamos su pago. Le
  dejo aquí su comprobante de pago del pedido S000XX. Cualquier duda, con gusto le ayudo.» + PDF. Tampoco tiene casilla.

## Cambios (todo en Odoo; despliegue largo, una sola vez)

1. **Casilla del mapa** en Ajustes de Juan, «Pedir la ubicación sola al confirmar», **apagada de fábrica** (lo pidió el
   dueño), con historial. El campo vive en `dcasa_ubicacion` heredando `dcasa.juan.ajustes` (ese módulo ya depende de
   `dcasa_conversaciones`), y se muestra en el formulario de Ajustes de Juan con una vista heredada.
   - En `_dcasa_pedir_ubicacion_al_confirmar` (`avisos.py:276`): con la casilla apagada no le escribe a la clienta; hace
     lo mismo que el camino «persona» de `_dcasa_pedir_ubicacion` (`:308`): anota `dcasa_ubic_pedida_el` y deja el
     pendiente «📍 Pedirle la ubicación de entrega» (`_dcasa_actividad_pedir_ubicacion`) con el motivo «la casilla de
     pedirla sola está apagada». El botón «📲 Pedir ubicación por WhatsApp», el «🚚 Sale hoy» y la herramienta de Brian
     `pedir_ubicacion_al_cliente` no cambian (los dispara una persona).
2. **Casilla del comprobante** en Ajustes de Juan, «Mandar solo el comprobante de pago por WhatsApp», **encendida de
   fábrica** (así está hoy; el dueño no pidió apagarla), con historial, junto a «Recordatorio de pago»
   (`views/ajustes_views.xml:32`).
   - En `_dcasa_cron_comprobantes_por_whatsapp` (`comprobante_whatsapp.py:202`): apagada → no manda nada. «Pago correcto»
     y `enviar_factura_al_cliente` de Brian siguen mandándolo (los dispara una persona). Ojo: al volver a encenderla,
     mandaría el de las facturas pagadas de hoy y ayer que no lo tengan; decirlo en la ayuda de la casilla o, al
     encender, mover `dcasa_conversaciones.comprobante_wa_desde` a «ahora» para que solo cuente lo nuevo.
3. **MCP (regla del repo):** `ver_mensajes_automaticos` (lectura: qué mensajes le salen solos a la clienta —mapa al
   confirmar, comprobante, recordatorio de pago— y si están encendidos) y `cambiar_mensajes_automaticos` (prender o
   apagar cada uno), con el mismo nivel y grupos que `cambiar_recordatorio_de_pago`
   (`dcasa_conversaciones/models/herramientas_juan_pago.py:315`). Descripciones de 260 letras o menos, con ejemplos.
4. **Guía:** entrada en `addons/dcasa_guia/data/guia.json` en palabras sencillas («Mensajes que Caleb manda solo» → dónde
   se apagan).
5. **Pruebas** `post_install`: mapa apagado → no sale mensaje y queda el pendiente; mapa encendido → igual que hoy;
   comprobante apagado → el mantenimiento no manda nada y «Pago correcto» sí; las dos herramientas MCP; si se abre un
   método al RPC, `LISTA_BLANCA` de `dcasa_base/tests/test_superficie_rpc.py`. Anotar las herramientas en
   `docs/HERRAMIENTAS_BABY_CALEB.md`.

## Cómo se despliega (para ahorrar)

Va en el **mismo** despliegue largo que la Fase B de `docs/PLAN_INSTAGRAM.md` (las dos tocan Odoo). Orden sugerido:
1. Instagram Fase A (solo Caleb, despliegue corto).
2. Un solo despliegue largo con Instagram Fase B + estos interruptores: CI completo con staging, `main` por avance rápido,
   Desplegar (Odoo) con `respaldo_previo`, Desplegar Juan si cambió el Worker, revisar `/dcasa/salud`.
3. Después: revisar en Ajustes de Juan que «Pedir la ubicación sola al confirmar» y el comprobante quedaron
   encendidos (cambio del dueño del 2026-12-14).

## Mientras tanto (sin código)

Para que no salga el mensaje del mapa, la vendedora guarda el punto **antes** de «Pago correcto»: con Brian y el enlace
del mapa («guarda esta ubicación de Ana: https://maps.app.goo.gl/…»), o con la ubicación que la clienta mandó por el chat
o marcó en la web. Si en la venta se ve el botón «📲 Pedir ubicación por WhatsApp», el mensaje va a salir.
