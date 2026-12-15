# Conectar Baby Caleb: correo, Telegram, la IA de Meta y WhatsApp por QR

Escrito el 2026-12-01 para el dueño, en el orden más práctico. Los bloques de texto se pegan tal cual en **Claude en
Chrome** (la extensión), uno a la vez, y se le devuelve a la sesión de Claude Code lo que conteste.

## Dos reglas antes de empezar

1. **Ninguna clave pasa por un chat**, tampoco por el de Claude en Chrome. El agente abre las pantallas y escribe los
   **nombres**; el **valor** lo pegas tú desde tu gestor de contraseñas. Cada bloque le dice que se detenga a tiempo.
2. **Lo de `sistemabk` va antes del despliegue, lo de Juan y el puente va después.** Odoo lee sus claves al arrancar:
   si están puestas antes del despliegue, una sola reiniciada las toma todas. Los Workers de Juan
   (`sistemabk-chatbot`) y del puente (`sistemabk-puente-wa`) todavía no existen en producción: los crea Claude Code en
   ese mismo despliegue.

## El orden

| Paso | Quién | Qué | Cuándo |
|---|---|---|---|
| 1 | Tú | 6 contraseñas en tu gestor | Ya |
| 2 | Tú (celular) | Dos bots de Telegram con @BotFather | Ya |
| 3 | Chrome | Correo: Resend y el dominio `babycaleb.com` (Bloque A) | Ya: la verificación del DNS tarda |
| 4 | Chrome + tú | La llave de Meta (Muse) (Bloque B) | Ya |
| 5 | Chrome + tú | Claves en `sistemabk` (Bloque C) | **Antes** del despliegue |
| 6 | Claude Code | Despliegue + crear Juan y el puente de producción | Al terminar el paso 5 |
| 7 | Chrome + tú | Claves en `sistemabk-chatbot` (Bloque D) | Después del paso 6 |
| 8 | Chrome | Ajustes de Juan: la IA y su respaldo (Bloque E) | Después del 7 |
| 9 | Tú | Telegram de Juan (registrar y `/miid`) | Después del 8 |
| 10 | Chrome + tú | Telegram del administrador (Brian) (Bloques F y F2) | Después del 9 |
| 11 | Chrome + tú | WhatsApp por QR (Bloque G) | Después del 10 |
| 12 | Chrome | Encender el correo del comprobante (Bloque H) | Cuando Resend diga «Verified» |

## Paso 1 — Seis contraseñas (tú, en tu gestor)

«Generar contraseña»: **40 caracteres, solo letras y números**, una distinta para cada nombre. Guárdalas con el nombre
exacto:

`JUAN_ODOO_TOKEN` · `JUAN_WORKER_TOKEN` · `WA_TOKEN` · `WA_SESION_CLAVE` (**nunca se cambia**: si se pierde, hay que
volver a escanear el QR) · `TELEGRAM_WEBHOOK_SECRET_JUAN` · `BRIAN_TELEGRAM_SECRETO`.

## Paso 2 — Dos bots de Telegram (tú, en el celular)

En Telegram, escríbele a **@BotFather**:

1. `/newbot` › nombre `Brian Baby Caleb` › un usuario que termine en `bot`. El token que te da va a tu gestor como
   **`TELEGRAM_BOT_TOKEN`** (el del administrador).
2. `/newbot` otra vez › nombre `Baby Caleb` › otro usuario. Ese token va como **`TELEGRAM_BOT_TOKEN_JUAN`** (el de Juan,
   para pruebas y avisos).

Son dos bots distintos a propósito: un bot solo tiene un destino.

## Paso 3 — Bloque A: el correo (Resend)

```text
Necesito conectar el correo de Baby Caleb con Resend. NUNCA copies, leas ni repitas una clave: cuando una
clave vaya a aparecer en pantalla, DETENTE y avísame para que la maneje yo.

Paso 1. SOLO MIRA: Cloudflare (cuenta de Juancito) › Websites › babycaleb.com › DNS › Records. Dime qué
        registros MX hay, qué TXT empiezan con «v=spf1» o «v=DMARC1» y qué CNAME hay. No cambies nada.
Paso 2. En resend.com (cuenta del dueño) › Domains › Add Domain › babycaleb.com. Si Resend ofrece configurarlo
        solo con Cloudflare, usa eso. Si no, copia cada registro que muestra Resend en Cloudflare › babycaleb.com
        › DNS › Records › Add record, EXACTAMENTE como lo muestra (tipo, nombre, contenido, prioridad), con
        «Proxy status» en «DNS only» (nube gris). Si Resend pide un _dmarc y en el paso 1 ya había uno, NO
        agregues otro.
Paso 3. En Resend toca «Verify» y dime el estado de cada registro (puede tardar; si dice «Pending», sigue).
Paso 4. Cloudflare › babycaleb.com › Email › Email Routing. Si en el paso 1 había MX de otro proveedor (Zoho,
        Google, un hosting), DETENTE y avísame: activarlo cambiaría por dónde llega el correo. Si no había MX:
        actívalo, crea la dirección clientes@babycaleb.com que reenvíe al Gmail del dueño y avísame para que yo
        confirme el correo de verificación.
Paso 5. Resend › API Keys › Create API Key: nombre «Odoo produccion», permiso «Sending access» (solo envío).
        Antes de pulsar «Create», DETENTE y avísame: la clave la copio yo a mi gestor como RESEND_API_KEY.
Paso 6. Devuélveme lo que viste en cada paso.
```

## Paso 4 — Bloque B: la llave de Meta (Muse)

La IA de Meta (Muse Ember o Muse Spark, en modo estándar) necesita esta llave. Los modelos «contributor» que se usaban
antes los retira Meta el 16 de diciembre de 2026 (desde entonces no contestan); desde el 2026-12-14 el de Meta es
**Muse Ember 1.1** (pedido del dueño). Ver `docs/JUAN.md` §8.

```text
Necesito una llave nueva de la API de modelos de Meta para el bot de clientes de Baby Caleb. NUNCA copies,
leas ni repitas la llave.

Paso 1. Abre https://dev.meta.ai con la misma cuenta de desarrollador donde está la llave de D'CASA y ve a la
        sección de las llaves de la API (API keys).
Paso 2. Prepara una llave NUEVA con el nombre «sistemabk-chatbot produccion» (no reutilices la de D'CASA).
Paso 3. Antes de crearla, DETENTE y avísame: la creo y la copio yo a mi gestor como META_AI_API_KEY.
```

## Paso 5 — Bloque C: claves en `sistemabk` (antes del despliegue)

```text
Vamos a poner claves en un Worker de Cloudflare. TÚ SOLO ESCRIBES LOS NOMBRES; los valores los pego yo. Nunca
leas, copies ni repitas un valor.

Paso 1. SOLO MIRA: GitHub › System-Baby-Cale › Settings › Environments › production. Dime si en «Environment
        secrets» existen RESEND_API_KEY, TELEGRAM_BOT_TOKEN o BRIAN_TELEGRAM_SECRETO (solo los nombres).
Paso 2. Cloudflare (cuenta de Juancito) › Workers & Pages › sistemabk › Settings › Variables and Secrets.
        SOLO MIRA primero: dime qué nombres ya existen.
Paso 3. Agrega, tipo «Text»: JUAN_URL con el valor https://sistemabk-chatbot.juanarrietabusiness.workers.dev
        (sin barra al final).
Paso 4. Para cada uno de estos, tipo «Secret»: pulsa «Add», escribe el nombre exacto y DETENTE para que yo pegue
        el valor. Uno por uno: JUAN_ODOO_TOKEN, JUAN_WORKER_TOKEN, RESEND_API_KEY, TELEGRAM_BOT_TOKEN,
        BRIAN_TELEGRAM_SECRETO. Si alguno ya existe, no lo toques: avísame.
Paso 5. Cuando yo termine, pulsa «Deploy». No cambies ni borres nada más.
Paso 6. Dime qué nombres quedaron.
```

Si el paso 1 encuentra alguno de esos nombres en GitHub, **esa manda** (cada despliegue la sube y pisa la del panel):
avísale a Claude Code antes de seguir.

## Paso 6 — Claude Code despliega

Dile a la sesión de Claude Code «listo el paso 5». Despliega el arreglo del pago (Odoo lee las claves del paso 5 al
arrancar) y crea los Workers `sistemabk-chatbot` (Juan, con `URL_SITIO` = `https://babycaleb.com`) y
`sistemabk-puente-wa` (el puente). Te avisa cuando estén.

## Paso 7 — Bloque D: claves en `sistemabk-chatbot`

```text
Mismas reglas: solo escribes NOMBRES; los valores los pego yo.

Paso 1. Cloudflare › Workers & Pages › sistemabk-chatbot › Settings › Variables and Secrets.
Paso 2. Tipo «Text»: URL_PUBLICA con el valor https://sistemabk-chatbot.juanarrietabusiness.workers.dev
Paso 3. Tipo «Secret», nombre y DETENTE para que yo pegue el valor, uno por uno: JUAN_ODOO_TOKEN,
        JUAN_WORKER_TOKEN, META_AI_API_KEY, TELEGRAM_BOT_TOKEN_JUAN, TELEGRAM_WEBHOOK_SECRET_JUAN, WA_TOKEN.
Paso 4. Pulsa «Deploy». Dime qué nombres quedaron.
```

`JUAN_ODOO_TOKEN` y `JUAN_WORKER_TOKEN` llevan **el mismo valor** que en `sistemabk` (paso 5); si no, no se entienden.

## Paso 8 — Bloque E: Ajustes de Juan (la IA y su respaldo)

```text
Paso 1. Entra a https://babycaleb.com/odoo › Conversaciones › Conexiones › «Abrir Ajustes de Juan».
Paso 2. En «Inteligencia artificial», en «IA de la lista», deja la que decidió el dueño (no la cambies sin que te lo
        diga). En «Respaldo de la lista» elige «Meta: Muse Ember 1.1 en los dos». Revisa que ningún modelo diga
        «contributor» (si sale un aviso amarillo, avísame). «Tope de IA al mes»: no lo cambies.
Paso 3. Precios: NO escribas cifras de memoria. Pregúntame los de cada modelo (los de Meta salen de su página oficial
        de precios, docs/JUAN.md §8) y ponlos en «Precios de la IA», también en los grupos del respaldo.
Paso 4. Guarda. Pulsa «Probar conexión» y dime qué dice.
Paso 5. Vuelve a Conversaciones › Conexiones › «Actualizar». Dime qué sale en verde y qué en rojo.
Paso 6. Abre https://sistemabk-chatbot.juanarrietabusiness.workers.dev/salud y dime qué dice en
        «secretos_faltantes» y en «canales».
```

Los precios los decide el dueño con la página oficial de cada proveedor: `docs/JUAN.md` §8. Si cambias un modelo sin
cargar su precio, ese precio vuelve a 0 (sin precio) y `/salud` lo avisa.

## Paso 9 — Telegram de Juan (tú)

Esto lo haces tú en el navegador, porque la dirección lleva el token. Cambia lo que está entre `< >`:

```text
https://api.telegram.org/bot<TELEGRAM_BOT_TOKEN_JUAN>/setWebhook?url=https://sistemabk-chatbot.juanarrietabusiness.workers.dev/webhooks/telegram&secret_token=<TELEGRAM_WEBHOOK_SECRET_JUAN>&allowed_updates=%5B%22message%22%2C%22message_reaction%22%5D
```

Tiene que contestar `{"ok":true,"result":true,...}`. Después, en el bot de Juan: `/miid` te da **tu número de chat**
(anótalo: no es una clave, pero es personal). Ponlo en *Ajustes de Juan* › «Chats de Telegram con permiso» y escríbele
«Hola»: a los ~15 segundos contesta.

## Paso 10 — Bloques F y F2: Telegram del administrador (Brian)

```text
Paso 1. https://babycaleb.com/odoo › Brian › Telegram › «Registrar webhook». Dime qué contesta (el @ del bot o el
        error). Si dice «Falta TELEGRAM_BOT_TOKEN», detente: Odoo todavía no tomó la clave.
Paso 2. Pulsa «Vincular mi Telegram» y DETENTE: el código de 6 números lo uso yo en mi Telegram.
```

Tú, en el bot de Brian: `/vincular 123456` (el código que salió; vence en 10 minutos). Brian contesta «Listo…». Después,
con tu número de chat del paso 9:

```text
Paso 1. https://babycaleb.com/odoo?debug=1 › Ajustes › Técnico › Parámetros del sistema › Nuevo: clave
        dcasa_brian.telegram_chats, valor <MI NÚMERO DE CHAT>. Guarda.
Paso 2. Cloudflare › Workers & Pages › sistemabk › Settings › Variables and Secrets › tipo «Text»:
        DCASA_ALERTA_TELEGRAM_CHAT = <MI NÚMERO DE CHAT>. Deploy.
Paso 3. Cloudflare › Workers & Pages › sistemabk-chatbot › Settings › Variables and Secrets › tipo «Text»:
        ALERTA_TELEGRAM_CHAT_ID = <MI NÚMERO DE CHAT>. Deploy.
```

Con la lista puesta, Brian solo atiende a ese chat. Lo que te llega por ahí: inicios de sesión del equipo, alertas de
disco y memoria, caídas, y los botones Permitir / Rechazar de lo que Brian necesita aprobar (`docs/BRIAN.md`).

## Paso 11 — Bloque G: WhatsApp por QR

**Antes:** si el número del negocio está vinculado a otro sistema con bot (el CRM viejo), apaga ese bot primero; si no,
contestarían dos. Y recuerda que el QR es un camino no oficial: WhatsApp puede bloquear el número (`docs/JUAN_PUENTE.md`).

```text
Mismas reglas: solo escribes NOMBRES; los valores los pego yo.

Paso 1. Cloudflare › Workers & Pages › sistemabk-puente-wa › Settings › Variables and Secrets.
Paso 2. Tipo «Secret», nombre y DETENTE para que yo pegue el valor: WA_TOKEN (el mismo de Juan), WA_SESION_CLAVE,
        TELEGRAM_BOT_TOKEN_JUAN.
Paso 3. Tipo «Text»: ALERTA_TELEGRAM_CHAT = <MI NÚMERO DE CHAT>.
Paso 4. Deploy. Espera 2 minutos.
Paso 5. https://babycaleb.com/odoo › Conversaciones › Conexiones › «Actualizar». Dime qué dice del WhatsApp (QR).
```

Tú, con el teléfono del negocio: WhatsApp › Ajustes › **Dispositivos vinculados** › **Vincular un dispositivo** y
escanea el código de Conexiones mientras la cuenta atrás no llegue a cero (cada código dura 60 s el primero y 20 s los siguientes; sale otro solo). La prueba que
cuenta: desde **otro** teléfono escríbele al número y pídele una foto de un producto.

## Paso 12 — Bloque H: encender el correo del comprobante

Cuando Resend diga **Verified** (paso 3):

```text
Paso 1. https://babycaleb.com/odoo › Ventas › Configuración › Ajustes: dime si «Factura automática» está
        marcada. No la cambies.
Paso 2. Ventas › Configuración › Correo a clientes: Remitente ventas@babycaleb.com; Nombre Baby Caleb Panamá;
        Las respuestas llegan a clientes@babycaleb.com. Guarda. Dime qué dice «Estado».
Paso 3. Pulsa «Enviar correo de prueba» y dime qué contesta.
Paso 4. DETENTE: yo reviso que me llegó bien y te digo si encendemos.
Paso 5. (Cuando te diga) marca «Enviar correos a clientes» con «Mandar la factura al registrar un pago»
        marcada, y guarda.
```

Desde ahí, cada pedido pagado en la web (tarjeta o Yappy) queda como venta, con su comprobante pagado, y a la clienta
le llega **un solo correo** con su comprobante de pago. La entrega sale sola solo si lleva un producto (un servicio no
pasa por la bodega).
