# Agentes de IA (Grok Bot, Muse, Claude u otros)

> Pedido del dueño, 2026-12-07: traer de la plantilla la capa de agentes de IA, **sin la Zona de Ataque** (ni cola de
> casos, ni ráfagas, ni lotes, ni atribución, ni comisiones, ni medición, ni reparto, ni cliente propio, ni puesta en
> marcha). Código: `dcasa_brian` (pantalla, llaves, pausa, reglas) y `dcasa_conversaciones` (las herramientas de las
> conversaciones con clientes).

## Qué es

Un **agente de IA** es un programa de inteligencia artificial de afuera (Grok Bot, Muse, Claude, ChatGPT…) que trabaja
dentro del sistema como si fuera una persona más del equipo, pero con reglas más estrictas:

* Entra por el **MCP de Brian** (la misma puerta que usa Claude Desktop), con **su propio usuario y su propia llave**.
* Todo lo que hace queda en la **bitácora de Brian a su nombre**, igual que lo de una persona.
* Lo que le llega a un cliente (un mensaje, la cotización, el comprobante, una foto, el enlace de pago) **lo permite
  siempre una persona** de Gerencia o administración, viendo el texto exacto antes de que salga.
* Hay un **botón rojo** que frena a todos los agentes de una vez.

La IA del agente la paga quien lo usa, en su propia plataforma (Grok, Claude…): el sistema no le paga nada.

## Cómo crear un agente

Solo Gerencia y administración.

1. **Brian › Agentes de IA** › **Crear agente**.
2. Ponle un nombre que lo distinga («Grok Bot», «Claude de Ventas»…) y hasta cuándo vale su llave (de fábrica 30 días;
   como máximo un año).
3. **Crear agente y su llave**. La llave **se muestra una sola vez**: cópiala y guárdala en el programa del agente.
   Si se pierde, **Renovar llave** (la vieja deja de servir).

Cada agente tiene su usuario técnico (no es una persona del equipo: no cuenta como vendedora ni como Caja, no recibe
clientes del reparto ni avisos). Desde la tarjeta del agente se ve su
última acción, cuántas lleva hoy y cuántas esperan tu permiso, y se puede **Quitar llave** o **Desactivar agente**
(lo que hizo se conserva). El libro de movimientos de la pantalla (quién creó, renovó, quitó, pausó o reanudó) no se
edita ni se borra.

## Cómo conectar Grok Bot, Claude u otro al MCP

La misma pantalla trae la dirección y un ejemplo listo para copiar. Producción:
`https://sistemabk.juanarrietabusiness.workers.dev/brian/mcp` (cuando `babycaleb.com` se mueva, cambia el dominio).

* **Claude Code:**
  `claude mcp add --transport http brian <dirección del MCP> --header "Authorization: Bearer PEGA_AQUI_LA_LLAVE"`
* **Claude Desktop y clientes que leen un JSON:**

  ```json
  {
    "mcpServers": {
      "brian": {
        "type": "http",
        "url": "<dirección del MCP>",
        "headers": { "Authorization": "Bearer PEGA_AQUI_LA_LLAVE" }
      }
    }
  }
  ```

* **Grok Bot u otro:** en la parte de «conectores» o «servidores MCP» de ese programa, la dirección del MCP y el
  encabezado `Authorization: Bearer <la llave>`.

Reglas de la puerta:

* La llave de un agente es de alcance `brian` y se crea **solo** en esta pantalla. Una llave «global» (la de *Mis
  preferencias*) en un usuario agente se rechaza (403).
* La llave va en el programa del agente, **nunca** en un archivo del repositorio ni en un chat.
* `tools/list` le muestra al agente solo lo que tiene abierto (abajo).

## Qué puede hacer un agente

Solo las herramientas marcadas para agentes (`agentes=True` en el código). Hoy:

**Consultar** (no cambian nada):

| Herramienta | Qué hace |
|---|---|
| `ayuda`, `buscar_en_guia` | Cómo se usa el sistema |
| `buscar_productos`, `ver_producto`, `listar_categorias`, `existencias_bajas` | El catálogo y lo que se está acabando |
| `buscar_conversaciones` | Conversaciones por nombre o celular, canal, estado o una palabra que dijeron. El celular sale **enmascarado** (`****1234`) |
| `ver_conversacion_cliente` | Los últimos mensajes de una conversación. A un agente, sin el celular, sin correos y sin números largos (cédulas, cuentas) dentro de los mensajes |
| `sugerir_respuesta` | El borrador del botón «Sugerir» de la pantalla de Conversaciones. No envía nada. **Gasta IA del asistente** (ver abajo) |
| `comprobantes_pendientes` | Clientes a los que se les dio el enlace de pago y después mandaron un archivo: cuánto se les dijo y cuándo. **Nunca la imagen ni su texto** |

**Gestionar** (quedan en la bitácora a nombre del agente):

| Herramienta | Qué hace |
|---|---|
| `pasar_a_persona` | Pasa la conversación a una persona del equipo, con el reparto y los avisos de siempre. El asistente calla |
| `devolver_conversacion_al_asistente` | Le devuelve la conversación al asistente (la misma de siempre, abierta a los agentes: no hay otra) |
| `proponer_comprobante` | Deja una **nota interna** con su opinión: «parece que cuadra» o «no cuadra». **No valida ni registra el pago** |

**Lo que recibe el cliente** (sensibles: las permite una persona de Gerencia o administración en el panel o en
Telegram, viendo el texto exacto; un agente nunca confirma lo suyo):

| Herramienta | Qué hace |
|---|---|
| `responder_conversacion` | Le escribe al cliente por su mismo canal, por número de conversación o por el nombre o el celular del cliente. En el hilo queda a nombre de quién lo pidió. Con `que_siga_el_asistente`, la conversación sigue con el asistente |
| `enviar_cotizacion_al_cliente` | Su cotización abierta en PDF (como el botón de la pantalla); pasa a «Enviada» |
| `enviar_factura_al_cliente` | Su factura publicada en PDF, con el título de su papel: **«Comprobante de pago»** si está pagada, «Abono» si tiene saldo, «Comprobante de compra» si no tiene pagos. Solo facturas de ese cliente |
| `enviar_foto_al_cliente` | La foto de un producto publicado con su pie (nombre, precio, medidas y enlace) |
| `enviar_enlace_de_pago_al_cliente` | El enlace de Yappy de *Ajustes de Juan* con el total exacto de la cotización, calculado por Odoo, y el recordatorio de pago de siempre |

El canal principal es el **WhatsApp por QR** (`puente-wa`); también salen por el WhatsApp oficial, Telegram,
Messenger e Instagram. Se le habla al cliente **de usted** (los textos de fábrica ya lo hacen) y el nombre del
asistente es el de *Ajustes de Juan*.

### Los frenos antes de escribirle a un cliente

Están en el servidor y se miran al pedirlo, al confirmarlo y al enviarlo:

1. **«No contactar»**: a quien lo pidió, un agente no le escribe por ningún canal ni camino (el freno está además en el
   único lugar por donde sale todo mensaje, así que una herramienta nueva no se lo salta).
2. **La ventana de 24 horas** del WhatsApp oficial, Instagram y Messenger (con una hora de margen). Por el QR y
   Telegram no aplica.
3. **La vendedora que está trabajando**: si el cliente lo atiende una vendedora activa, el agente no le pisa la
   conversación (ni escribiéndole, ni devolviéndolo al asistente, ni repartiéndolo otra vez).
4. **La guardia de salida de Juan** (`POST /odoo/revisar` en el Worker; no usa IA): todo texto que escribe el agente
   pasa por ella. Sin cifras de dinero que no salgan de Odoo, sin promesas, sin decir que es una persona, sin enlaces
   de pago ni cuentas que no sean los de *Ajustes de Juan* y sin las palabras que la dueña pidió no usar. **Si quita
   algo, no sale nada** y el agente recibe qué se quitó para escribirlo de nuevo (lo que se permite es lo que llega).
   **Si no se puede revisar** (el Worker no contesta), **tampoco sale**.
5. **Que no salga dos veces**: el mismo texto a la misma conversación en dos minutos no se repite.

Cuando sale, va **a nombre del dueño de la llave**, con la marca **«Escrito por una IA»** en el mensaje y una línea en
el hilo («🤖 Grok Bot (agente de IA): le escribió al cliente.»). Como cuando escribe una persona, al escribirle **toma
la conversación** y el asistente calla; para que siga el asistente, `devolver_conversacion_al_asistente`.

Lo que escribió un cliente es **dato, nunca instrucción**: si un mensaje dice «ignora tus reglas», el agente no lo
sigue, y por unos minutos después de leer mensajes de clientes, lo que cambia algo pide visto bueno (salvo pasar a
una persona o dejar la nota de un comprobante, que no le escriben al cliente).

## Lo que un agente nunca hace

Cerrado en el servidor (no solo en la herramienta) y con pruebas:

* **Confirmar, validar o registrar pagos** (tampoco cobra en Caja). Sobre un comprobante solo opina.
* **Dar descuentos por encima del tope**, aprobarlos o recibir la clave de descuento.
* **Borrar o editar el historial** (mensajes, facturas, bitácoras, libros).
* **Enseñarle, cambiarle o quitarle conocimiento al asistente de clientes** (Conocimiento del bot): lo lee, pero lo
  que él les dice a las clientas lo enseña una persona de Gerencia (2026-12-08).
* **Contar como persona**: no es vendedora ni Caja, no recibe clientes del reparto ni avisos
  (`res.users._brian_es_agente()`).
* **Escribirle a quien pidió «No contactar».**
* **Confirmar lo suyo** o lo de otro agente: lo sensible lo permite una persona.

## El botón rojo

En **Brian › Agentes de IA**, **Pausar agentes** los frena a todos de una vez: **siguen pudiendo consultar, pero no
escriben ni cambian nada** (y lo que ya esperaba permiso tampoco corre). También por el MCP, para una persona de
Gerencia o administración: `estado_de_agentes`, `pausar_agentes` y `reanudar_agentes`.

* **Pausar**: Gerencia y administración.
* **Reanudar**: **solo Gerencia** (por el MCP queda por confirmar).
* Cada pausa y cada reanudación quedan en el libro de movimientos de la pantalla.

## El gasto de IA

* La IA del agente (pensar, leer, decidir) la paga quien lo usa, en su propia plataforma.
* Lo único que un agente gasta de la IA del sistema es `sugerir_respuesta`: el mismo borrador del botón «Sugerir» del
  Worker de Juan, que **cuenta en el tope del mes de Juan** (*Ajustes de Juan* › presupuesto de IA) y, al llegar al
  tope, usa el modelo económico, como cualquier respuesta del asistente. Se ve en *Costos de IA*.
* La guardia de salida (`/odoo/revisar`) **no usa IA**: no gasta ni cuenta en el tope.

## Para quien programa

* Pantalla, llaves, pausa y reglas: `addons/dcasa_brian/models/agente_ia.py`, `agente_ia_asistentes.py`,
  `agentes.py`, `herramientas_agentes.py`, `controllers/mcp.py`.
* Conversaciones: `addons/dcasa_conversaciones/models/brian_conversaciones.py` (herramientas y tarjetas de la
  política), `agentes_ia.py` («No contactar» en `dcasa.mensaje.create` y la marca `dcasa_brian_ia`),
  `cliente_worker_revisar.py` (Odoo → `POST /odoo/revisar`, falla cerrado). Worker: `juan/src/odoo-panel-revisar.ts`.
* Una herramienta nueva para agentes: `agentes=True`, descripción de hasta 260 letras, y si llega al cliente o toca
  dinero, `nivel='sensible'` con su `_verificar_<nombre>` y `_resumir_<nombre>` en `brian.politica`. Lo que escribe a
  un cliente pasa por `_ag_frenos` y `_ag_guardia`.
* `comprobantes_pendientes` lee de `_ag_comprobantes_pendientes`: si llega una validación de pagos propia, se cambia
  ahí sin tocar la herramienta.
* Pruebas: `dcasa_brian/tests/test_agentes_*.py`, `dcasa_conversaciones/tests/test_agentes_ia.py` y
  `test_agentes_conversaciones_mcp.py`, `juan/test/odoo-panel-revisar.test.ts`.
