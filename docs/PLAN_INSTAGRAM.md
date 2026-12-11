# Plan: Instagram (DMs) en Baby Caleb, por «inicio de sesión de Instagram»

> Guardado el 2026-12-11, **sin aplicar**. Se implementa solo cuando el dueño diga «implementa el plan de Instagram».
> Auditoría hecha en modo lectura ese día; números de línea de esa fecha (versión en producción `0c613cf`).

## Decisiones del dueño (no se discuten)

- Se lleva **solo** la vía «Instagram API con inicio de sesión de Instagram». La vía de la Página de Facebook **no**
  (traería duplicados y Meta no entrega DMs de clientas sin acceso avanzado). Messenger tampoco.
- App de Meta: «Baby Cale CRM» (ID 2099638607582456), portafolio de Baby Caleb. Se **reutiliza**; no se crea otra.
  Sección: Casos de uso › Instagram › «Configuración de la API con el inicio de sesión de Instagram» (tiene su propio ID
  y su propia clave secreta de Instagram, distintos de los de Facebook). Cuenta @babycalebpanama (evaluadora aceptada).
- **Prohibido:** crear otra app, cambiar el modo de la app, quitar el rol de evaluador, tocar «Configuración de la API de
  Messenger» o su webhook (sigue al CRM viejo, pausado). El único cambio en Meta lo hace el dueño: la URL del webhook de
  la sección de inicio de sesión de Instagram.
- Token: el dueño genera uno **nuevo** con «Generar token» en esa sección. Las llaves nunca pasan por el chat.
- Referencia que funciona: el CRM viejo (`juancitoads-bot`) envía a `graph.instagram.com/v26.0/<user_id>/messages`;
  con `me` Meta da «not the thread owner» (subcódigo 2534037). Nunca `messaging_type`.

## Lo que ya está (no se toca)

Ruta `/webhooks/instagram` desplegada y pública (GET 403 «falta INSTAGRAM_APP_SECRET», POST sin firma 401: esperado).
Verificación GET (`juan/src/canales/metaComun.ts:120`), firma con la clave de Instagram en tiempo constante
(`instagramLogin.ts:216`, `seguridad.ts:44`), lectura `object=instagram` (`instagramLogin.ts:228`,
`metaComun.ts:69-117`), repetidos por `mid` (`metaComun.ts:107`, `motor/conversacion.ts:717`), guarda y luego 200
(`rutas.ts:170`, `:197-240`), eco = vendedora y Caleb se calla (`conversacion.ts:722`, `:868`), notas de voz
transcritas, imágenes al lector de comprobantes, trozos de 1000 bytes con pausa (`instagramLogin.ts:60`,
`metaComun.ts:380`), errores en «Por qué no salió» (`dcasa_conversaciones/models/mensaje.py:154`), ventana de 24 h
(`conversacion.ts:2863`), renovación de la llave por cron (`instagramLlave.ts:162`, `:253`; cron `wrangler.jsonc:43`)
con avisos en `/salud` y Telegram, `user_id` por `/me` (`instagramLlave.ts:308`). Con las llaves de Instagram puestas,
lo de Instagram que llegue por la Página se ignora (`meta.ts:170`). No hay nada que instalar (tablas, cron y canal en
Odoo ya existen).

## Fase A — solo Caleb (Worker `sistemabk-chatbot`; despliegue corto, ~1 h en total)

**A1. Enviar a `<user_id>` y nunca a `me` (bloqueante).**
- `instagramLlave.ts:296-330` (`descubrirCuenta`): guardar el `user_id` aparte en `CuentaInstagram` (campo nuevo
  `userId`); hoy `ids` mezcla `user_id` e `id` (`:312`) y el orden no garantiza cuál es cuál.
- `metaComun.ts`: la puerta recibe una función nueva `cuenta(env) → "me" | "<user_id>" | null`. La página devuelve
  `"me"` (sin cambios para Messenger); la de Instagram devuelve el `user_id` guardado, y si no lo sabe pregunta `/me`
  antes de enviar. Si Meta no lo da: **no** envía por `me`; el error queda legible («no sé el número de la cuenta de
  Instagram: Meta no contestó /me») y llega a «Por qué no salió».
- Cambiar las cuatro rutas: `:183` (`me/messages`, también `typing_on` de `:464`), `:262` (`me/message_attachments`),
  `:434` (`me/conversations`), `:475` (respuesta privada a comentarios).
- Si Meta contesta el subcódigo 2534037, el motivo dice «Meta: no es el dueño del hilo (2534037)».

**A2. Firma estricta, igual que el CRM viejo.** En `instagramLogin.ts:216-221` quitar el respaldo con
`META_APP_SECRET` y contestar **403** (no 401) con firma mala o ausente.

**A3. `standby`.** En `instagramLogin.ts` (`recibir`): si llegan `entry[].standby`, nunca contestar; anotarlo como los
avisos ajenos (`anotarAjenos`) y que `/salud › canales › instagram › problemas` diga «otra app es la receptora
principal de N mensajes; Caleb no puede contestarlos».

**A4. Pruebas** (`juan/test/`):
- Cambiar las que hoy exigen `me/messages`: `canales/instagramLogin.test.ts:265` y el simulador de
  `instagram-login-punta-a-punta.test.ts:73`; las de la firma con la clave de Facebook (`instagramLogin.test.ts:141`,
  `instagramLogin-revision.test.ts:263`) pasan a exigir 403.
- Nuevas: envío de texto, foto, PDF, «escribiendo», nombre y respuesta privada a `<user_id>/…`; sin `user_id` pregunta
  `/me` antes; si `/me` falla no envía y deja el motivo; el 2534037 sale legible; un `mid` repetido por esta vía no se
  contesta dos veces; `standby` no se contesta y sale en `/salud`; Messenger sigue con `me`.
- Correr: `cd juan && npm test && npm run typecheck`.

**A5. Despliegue corto.**
1. Commit en `claude/nifty-keller-k8rcmz` y push.
2. Actions › CI › Run workflow con `desplegar_en = solo-juan-staging`; revisar
   `https://sistemabk-chatbot-staging.juanarrietabusiness.workers.dev/salud` (versión nueva).
3. `main` por avance rápido (fast-forward) al commit; Actions › Desplegar Juan › `production`, `dry_run` apagado.
4. Revisar `https://sistemabk-chatbot.juanarrietabusiness.workers.dev/salud`: versión nueva, `ok` igual que antes.
   No se reinicia Odoo ni el WhatsApp.

## Fase B — herramientas de Brian (MCP) (toca Odoo; despliegue largo, aparte)

**B1. `estado_de_instagram`** (lectura, Gerencia o administrador), en `dcasa_conversaciones` junto a
`estado_del_whatsapp` (`models/herramientas_conversaciones.py:481`). Dice: si está conectado y por qué puerta, qué
falta, la cuenta (@…), cuándo vence la llave, días que le quedan, si se renovó, la suscripción, los problemas
(incluido `standby`), y de Odoo el último mensaje recibido y el último enviado por Instagram y el último «Por qué no
salió». Nunca muestra una llave. Revisar si `GET /odoo/salud` del Worker ya pasa el detalle de `canales.instagram`
(`panel_juan.py:540-627`); si no, añadirlo en el Worker (sin llaves) en este mismo cambio.

**B2. Encender o apagar el canal Instagram** (por ejemplo `cambiar_canal_instagram`), nivel **sensible**: queda por
confirmar en Telegram o el panel. Escribe `canal_instagram` de los Ajustes de Juan (`models/ajustes.py:238`, ya con
historial). Al encender, avisar si `/salud` dice que faltan llaves.

**B3. Requisitos del repositorio:** descripción de cada herramienta de 260 letras o menos; ejemplos; pruebas
`post_install`; si se abre un método al RPC, sumarlo a `LISTA_BLANCA` de `dcasa_base/tests/test_superficie_rpc.py`
con su motivo; anotar las dos herramientas en `docs/HERRAMIENTAS_BABY_CALEB.md`.

**B4. Despliegue largo:** CI completo con staging; `main` por avance rápido; Desplegar (Odoo) con `respaldo_previo`;
Desplegar Juan si B1 cambió el Worker; revisar `/dcasa/salud` y el `/salud` de Caleb.

## Fase C — pasos del dueño (después de la Fase A)

1. En la sección de inicio de sesión de Instagram de la app: «Generar token» (empieza por `IG`).
2. Cloudflare (cuenta Juanarrietabusiness) › Workers & Pages › `sistemabk-chatbot` › Settings › Variables and Secrets
   › Add, tipo **Secret**, en este orden:
   - `INSTAGRAM_APP_SECRET` = la clave secreta de la app de **Instagram** (no la de Facebook).
   - `INSTAGRAM_TOKEN` = el token `IG…`.
   - `META_VERIFY_TOKEN` = una palabra inventada (la misma que se escribe en Meta).
   - **No** guardar `META_PAGE_TOKEN` ni `META_APP_SECRET` (dejan la vía de la Página apagada).
3. Revisar `https://sistemabk-chatbot.juanarrietabusiness.workers.dev/salud` › `canales › instagram`:
   `"puerta": "inicio_sesion_instagram"` y `"faltan": []`.
4. Odoo › Conversaciones › Configuración › Ajustes de Juan › «Dónde contesta» › **Instagram** encendido; Messenger
   apagado. **Antes del webhook**: con el canal apagado, los mensajes se descartan (`rutas.ts:206-209`).
5. Meta, misma sección › Webhooks: URL
   `https://sistemabk-chatbot.juanarrietabusiness.workers.dev/webhooks/instagram`, verify token = `META_VERIFY_TOKEN`,
   «Verificar y guardar», `messages` suscrito («comments» puede quedar: Caleb los ignora mientras Comentarios esté
   apagado en Ajustes).
6. Prueba: desde una cuenta **sin ningún papel** en la app, un DM a @babycalebpanama → Caleb contesta en segundos y la
   conversación sale en Odoo › Conversaciones (canal Instagram). Contestar a mano desde la app → sale como vendedora y
   Caleb se calla. Si no pasa nada: Cloudflare › `sistemabk-chatbot` › Logs › `POST /webhooks/instagram` (ninguno =
   Meta no manda; 403 = clave equivocada; 200 sin nada en Odoo = canal apagado o «otra cuenta» en `/salud`; llega pero
   no contesta = «Por qué no salió» en Odoo).
7. **Vuelta atrás:** poner otra vez la URL del CRM viejo en el mismo lugar de Meta.

## Al terminar

Bitácora en `docs/BABY_CALEB.md` (Estado), lo aprendido en `docs/CONTEXTO_AGENTICO.md` y quitar este plan de
«Pendiente».
