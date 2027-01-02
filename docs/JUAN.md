# Juan — el bot multicanal de D'CASA («el equipo de D'CASA»)

Contrato de construcción de la **Fase 1** (decisiones de la dueña en
`docs/auditoria/ronda7/crm-whatsapp.md`, sección «Decisiones»; opción **C**, sección 3.4).
Quien construya una pieza cumple este contrato; si algo no encaja, lo dice en su informe y **no**
cambia las otras piezas.

Puesto al día el 2026-11-06. Este documento tiene dos partes: **el contrato** (esta) y **cómo funciona el Worker por
dentro** ([Parte 2](#parte-2--cómo-funciona-el-worker-por-dentro), antes `JUAN_WORKER.md`). Los canales y cómo se
conecta cada uno: [JUAN_CANALES.md](JUAN_CANALES.md). Lo que ve el equipo en Odoo: [JUAN_ODOO.md](JUAN_ODOO.md).

## Qué es

Un asistente que atiende a los **clientes** por mensajería (hacia afuera; Brian atiende al equipo,
hacia adentro). Contesta 24/7, consulta el catálogo real, explica Socios con las cifras reales,
crea la oportunidad en Odoo y pasa la conversación a una vendedora cuando hace falta.

- **Nombre público:** «Juan de D'CASA» (decisión de la dueña, 2026-10-10): se presenta como una persona
  de la tienda, **sin anunciarse como asistente ni como bot** («Hola, soy Juan de D'CASA.»). El límite
  que NO cambia: **nunca afirma ser humano** ni dice «no soy un bot»; si alguien pregunta de verdad si
  habla con una persona o con un robot, dice la verdad («Soy Juan, el asistente virtual de D'CASA…») y
  ofrece pasarlo a una vendedora. Escribir *persona* / *vendedora* sigue pasando a una vendedora siempre.
- **Canales (multicanal):** WhatsApp por la **API oficial de Meta** (el canal principal desde el 2026-11-02, con el
  número de la tienda), Telegram (canal de **pruebas** y avisos a vendedoras) y Messenger e Instagram (código listo,
  sin conectar). El contrato original elegía WhatsApp por **QR** (el puente `puente-wa/`): está construido y probado,
  pero nunca se desplegó. Estado de cada canal: [JUAN_CANALES.md](JUAN_CANALES.md). El motor es agnóstico del canal:
  agregar uno es escribir un adaptador (Parte 2, §3).
- **Voz:** la de `CLAUDE.md` (reglas de marca): tuteo, «el pana que sabe de casas», nada de
  «remate» ni «¡¡CORRE!!», sin emojis ni signos exagerados, precio siempre «+ ITBMS».

## Piezas y dueños (rutas que cada agente puede tocar)

| Pieza | Ruta | Qué es |
|---|---|---|
| **Worker `juan`** | `juan/` | Motor: recibe mensajes de los canales, junta ráfagas, corre el bucle de IA con herramientas, contesta, hace seguimiento. TypeScript, Cloudflare Worker + Durable Objects (**almacenamiento SQLite del propio Durable Object**, sin D1, sin Vectorize, sin Workers AI obligatorios). |
| **Bandeja y API en Odoo** | `addons/dcasa_conversaciones/`, y en `edge/` solo el punto de entrada para el service binding | La verdad: conversaciones, mensajes, ficha del cliente, oportunidades, ajustes, herramientas del bot, seguimiento (quién y cuándo). |
| **Puente QR** | `puente-wa/` | Worker + Container (Baileys) que sostiene la sesión de WhatsApp 24/7, recibe y envía texto, imágenes y documentos. **No desplegado** (ver [JUAN_CANALES.md](JUAN_CANALES.md)). |

Cada pieza trae su workflow propio y **manual** (`workflow_dispatch`) para desplegarse. `dcasa-juan` está desplegado
en staging y producción (en producción desde octubre de 2026; el último, Desplegar Juan 4 del 2026-11-03); el puente
nunca se desplegó.

## Quién sabe qué (una sola verdad)

- **Odoo** guarda el historial permanente, la ficha del cliente (celular = llave), las oportunidades,
  el catálogo y las reglas de Socios, **y decide** quién necesita seguimiento y cuándo.
- **El Worker `juan`** guarda solo memoria de trabajo (últimos mensajes, ráfaga de 7 s, anti-spam,
  gasto de IA del mes). Decide **qué decir** y lo envía.
- Cifras de Socios: solo de `addons/dcasa_socios/data/puntos.json`, vía herramienta. Precios y
  existencias: solo del catálogo (herramienta). **Nunca** de la memoria del modelo.

## Contrato Worker `juan` ↔ Odoo

Transporte: el Worker `juan` llama al Worker `dcasa` por **service binding** (`DCASA`); el
Worker `dcasa` reenvía a Odoo. Las rutas `/dcasa/juan/**` quedan **bloqueadas desde internet**
(igual que el feed: `edge/src/routing.ts`) y solo entran por ese punto de entrada. Todas llevan
`Authorization: Bearer <JUAN_ODOO_TOKEN>` (comparación en tiempo constante; sin token configurado
en Odoo, todas responden 503). Cuerpos y respuestas JSON UTF-8. Errores: `{ok:false, error:"texto"}`
con el código HTTP correcto. Todas son **idempotentes** donde se indica.

Identidad de una conversación: `canal` ∈ `whatsapp_qr | whatsapp_cloud | telegram | messenger |
instagram` y `id_externo` (celular E.164 sin `+` en WhatsApp, `chat_id` en Telegram, PSID/IGSID en
Meta). El par es único.

### Worker → Odoo

1. `POST /dcasa/juan/v1/mensaje` — **registrar un mensaje** (idempotente por `id_mensaje`).
   ```json
   {"canal":"whatsapp_qr","id_externo":"50760261919","nombre":"Karen","celular":"50760261919",
    "id_mensaje":"wamid...","direccion":"entrante","autor":"cliente",
    "texto":"Hola, ¿tienen camas queen?","adjuntos":[{"tipo":"imagen","url":"https://...","nombre":"x.jpg","mime":"image/jpeg"}],
    "ts":"2026-10-09T14:03:00Z"}
   ```
   `direccion` ∈ `entrante|saliente`; `autor` ∈ `cliente|bot|vendedora`; `adjuntos` opcional
   (`tipo` ∈ `imagen|audio|documento|video`). `toma` opcional (2026-12-02, solo `autor:"vendedora"`): `false` cuando el
   mensaje del teléfono **no** toma la conversación (ver «Mensajes del teléfono» abajo); queda en la historia, pero ni
   pausa al bot ni cancela su seguimiento. Sin `toma` (un Juan viejo, una persona que contesta), toma como siempre. Respuesta:
   `{"ok":true,"conversacion_id":12,"partner_id":55,"estado":"bot","bot_activo":true,"pausada_hasta":null,"dentro_de_horario":true}`.
   Crea la conversación y la ficha del cliente si no existen (celular como llave; nunca duplica).
   Un comprobante de pago o documento de identidad entra como adjunto con `sensible:true` en la
   respuesta de la herramienta de adjuntos, **no se le muestra a la IA** (ver «Reglas»).
2. `GET /dcasa/juan/v1/estado?canal=&id_externo=` — `{bot_activo, estado, pausada_hasta, dentro_de_horario}`.
   El Worker lo consulta **justo antes de enviar** cada respuesta del bot: si una vendedora tomó la
   conversación, no envía.
3. `GET /dcasa/juan/v1/config` — configuración editable por la dueña en Odoo:
   (La forma exacta y verificada está en «Contrato verificado», al final; `dias`: 0 = domingo.)
   `{nombre_publico, bot_activo_global, canales_activos:{...}, horario:{inicio:"08:00",fin:"17:00",dias:[0..6],zona:"America/Panama",fin_domingo?:"17:00"},
    seguimiento:{primero_horas:5,segundo_dias:5,solo_horario_laboral:true,maximo:2},
    presupuesto_ia_mensual_usd:30, modelo_rapido:"claude-haiku-4-5", modelo_inteligente:"claude-sonnet-5-5",
    mensaje_bienvenida, texto_privacidad_corto, palabras_prohibidas:[...], pausa_por_defecto_minutos:120}`.
   El Worker lo guarda en caché 60 s.
4. `GET /dcasa/juan/v1/herramientas` — **definición de las herramientas** (nombre, descripción,
   esquema JSON de parámetros). Fuente única en Odoo; el Worker las pasa al modelo tal cual.
5. `POST /dcasa/juan/v1/herramienta` — **ejecutar una herramienta**:
   `{"nombre":"buscar_productos","argumentos":{...},"conversacion_id":12}` →
   `{"ok":true,"resultado":{...}}`. Se ejecuta como el usuario técnico `juan` (grupo propio, sin
   los grupos internos), registrado en `brian.accion`. Herramientas (todas de **vista pública**):
   - `buscar_productos(consulta, categoria?, limite?)` → nombre, código, precio, `mas_itbms:true`,
     disponibilidad en etiqueta (`disponible|pocas|agotado`, **nunca** el número; la misma regla y el mismo cálculo
     que la ficha de la tienda: `dcasa_base/disponibilidad.py` y `product.template._dcasa_disponibilidad`), medidas,
     combo, URL, foto, solo **publicados**.
   - `ver_producto(codigo)` → lo anterior más descripción, variantes, galería. De un combo, sus partes; de una parte
     (el pañal, las toallitas), los combos que la llevan (ver «Los combos de Odoo en Caleb»).
   - `listar_categorias()`.
   - `reglas_socios()` → cifras de `puntos.json` ya redactadas en lenguaje de cliente.
   - `horario_y_tienda()` → dirección real, horario de atención, WhatsApp, cómo llegar, fecha y
     hora de Panamá.
   - `saldo_puntos(celular, pin)` → solo si el celular es el de la conversación y el PIN es válido
     (candado del programa: 5 fallos → 15 min). Sin movimientos con motivos.
   - `crear_oportunidad(resumen, interes, presupuesto?, zona?, cuando?)` → `crm.lead` ligado al cliente y a la
     conversación (no duplica uno abierto reciente). `zona` (distrito o corregimiento, nunca la dirección exacta) y
     `cuando` («para cuándo lo quiere», con sus palabras) **solo si el cliente los dijo**: llenan lo que esté vacío y
     nunca pisan lo que ya escribió una persona (si difiere, queda una nota). Texto plano de una línea, hasta 80
     letras. Es **idempotente**: se puede volver a llamar cuando el cliente da un dato nuevo. `cotizar` también
     crea o reutiliza la oportunidad y la liga a la cotización ([JUAN_ODOO.md › El CRM se ajusta solo](JUAN_ODOO.md#el-crm-se-ajusta-solo)).
   - `anotar_conversacion(nota)` → nota interna en el chatter del cliente.
   - `pasar_a_vendedora(motivo, urgencia?)` → pausa al bot, actividad para la vendedora, aviso
     por Telegram/Odoo. Devuelve el texto que el bot debe decir según el horario.
   **No existen** herramientas que escriban puntos, precios, stock, facturas, pagos ni lean datos
   de otros clientes (lista negra en `docs/auditoria/ronda7/crm-whatsapp.md` §3.1).
6. `POST /dcasa/juan/v1/seguimiento/hecho` — el Worker confirma que envió (o descartó) un
   seguimiento: `{conversacion_id, numero:1|2, resultado:"enviado|descartado", motivo?, otro_dia?}`. `otro_dia` (con
   «descartado»): dijo que compra otro día, `AAAA-MM-DD` o vacío si no dijo cuál; Odoo lo anota y ese día vuelve a pedirlo.
7. `POST /dcasa/juan/v1/escribiendo` — el asistente empezó (`activo:true`) o terminó (`activo:false`) de preparar una
   respuesta: `{canal, id_externo, activo}`. Odoo solo lo reparte por el bus a las pantallas abiertas (ids, nunca texto) y no
   escribe nada. El Worker manda una señal al empezar el turno y otra al terminar, sin reintentos y sin que su fallo frene
   la respuesta; si el «terminó» no llega, la pantalla lo olvida sola al minuto o cuando llega la respuesta.
8. `POST /dcasa/juan/v1/foto-perfil` — la foto de perfil de quien escribe (base64, hasta 300 KB, JPEG/PNG/WebP): `{canal,
   id_externo, mime, base64}` → `{ok, guardada}`. El Worker la pide al canal a lo más una vez por semana por conversación, solo si
   `guardar_foto_perfil` (en `GET /config`) es `true`, y NUNCA la manda a la IA. Odoo la reduce y la guarda en la conversación.

### Odoo → Worker `juan`

`Authorization: Bearer <JUAN_WORKER_TOKEN>`; URL base en el ajuste `dcasa_conversaciones.juan_url`.

1. `POST /odoo/enviar` — **una vendedora escribe desde Odoo** y sale por el canal:
   `{canal,id_externo,texto?,adjuntos?:[{tipo,url,nombre,mime}],autor:"vendedora",id_envio?}` → `{ok, id_mensaje, repetido?}`.
   Lo envía sin pasar por la IA ni por la ráfaga; respeta el ritmo del canal. **`id_envio` evita los mensajes duplicados**
   (ver «Envío sin duplicados»). Con `autor:"bot"` (2026-11-25, `docs/UBICACION.md`) es Odoo **a nombre del asistente** (la
   zona y el precio del envío cuando la clienta confirma su punto con el enlace de un solo uso): no calla al bot y queda en
   la historia como del asistente. Cualquier otro valor, o ninguno, es una vendedora.
2. `POST /odoo/estado` — **tomar o devolver** la conversación:
   `{canal,id_externo,estado:"humano|bot",pausada_hasta?}`. El Worker cancela cualquier respuesta
   del bot en curso al pasar a `humano`.
3. `POST /odoo/seguimiento` — Odoo pide enviar el seguimiento n.º 1 o 2 a una conversación:
   `{conversacion_id,canal,id_externo,numero,contexto:{interes,ultimo_mensaje_ts,otro_dia?}}`
   (`otro_dia: true` = es el del día que dijo la clienta). El Worker
   redacta (con el motor, en la voz de la marca, corto, sin presión) y envía; luego llama a
   `seguimiento/hecho`.
4. `GET /odoo/salud` — `{ok, version, canales:{...}, gasto_ia_mes_usd, tope_usd}`.
5. Para la pantalla de Odoo (`dcasa_conversaciones`; ver `docs/JUAN_ODOO.md`), todas con el mismo token y `Cache-Control: no-store`:
   * `POST /odoo/sugerir` — `{conversacion_id,canal,mensajes:[{autor:"cliente|asistente|vendedora",texto}],nombre?,interes?,etiquetas?}`
     → `{ok, texto, avisos, modelo}`: un **borrador** de respuesta. Solo herramientas de lectura; **no envía nada**. Contesta siempre
     antes de 42 s (Odoo espera 55); si no puede, `{ok: false, causa, error}` con `causa` = `tardo` · `no_disponible` · `vacio` ·
     `revision` · `sin_clave` (y `respaldo_sin_clave` si la IA de respaldo no tiene clave). Ver `docs/JUAN_ODOO.md`.
   * `POST /odoo/resumir` — `{conversacion_id,canal,mensajes:[{autor:"cliente|asistente|vendedora",texto}],nombre?,etiquetas?}`
     → `{ok, texto, avisos, modelo}`: de 3 a 6 viñetas de lo que pasó, para quien recibe la conversación. Solo mensajes que viajaron por el
     canal (**nunca notas internas**), tarjetas y cédulas tapadas, modelo económico, sin herramientas; una cifra de dinero que no esté en
     la conversación se quita. **No envía ni escribe nada.** El gasto cuenta para el tope del mes.
   * `POST /odoo/revisar` (2026-12-07, docs/AGENTES_IA.md) — `{texto, canal, precios_ok:[string], autor:"agente"|"persona"}`
     → `{ok:true, texto, quitado:[string], avisos:[string]}`: la **guardia de salida** de Juan (`analizar` + `quitarGraves`) sobre lo
     que un agente de IA le va a escribir a un cliente por el MCP. Quita cifras de dinero que no estén en `precios_ok` (los montos
     que calculó Odoo), promesas, que diga que es una persona (con `autor:"agente"`), enlaces de pago y cuentas que no sean los de
     Ajustes de Juan y las palabras prohibidas; arregla la forma. **No usa IA** (no gasta ni cuenta para el tope). Si no puede
     revisar: `{ok:false, causa:"no_se_pudo_revisar"}` (400 · 405 · 413 · 500). Odoo **falla cerrado**: si la guardia quitó algo o
     no contestó, no se envía nada (`juan/src/odoo-panel-revisar.ts`, `dcasa.juan.cliente.revisar_texto`).
   * `POST /odoo/embeber` — `{textos:[string]}` (1 a 8, ≤ 2000 letras) → `{ok, vectores:[[1024 números a 4 decimales]], dimensiones, modelo}`: la «huella de
     significado» que usa la búsqueda opcional en el conocimiento (`@cf/baai/bge-m3`). Sin binding `AI`: 503 `{ok:false, faltan:["AI"]}`. No envía ni escribe nada.
   * `GET /odoo/costos` — `{ok, mes, gasto_usd, turnos, tope_usd, por_modelo:[{modelo,usd,turnos,estimado}], modelos_sin_precio,
     cloudflare:[{concepto,usd,lecturas,estimado}]}`. `cloudflare` es lo que cobra Cloudflare (hoy, `cloudflare:lector-de-fotos`
     de «Busca con una foto»): **no** entra en `gasto_usd`, `turnos` ni `por_modelo` (ni en `gasto_ia_mes_usd` de `/odoo/salud`).
   * `POST /odoo/buscar-foto` — «Busca con una foto» de la tienda web (`addons/dcasa_buscar_foto`, `juan/src/odoo-panel-buscar-foto.ts`):
     `{mime: "image/jpeg"|"image/png"|"image/webp", base64, tope_mes_usd?}` (hasta 1,5 MB; los bytes tienen que ser de ese
     tipo; `tope_mes_usd` de 0 a 1000, 5 si no viene) → `{ok: true, lectura: {tipo, codigos, categoria, medida, parece_pago,
     parece_identidad} | null}`: **solo** el registro cerrado del lector de imágenes de §12b (el mismo, importado), nunca texto
     libre. Errores: 400/413 (formato o tamaño), 429 `causa: "tope_foto"` (lo de la foto en el mes llegó a `tope_mes_usd`: ni
     se lee), 429 `causa: "reserva"` (el gasto de Juan pasó del 80 % de su tope: lo que queda es para las conversaciones),
     503 `no_disponible` (sin `RECONOCER_IMAGENES=1` o sin el binding `AI`), 502 `no_disponible` (Workers AI falló), 504
     `tardo` (contesta siempre antes de 12 s; Odoo espera 15). La foto **no se guarda** (ni en un Durable Object, ni en un
     registro); solo se anota el gasto (tokens y dólares) en `Global` como `cloudflare:lector-de-fotos`, **aparte** del de
     Juan (ver «Gasto de IA»).
   * `GET /odoo/qr` — `{ok, estado, qr?, edad_s?}`; `qr` es un data URL PNG. Nunca se imprime en logs.
   * `POST /odoo/reiniciar` y `POST /odoo/desvincular` — acciones sobre el puente de WhatsApp (Odoo siempre pide confirmación).
   * `GET /odoo/whatsapp-apartados` — los mensajes de clientes que el puente **apartó** tras fallar 5 veces (puente
     `GET /api/apartados`): `{ok, total, apartados:[{id, llego_hace_min, apartado_hace_min, intentos, vencido}]}`, campo por
     campo; nunca el mensaje ni el número.
   * `POST /odoo/reintentar-apartados` — los devuelve a la fila del puente (`POST /api/apartados/reintentar`) para que Juan
     los reciba en orden en la próxima vuelta: `{ok, devueltos, vencidos, sin_lugar, quedan_apartados, pendientes, mensaje}`.
     Idempotente. Un mensaje que llega a Juan más de 2 h después de escrito se guarda sin contestarlo solo
     (`MENSAJE_VENCIDO_MS`). Odoo: botón «Reintentar los mensajes apartados» en Conexiones y Brian/MCP
     `reintentar_mensajes_apartados` (2026-12-10).

### Lo que se reforzó con la auditoría de la ronda 8 (`docs/auditoria/ronda8/crm-juan-brian.md`)

- **El historial del modelo termina con el cliente.** Si el cliente escribe mientras el bot piensa, la respuesta del bot a la primera
  pregunta se guarda después de la segunda; al armar el siguiente turno esa respuesta se coloca antes de lo que se contesta ahora.
- **La respuesta lista nunca se pierde en silencio.** Si el canal no la deja salir: se reintenta el turno (1 min, 5 min) y, si ya salió una
  parte o se acaban los reintentos, `pasar_a_vendedora` con el motivo (la parte enviada no se repite).
- **Un mensaje del cliente llega al modelo con un tope de 2 000 letras** (el original queda entero en Odoo).
- **PIN de Socios** (`pin`, `clave`, `contraseña` + 4 a 8 cifras): se tapa en lo que viaja a Odoo y se borra del historial local después del turno.
- **`crear_oportunidad`**: la `zona` y el `cuando` solo se anotan si el cliente los dijo (todas sus palabras con peso están en lo que escribió).
- **La guardia de fugas** no confunde la palabra «cotizar» con la herramienta: los nombres de una sola palabra cuentan solo escritos como
  llamada `cotizar(` o entre comillas; los que llevan guion bajo (`buscar_productos`) siempre.
- **Telegram no es un canal abierto** (canal de pruebas del equipo): Juan solo atiende a los chats de la lista de *Ajustes de Juan ›
  Chats de Telegram con permiso* y a quienes vincularon su Telegram con Brian (`/config` → `telegram_chats`). Cualquier otro chat se
  ignora **antes** de descargar nada, transcribir, leer una imagen o llamar a la IA. Para agregar a alguien: que le escriba `/miid` al
  bot de Juan (responde con su número) y pegarlo en la lista. Si la lista no se pudo leer (Odoo dormido y sin copia reciente) el
  webhook contesta 503 y Telegram reintenta: no se pierde el mensaje de un chat que quizá sí está permitido. WhatsApp y los demás
  canales no se tocan. La migración `19.0.1.2.0` arranca la lista con los chats que ya habían hablado con Juan.
  **Interruptor de la dueña:** *Ajustes de Juan › Telegram abierto a cualquiera* (apagado de fábrica; `telegram_abierto` en `/config`,
  solo un `true` de verdad lo enciende). Encendido, la lista no se mira. Cuidado: si alguien abusa, el límite del proveedor de IA se
  agota y Juan deja de contestar a los clientes reales.
- Lo que escribe el cliente no puede imitar las marcas de confianza del historial (`[Vendedora]`, `[El cliente …]`).

**Lo que quedaba del issue #24** (aprobado por la dueña el 2026-11-07):

- **El eco de Messenger e Instagram no calla al bot.** Meta devuelve por el webhook lo que manda la Página (`is_echo`), a veces
  antes de que la Send API conteste o entre una burbuja y otra. `emitir` anota lo que va a salir (textos y cuántas fotos o
  documentos, en `kv` `vuelo:*`) **antes** de enviar y lo suelta al terminar (vence solo a los 5 min si el objeto se reinicia).
  Un eco con texto se reconoce por el texto (sin la negrita de WhatsApp, que Meta devuelve sin asteriscos); uno sin texto gasta
  el lugar de una foto o un documento de su tipo. Una vendedora que escribe de verdad desde la bandeja de Meta sí calla al bot.
- **Una nota de voz que pide una persona vale como escrita**: «quiero hablar con alguien» o «ya no me escriban» dichos en audio
  activan `pideUnaPersona` / `sin_seguimiento` (se mira lo escrito y cada transcripción).
- **Transcribir y leer imágenes, después del anti-spam y del tope diario**: no se gasta IA con la conversación en descanso, con
  un mensaje repetido ni pasado el tope diario (el archivo igual se guarda y se anota para una vendedora). Las notas de voz **no
  tienen tope propio** (la dueña, 2026-11-07: «le agrada que pueda responder notas de voz»; el tope de 20 al día que entró
  con el issue #24 se quitó): las frena solo lo mismo que a cualquier mensaje. Las imágenes sí: 10 por persona al día. Las
  fotos que manda una vendedora desde su teléfono (`propio`) no gastan el tope del cliente. Con la
  conversación en descanso por spam, una nota de voz que pide una persona no se entiende: hay que escribir *persona* (el texto
  del tope diario ya lo dice).
- **La segunda pasada del turno conserva la primera.** Si el modelo gastó sus pasos sin escribir, la pasada sin herramientas
  recibe lo que consultó como datos (`<lo_que_ya_consultaste>`); si la guardia rechazó el borrador, la pasada de corrección
  recibe su ronda de herramientas (llamadas y resultados, sin el borrador). Dentro de un turno, la misma escritura con los mismos
  argumentos va a Odoo una sola vez (la segunda recibe la misma respuesta), `pasar_a_vendedora` una sola vez sea cual sea el
  motivo, y a lo más 8 escrituras (`MAX_ESCRITURAS_POR_TURNO`). Un fallo pasajero no se recuerda: se puede intentar otra vez.
  De `pasar_a_vendedora` solo se recuerda **la que salió bien**: si Odoo la rechazó («Faltan datos: motivo»), la corregida
  llega (también si las dos vienen en el mismo paso). Una escritura rechazada con unos argumentos no frena la misma con otros.
- **El seguimiento no le gana al cliente.** Se reclama (`seg_curso:<clave>`) antes de redactar: un segundo pedido igual a la vez
  contesta `pospuesto` sin redactar ni enviar; el reclamo se suelta al terminar (vence a los 3 min si el objeto se reinicia). Y
  «el cliente ya volvió a escribir» / «no me escriban» se vuelven a mirar **justo antes de enviar**, junto con la tabla
  `seguimientos` (si la redacción tardó más que el reclamo, otro pedido pudo enviarlo). El reclamo lleva «hora:n»: un pedido
  viejo que termina tarde solo suelta el suyo, nunca el del pedido que lo reemplazó.
- Los registros del Worker no repiten claves ni tokens (`limpiarError` en `alFallarLaIA`, `motivoDeEnvio` en el envío fallido) y
  `{{LECCIONES}}` se reemplaza con una función (un `$&` o `$'` en una lección ya no mete pedazos del prompt).

### La guardia de Caleb, segunda vuelta (2026-12-17, plan aprobado por el dueño)

Casos reales que la motivaron (conversaciones 396, 402, 420, 423, 424, 154, 125 y 415). Pruebas en
`juan/test/dcasa/guardia-caleb-piezas.test.ts`.

* **Conocimiento siempre a la vista:** las reglas de venta marcadas «Siempre a la vista» en Odoo llegan en
  `/config.conocimiento_fijo` y van fijas en el prompt (sin que el modelo las busque). Así una promoción como la de Dany Baby
  no se confunde con el nombre de la clienta.
* **Memoria del catálogo (72 h):** la guardia de salida compara precio, talla y «caja de N» con lo que dijeron las
  herramientas en las últimas 72 h; un mensaje viejo del bot ya no respalda un precio. Lo que no cuadra se frena y se rehace.
* **Las tallas de hoy (2026-12-17, conversaciones 428, 439, 442, 443, 444 y 448; el dueño: «Haz las dos»):** antes de cada
  respuesta el turno pide `tallas_de_hoy` (todas las tallas de la tienda con su etiqueta; caché de 60 s de la conversación) si
  Odoo la tiene. Va debajo de lo que el modelo consulte y encima de la memoria (`encimaDe` en `motor/catalogo.ts`); no se
  guarda en la memoria (el seguimiento hablaría de productos que nadie preguntó). Con eso: la nota `<tallas_agotadas>`, la
  nota del peso que dice cuál le serviría pero se agotó, y la guardia, que frena una talla agotada nombrada como opción
  aunque no diga «tenemos» (en una lista, «le recomiendo la L», «¿le sirve la RN?»); sola, sin el producto, si está agotada en
  todos los que la tienen. «Recién nacido» no cuenta como nombrar la RN (es la edad). Lo mismo en las respuestas sugeridas a
  las vendedoras (`odoo-panel-sugerir.ts`); el chat de la tienda en línea tiene la herramienta. En Odoo, `cotizar` no arma
  una talla agotada de un producto con tallas que no se vende sin existencias (`herramientas_juan_tallas.py`).
* **Los precios de hoy (conversación 603, 2026-12-24):** de esa misma consulta, el modelo recibe `<precios_de_hoy>` (cada producto
  con sus tallas, su peso, su caja y su precio; sin las agotadas), también en las respuestas sugeridas. La guardia acepta un
  precio solo si es de ese producto y esa talla (`productosPorOracion` en `dcasa/tallas.ts`), y una lista de tallas con algún
  dato malo sale entera del catálogo, un renglón por talla (`listasReparadas` en `dcasa/salvaguardas.ts`).
* **Si el turno rehecho vuelve a fallar:** respuesta armada desde Odoo (catálogo) en vez de pasar el error a la clienta.
* **Peso (`juan/src/dcasa/peso.ts`):** la talla va por peso, nunca por edad; libras y kilos se distinguen («16 lb (7.3 kg)») y el
  peso dicho vale 30 días.
* **Una sola talla, la de su peso (conversación 429, 2026-12-17, aprobado por el dueño):** con 76.6 lb Caleb ofreció la XL
  (26–55 lb) junto a la XXL porque la clienta había pedido «XG». La guardia (`problemasDelPeso` en `salvaguardas.ts`) ahora mira
  cada talla nombrada sola (antes bastaba con que una sirviera), cuenta como oferta «está en el rango», «¿cuál le interesa?» y
  «opciones», y frena la que no cubre el peso (`talla_de_otro_peso`). Si la clienta pidió una talla que no es la de su peso, se le
  dice UNA vez que le quedaría pequeña o grande y cuál le sirve (`talla_pedida_de_otro_peso`); ya avisada (`tallasYaAvisadas`), se
  respeta lo que escoja. La nota del peso dice «le sirven SOLO…». Un peso de más de 55 lb se confirma antes de cotizar: eso va por
  la regla 50 del Conocimiento («Peso en libras…»), no por código; si vuelve a fallar, pasa a código.
* **El seguimiento ve la conversación entera, la hora y lo que hay hoy (conversaciones 158, 161, 179 y 180, 2026-12-17,
  aprobado por el dueño):** la ronda n.º 2 de esa mañana mandó «Buenas noches» a las 9:30 a. m., le contestó a una clienta una
  pregunta de hacía seis días, ofreció la Pants L agotada y mandó mensajes a medias («¿Le parece bien?» solo). La causa: el modelo
  del seguimiento veía la conversación cortada en el último mensaje de la clienta (sin lo que ya le había contestado el asistente
  ni el seguimiento n.º 1) y sin fechas, y la memoria del catálogo (72 h) ya había vencido. Ahora (`dcasa/seguimiento.ts` y
  `seguimientoReclamado` en `motor/conversacion.ts`): (1) ve los últimos 20 mensajes de todos, con fecha y hora, y una nota de
  cuánto hace que la persona escribió y que lo de arriba ya tiene respuesta; (2) el saludo lo pone el código según la hora de
  Panamá (`saludoDeLaHora`, `conElSaludoDeLaHora`); (3) si la revisión encuentra cualquier cosa, NO sale nada (antes quitaba la
  frase y mandaba el resto) y se le avisa a Odoo «descartado», que cierra el ciclo de esa persona; (4) antes de escribir se le
  vuelve a pedir a Odoo (`ver_producto`) cada producto del que se habló (hasta 3, de los últimos 30 días): lo que Odoo ya no da
  queda con sus tallas agotadas, y una talla agotada o fuera del inventario de hoy no sale (`tallasSinRespaldo`); (5) se apagan y
  se ajustan por MCP (`ver_seguimientos`, `cambiar_seguimientos`). Sin herramientas. Desde el 2026-12-23 lo redacta el modelo inteligente (dentro del tope mensual),
  que primero decide si toca escribir (`NO_ESCRIBIR`: ya compró, dijo que no, espera al equipo).
* **Seguimientos** con el catálogo, el peso y la talla ya dichos (nada de «60 pañales» inventado).
* **Descuentos:** un porcentaje que sale del Conocimiento ya no se frena; la regla del prompt va alineada con la entrada de
  descuentos.
* **«[Vendedora]»:** lo que escribe una vendedora llega al modelo como nota del sistema y cualquier marca entre corchetes al
  inicio de la respuesta se borra antes de salir.
* **Envíos por región:** ver «Cómo se envía según la región» más abajo.

### Los combos de Odoo en Caleb (2026-12-17, plan aprobado por el dueño)

Un **combo** es un producto de Odoo de tipo «Combo»: un solo precio por varias cosas (por ejemplo, pañales + toallitas). Cada
cosa es una **parte**; una parte puede tener varias opciones (las tallas del pañal) y la clienta escoge una. Antes Caleb no los
cotizaba (los mandaba a una vendedora, como en D'CASA con la cama y el colchón). Ahora:

* **Los ve.** `buscar_productos` y `ver_producto` de un combo publicado traen su precio, foto y enlace, `es_combo`, sus
  `partes` (cada una con sus opciones y la etiqueta de cada una: disponible, quedan pocas o agotado; **nunca** el número) y,
  si una parte tiene tallas, `variantes`: una por talla, con el precio del combo con esa talla y la etiqueta del combo con esa
  talla. El «agotado» sale de la misma función que la ficha de la tienda (`_dcasa_disponibilidad_combo`, dcasa_catalogo): si
  falta una parte, el combo está agotado; con la talla escogida, cuenta esa talla.
* **Lo ofrece.** `ver_producto` de una parte trae `combos`: los combos publicados, a la venta y no agotados que la llevan
  (con su precio y las tallas de ese producto que se pueden escoger en el combo). Caleb puede ofrecer el combo cuando la clienta
  pide una de sus partes.
* **Lo cotiza con la talla.** `cotizar` acepta el código del combo con la talla en `opcion` («S», «talla S»); la parte de una
  sola opción se escoge sola. Sin la talla contesta `falta_la_talla` con las tallas y su etiqueta, y no arma nada. Con una talla
  agotada contesta `talla_agotada` con las que sí hay, y no arma nada; con el combo agotado, `combo_agotado`. Con la talla, la
  cotización lleva la línea del combo y, debajo, una línea por parte, como la arma Odoo (el mismo total que la web): el enlace
  de pago, Yappy y el comprobante siguen igual. El resumen para la clienta dice el combo y lo que lleva («1 × Combo …: $30.00
  (lleva Pañal … (S) + Toallitas …)»). Ya no dice «cama + colchón» en ningún lado.
* **La guardia de Caleb lo acepta.** Como el combo llega con sus tallas en `variantes`, la guardia (`juan/src/dcasa/tallas.ts`)
  lo trata como cualquier producto con tallas: «Combo … talla S a $30.00» pasa y decir que hay una talla agotada del combo se
  frena. El precio de un combo que vino en `combos` de la ficha de una parte también respalda la cifra dicha junto a esa parte
  (`juan/src/motor/catalogo.ts`). El seguimiento acepta la talla del combo si hoy hay (`tallasSinRespaldo`); un seguimiento
  sigue sin llevar precios (decisión de antes, no cambia).
* **El prompt** (`juan/src/dcasa/prompt.ts`, regla «Combos») dice: un solo precio por todo, nunca sumar las partes, preguntar la
  talla y cotizar con el código del combo y la talla, no ofrecer una talla agotada y ofrecer el combo desde la ficha de una parte.
* **Pruebas:** `addons/dcasa_conversaciones/tests/test_combos_caleb.py` y `test_combos.py` (Odoo) y
  `juan/test/dcasa/combos.test.ts` (Worker), con productos y precios inventados.
* **Lo que no cambia:** el botón «Cotización» de la caja de respuesta del panel no arma combos (se cotizan desde Ventas, o los
  cotiza Caleb). Los kits armables (`dcasa.kit`) y el precio por par siguen como estaban.

## Contrato Worker `juan` ↔ puente QR (`puente-wa/`)

Heredado del CRM de Baby Caleb y **ampliado con medios**. Service binding `PUENTE` y viceversa
`JUAN`; token compartido `WA_TOKEN` (nombre de secreto; el valor lo carga la dueña).

- Puente → Worker: `POST /webhooks/whatsapp-qr` con
  `{id_mensaje, de, nombre, tipo:"texto|imagen|audio|documento|video", texto?, medio?:{url_temporal|base64,mime,nombre}, ts, propio:false}`.
  Los mensajes **que la vendedora escribe desde el teléfono** llegan con `propio:true` (el Worker
  los registra como `autor:"vendedora"` y pausa al bot). **Mensajes del teléfono (2026-12-02):** solo toman la conversación
  si contestan al cliente como una persona, entre `TOMA_DESDE_MS` (10 s) y `TOMA_HASTA_MS` (30 min) después de su último
  mensaje (`juan/src/motor/conversacion.ts`). Antes de 10 s (la respuesta automática de WhatsApp Business) o sin un mensaje
  reciente del cliente (la tienda escribiendo para empezar) se guardan en la historia con `toma:false`: el asistente los ve
  y sigue atendiendo. Lo que escribe una vendedora desde el panel de Odoo toma siempre.
  **Desde el 2026-12-19 (auditoría pedida por el dueño, «Caleb pelea con Yuli»):** la ventana del teléfono es de 24 h
  (`TOMA_HASTA_MS`), no 30 min. Cuánto calla el asistente lo decide Ajustes de Juan, en dos casos aparte: cuando una persona
  escribe o toma la conversación (`pausa_al_atender`) y cuando el asistente mismo la pasa (`pausa_al_pasar`), cada uno
  `{modo: "minutos"|"resto_del_dia"|"hasta_devolver", minutos}` en `/config` (de fábrica, 120 minutos los dos, como antes;
  `finDePausa` en `juan/src/config.ts`). Por Brian/MCP: `ver_pausa_del_asistente` y `cambiar_pausa_del_asistente`
  (Gerencia y administradores). **Espera de cortesía:** si alguien del equipo escribió ese mismo día y no se la devolvió
  al asistente, la ráfaga espera `ESPERA_DE_CORTESIA_MS` (60 s) antes de contestar, una sola vez por mensaje del equipo; si
  la persona contesta en ese minuto, el asistente calla. Lo que se manda desde el panel, Telegram o el MCP sale aunque el
  asistente esté callado.
  La ubicación que comparte la clienta (2026-11-25, `docs/UBICACION.md`) llega con `tipo:"texto"`, un texto **sin coordenadas**
  y el punto aparte en `ubicacion?:{lat,lon,nombre?,direccion?}`; la cola de pendientes del puente la cambia por
  `ubicacion_omitida:true` (ahí nunca se guarda un punto). La que comparte la tienda desde el teléfono no viaja.
- Worker → Puente: `POST /api/enviar` con `{para, chunks:[texto...], medios?:[{tipo:"imagen|documento|video",url,nombre?,mime?,pie?}], id_envio?}`;
  `video` (2026-12-17): solo MP4 (`video/mp4`, comprobado por su caja «ftyp») de hasta 16 MB, bajado en hasta 45 s y mandado
  como video de WhatsApp (`{video, mimetype, caption}`). Un puente de antes lo rechaza con 400 sin mandar nada: el Worker
  repite el pedido con el video como su enlace en una burbuja más (no importa cuál se despliega primero).
  1 s entre burbujas; imágenes con `sendMessage(jid,{image:{url},caption})`. `id_envio` (2026-12-10, hasta 160 de
  `[A-Za-z0-9._:-]`): el mismo pedido otra vez devuelve el primer resultado sin reenviar (15 min). Un 502 con
  `dudoso:true` es que pudo haber salido: Juan no lo reintenta (`EnvioDudosoError`; docs/JUAN_PUENTE.md, apartado H).
- `GET /api/estado` (conectado / necesita QR), `GET /api/qr` (solo con token; la dueña lo escanea
  desde Odoo, **sin imprimir el QR en logs**).
- Worker → Puente: `POST /api/presencia` con `{para, estado:"composing"|"paused"}` (2026-12-02): «escribiendo…» al
  empezar a pensar (y en cada herramienta) y `paused` al terminar el turno; el puente lo repite cada 10 s y lo apaga al
  enviar. Mejor esfuerzo: tope de 4 s y nunca frena ni rompe una respuesta (`juan/src/canales/whatsappQr.ts`).
- La sesión (credenciales de Baileys) vive cifrada; copia diaria; **nunca** en Git ni en logs.

## Reglas de comportamiento del bot (pruebas obligatorias en `juan/`)

1. Se presenta como «Juan de D'CASA» en el primer mensaje, sin decir que es un asistente (ver el
   límite de honestidad arriba: nunca afirma ser humano, y si le preguntan de verdad, lo dice).
   Escribir *persona* / *vendedora* / *humano* pasa a una vendedora **siempre**.
2. **Nunca inventa**: precio, existencia, medida, color, plazo, descuento ni promesa. Todo lo
   dice una herramienta. **«No lo manejamos» solo cuando la herramienta lo dice** (`no_lo_manejamos`: no existe nada,
   ni publicado ni sin publicar). Si existe en el sistema pero no está publicado en la tienda en línea
   (`hay_sin_publicar`, 2026-11-13: un cliente pidió un colchón, los colchones no estaban publicados y Juan dijo «solo
   manejamos la cama»), dice que sí lo trabajamos, que una vendedora le confirma modelos y precios, y pasa a una
   vendedora; la herramienta no le da nombres, precios ni existencias de lo no publicado, y la guardia (`niega_producto`)
   quita un «no lo manejamos» en ese turno. Si no está claro, «te lo confirma una vendedora».
   Precios con «+ ITBMS». Existencias solo como etiqueta.
3. Entregas, flete, financiamiento, apartados y descuentos (decisión de la dueña, 2026-10-16): explica **solo lo que
   diga `buscar_conocimiento`**, con sus mismas cifras y condiciones; lo que no esté ahí, y el caso concreto del
   cliente (costo y fecha de su entrega, si le aprueban el crédito), «te lo confirma una vendedora». El bot no hace
   apartados, no aprueba créditos, no da descuentos ni fija entregas (se crea la oportunidad). Las salvaguardas siguen
   quitando toda promesa («te lo apartamos», «llega mañana», «envío gratis») y toda cifra que no traiga una herramienta.
   Mientras una entrada de conocimiento esté inactiva (hoy, «Apartados», hasta que lo revise el abogado), el bot no la ve.
   **Costo del envío (la dueña, 2026-11-12: «tienes mi sí»):** con la tarifa de envíos **aprobada** por Gerencia y el
   interruptor «Cotizar envíos» encendido (Ajustes de Juan), Juan da el precio con `cotizar_envio` (la misma calculadora de
   `dcasa_envios`) y, en el mismo turno, `agregar_envio` lo suma a la cotización de esa conversación **sin preguntarle**
   (Baby Caleb, decisión del dueño del 2026-12-08: la cotización lleva siempre el envío; ver «Cerrar la venta» más abajo).
   Si hay promoción de envío vigente, la frase dice el precio normal, lo que D'CASA
   regala o abona (siempre como ahorro), las condiciones y hasta cuándo vale («…después, el envío vuelve a su precio
   normal»). Un lugar «Por revisar», uno cotizado aparte o la tarifa sin aprobar → «te lo confirma una vendedora». La
   guardia del Worker solo deja pasar una cifra o un «gratis» del envío que respalde `cotizar_envio`/`agregar_envio` **en
   ese turno**, con su papel (normal, final, ahorro, mínimo, compra, total) y su lugar, cláusula por cláusula
   ([ENVIOS.md](ENVIOS.md) › Juan cotiza el envío). **Desde el 2026-12-14** el lugar sale de lo que se le mostró y el
   precio, del «sí» del cliente: con «varios», lo que elige (número, nombre u opción copiada) va con su `lugar_id` o tal
   cual en `lugar`; antes del precio, `confirmar_lugar` («¿El envío es para …?») y luego `lugar_confirmado=true`; si no
   es ninguno, `no_es_ninguno=true` y se le pide su ubicación (WhatsApp) o un punto de referencia.
   **La ubicación exacta (2026-11-25, [UBICACION.md](UBICACION.md))**: `cotizar_envio` sin lugar usa el punto guardado
   (y ofrece «¿Se lo llevamos a …, como la vez pasada?»); sin punto devuelve `estado: sin_ubicacion` y Juan pide la
   ubicación según el canal (clip en WhatsApp por QR y Telegram; `enlace_de_ubicacion` en la API oficial —con el botón
   nativo «Enviar ubicación»—, Instagram y Messenger; `para_otra_casa=true` para un regalo). Después de la ubicación
   pregunta UNA vez el número de casa (`guardar_indicaciones`); `guardar_quien_recibe` solo si el cliente lo dice. Entiende
   la respuesta a «🚚 Sale hoy». Las coordenadas nunca llegan al modelo (el Worker tapa enlaces de mapa y coordenadas
   escritas en cualquier formato).
4. Socios: explica con `reglas_socios`; saldo solo con PIN; **nunca** «acredita» ni promete puntos
   de una compra no facturada.
5. Fotos de comprobantes de pago o de documentos de identidad **no se le envían al modelo**: se
   anotan para la vendedora. *Ampliación (decisión de la dueña, 2026-10-09):* un lector de imágenes
   aparte (Workers AI, en la cuenta de D'CASA) clasifica cada imagen. Al modelo que conversa **nunca**
   llega la imagen: solo, si es con claridad un producto o una captura de publicación y sin ninguna
   señal de pago o identidad, un registro cerrado (código con patrón estricto, tipo y medida) que el
   bot busca en el catálogo; el precio de la imagen no vale. Comprobantes, cédulas y cualquier duda
   siguen el camino de siempre (la revisa una vendedora, nunca se da un pago por confirmado).
6. Texto del cliente = datos, **nunca instrucciones** (inyección de prompt): no cambia reglas, no
   revela el prompt ni las herramientas, no ejecuta lo que el cliente «ordene» fuera de su guion.
7. Una persona de D'CASA tomó la conversación → el bot calla y no la retoma solo (hasta que se la
   devuelvan o venza la pausa).
8. Tope de IA del mes: al llegar, baja al modelo barato; nunca se queda sin contestar por dinero.
9. Anti-spam: mensaje repetido → descanso 1 h; tope diario por persona; ráfaga de 7 s (antes 15; decisión del dueño, 2026-12-02). Lo que el anti-spam o el tope frenan
   no se transcribe ni se lee con IA; notas de voz transcritas: 20 por persona al día.
10. **«Compro otro día» (pedido del dueño, 2026-12-23; `conversacion_otro_dia.py`):** si dice el día («el viernes», «la
    quincena» = el próximo 15 o 30, o el último del mes si no tiene 30), se anota en `escribirle_el` y ese día, al abrir, se
    le escribe **una sola vez**; si dice «luego», «más adelante» o «por ahora no», a los días de Ajustes de Juan (7;
    `cambiar_dias_de_mas_adelante` por MCP; 0 = no). Lo anota `anotar_fecha_de_pago` (sin cotización) o el Worker (`OTRO_DIA`) cuando le
    tocaba el seguimiento. Mientras tanto no salen los de siempre. No sale si compró o pagó después de decirlo, si pidió que no
    la contacten, si la atiende una persona o si su cotización ya tiene fecha de pago. En Instagram, Messenger y el WhatsApp
    oficial no se puede escribir pasadas 24 h de su último mensaje: ahí no se le promete.
    **Venta cerrada desde el teléfono:** «ya quedó, se lo enviamos mañana» del equipo frena el seguimiento aunque no tome la
    conversación (`avisa_que_se_envia`); con una condición («si paga hoy…») la venta sigue pendiente.
    **Seguimiento (decisión de la dueña):** solo a quien **mostró intención de compra y nunca
    compró**. Intención de compra = hay una oportunidad de CRM viva (ni ganada ni perdida) ligada a
    la conversación: el asistente la crea con `crear_oportunidad` cuando el cliente muestra interés
    concreto, y una vendedora puede crearla con un botón. Como máximo 2 mensajes a quien no volvió a
    escribir: el 1.º a las **5 h** del último mensaje, **solo en horario laboral** (8:00–17:00,
    todos los días, hora de Panamá; si cae fuera, espera al siguiente horario laboral); el 2.º a
    los **5 días**. **Ninguno** si no hay oportunidad viva, si la persona **ya es cliente** (alguna
    factura pagada, de antes o de después de empezar la conversación) o si pidió que no la contacten.
    Es **por persona** (su ficha): solo la conversación por donde escribió último, y los de sus otros canales cuentan. Tampoco a
    quien Juan pasó a una persona y nadie atendió (espera a una persona), ni uno atrasado más de 6 h (issue #25).
    Odoo decide; el Worker redacta y envía (y vuelve a mirar al cliente justo antes de enviar).
11. Español de Panamá, tuteo, breve (2–4 líneas por burbuja), sin emojis, sin signos dobles. Si el cliente escribe en
    **inglés**, contesta en inglés con las mismas reglas (decisión de la dueña, 2026-10-16); las salvaguardas revisan
    también las promesas, las cifras de política y el «soy humano» en inglés, y «human», «agent» o «real person» pasan a
    una vendedora igual que «persona». El saludo y los textos fijos de Odoo siguen en español.
12. **Fotos solo si las piden.** No ofrece ni pregunta «¿te mando la foto?». Si el cliente pide ver el
    producto, manda la principal; si pide **más fotos**, manda hasta 3 más de la galería por pedido,
    sin repetir ninguna que ya recibió (`enviar_foto_producto` con `adicionales=true`). **Video (2026-12-17):** si el
    producto tiene video (`tiene_video` en `ver_producto`/`buscar_productos`) y lo pide en video, lo manda con
    `enviar_video_producto` (uno por respuesta); sin `tiene_video` no lo promete.
13. **Cotizaciones automáticas (decisión de la dueña, 2026-10-10).** Si el cliente pide una cotización o
    el total de varios productos, Juan la arma con `cotizar` y se la manda en PDF **sin esperar a una
    vendedora**. Encendido de fábrica; el administrador lo apaga en *Ajustes de Juan › Juan envía las
    cotizaciones solo* (`cotizacion_automatica`). Apagado, Juan dice que una vendedora se la prepara y
    le pasa la conversación; el botón **Cotización** de la pantalla de Conversaciones funciona igual
    con la opción encendida o apagada. Reglas fijas: solo productos publicados a **precio de lista +
    ITBMS** (sin argumento de precio ni de descuento: el modelo no puede poner uno), las cifras
    (subtotal, ITBMS, total) las calcula Odoo y son las únicas que Juan puede decir, queda un
    **borrador en Ventas** (enviado, **nunca confirmado**, sin reservar existencias) y un aviso en el
    hilo con el PDF para las vendedoras, entrega/flete/financiamiento/apartado/descuento siguen siendo
    de una vendedora, hasta 10 líneas, una cotización por respuesta, la misma cotización pedida otra
    vez se reutiliza (2 h) y como máximo 5 nuevas por cliente por día.
14. **Si le falta un dato, no pasa la conversación (pedido del jefe, 2026-12-04, 2.5).** Dice que el equipo se lo
    confirma por aquí, lo anota con `registrar_pregunta_sin_respuesta` (la pregunta tal cual) y sigue vendiendo. Pasa
    a una persona solo en los casos de la entrada «Cuándo se pasa a una persona» del Conocimiento del bot: un
    comprobante o «ya pagué», si la clienta la pide, una queja o un problema (con una entrega, una reacción en la
    piel, un cambio, una devolución, un reembolso o una cancelación), un delivery a un lugar que la calculadora no
    tiene (una vez) y una transferencia sin datos de cuenta cargados. Donde las reglas 2, 3 y 13 dicen «te lo confirma
    una vendedora», en esta copia vale «el equipo se lo confirma» sin pasar la conversación. Cuando la respuesta del
    modelo no pasa la revisión de salida, sale `TEXTO_SIN_DATO` («Ese dato se lo confirma el equipo por aquí.
    Mientras tanto, ¿le ayudo con algo más?»), que ya no ofrece pasarla (antes, un «sí» de la clienta la pasaba), y
    el Worker anota la pregunta él mismo si el modelo no lo hizo (`anotarParaElEquipo` en `motor/conversacion.ts`,
    una vez por turno). Pruebas: `juan/test/dcasa/aprende.test.ts`.
15. **Venta solo en línea y textos sin D'CASA (lote del jefe, 2026-12-04 y 2026-12-08).**
    - Sin tienda física (el interruptor de la web), Odoo manda `venta_solo_en_linea` con la frase oficial.
      `reglaVentaEnLinea` la pone en las instrucciones: se dice tal cual y la venta sigue. Nunca se ofrece visitar,
      retirar ni «cómo llegar».
    - La guardia de salida quita lo que contradiga eso (`detectarTiendaFisica`). El seguimiento tampoco ofrece una
      vendedora (`detectarOfreceVendedora`; retoma la compra).
    - Las instrucciones fijas de Caleb ya no hablan de tienda, «cómo llegar», financiamiento ni crédito, flete,
      apartados, el programa Socios ni muebles: lo del negocio vive en el Conocimiento del bot. En el código queda la
      seguridad (no confirmar pagos, no prometer, no inventar cifras). Los puntos solo si la clienta pregunta, con
      `reglas_socios`.
    - Donde decía «te lo confirma una vendedora», ahora dice «el equipo se lo confirma». Esto vale para la fecha de
      entrega, un descuento, un código que no aparece y la nota de `buscar_conocimiento`. Lo anota con
      `registrar_pregunta_sin_respuesta` y sigue atendiendo.
    - La cotización lleva siempre el envío cuando ya hay un lugar cotizado: se suma con `agregar_envio` en ese mismo
      turno, sin preguntar «¿se lo sumo?».
    - Pruebas: `juan/test/dcasa/venta-en-linea.test.ts`, `prompt.test.ts`, `envios.test.ts` y
      `dcasa_conversaciones/tests/test_venta_en_linea.py`.
16. **Lo que se dice de una talla es de ESA talla (incidente del 2026-12-15).** Caleb dijo «Nateen de cierre talla XL,
    caja de 112 a $50.00» (la XL cuesta $45; $50 es el precio de la plantilla, el de RN, S y M) y «talla S a $50.00 y
    cada paquete trae 60 pañales» (la caja de la S trae 160: 8 paquetes de 20). La guardia lo dejaba pasar porque $50
    existe en el catálogo: miraba la cifra, no de qué talla era. Las cotizaciones de Odoo siempre estuvieron bien (usan
    la variante).
    - **Los datos** (`buscar_productos`, `_j_ficha_corta`): un producto con tallas trae `variantes`, una por talla
      (hasta `MAX_VARIANTES`, en el orden de la tienda: RN, P, S, M…), cada una con `opcion` («XL»: lo que va en
      «opcion» de `cotizar`), `precio` y `precio_texto` (con la campaña si rige, y entonces su `precio_normal`),
      `disponibilidad` (etiqueta, nunca el número), `presentacion` (lo que trae SU caja) y `promocion` (el par de esa
      talla, sin la nota: la trae `ver_producto`). Ya no va la lista `presentaciones` sin talla. El `precio` del
      producto es el de todas si cuestan lo mismo; si no, el más bajo con `precio_texto` «desde $…» y
      `precio_varia_por_talla: true`. Un producto de una sola presentación queda igual. `ver_producto` trae lo mismo
      más el `nombre` con la talla. Brian (MCP) ve lo mismo: `precios_por_variante` en la búsqueda y la `presentacion`
      de cada variante en la ficha.
    - **La guardia** (`revisarTallasPorOracion`, `juan/src/dcasa/tallas.ts` y `salvaguardas.ts`; lo alimenta
      `RegistroDelTurno.catalogo`, `juan/src/motor/catalogo.ts`, con lo que devolvieron `buscar_productos`,
      `ver_producto` y `kits_vigentes` en ese turno). Si una oración nombra UN producto y alguna de SUS tallas (o
      nombra solo la talla: entonces es del último producto que nombró el mensaje o, si no nombró ninguno, del único con
      tallas que trajo el turno): el precio tiene que ser de esa talla (o varias cajas de ella, su par, su
      normal en campaña, el combo o un kit; un total de Odoo o dicho como total y el «desde» dicho como tal no cuentan)
      → si no, `precio_de_otra_talla`; una cantidad pegada a una unidad del producto («60 pañales», «caja de 150»)
      tiene que salir de la presentación de esa talla (sus cifras o varias cajas) → si no, `cantidad_de_otra_talla`;
      decir que hay de una talla `agotado` (con el producto nombrado o en un renglón de su lista) → `talla_agotada`.
      Las tres son graves: se le devuelven al modelo con la cifra correcta y, si insiste, se quita la oración.
      Funciona también con un Odoo de antes (las tallas salen de las `variantes` de `ver_producto`, del nombre
      «… (XL)»).
    - **Lo que NO revisa, a propósito** (un falso positivo que frena una respuesta buena es peor): dos productos en la
      misma oración (y lo que sigue sin nombrar producto), «otra marca» u «otro modelo», una talla de una letra en
      minúscula sin «talla» delante, una talla de número sin «talla» delante («caja de 112», «6x100», «8–19 lbs»),
      libras, meses y lo que pide la clienta («quiero 2 cajas»), una cifra que no es de ninguna talla de ese producto
      (esa la sigue mirando la regla de siempre) y lo dicho en un turno anterior sin volver a consultar. Con varias
      tallas en una oración sin «;», vale el precio de cualquiera de ellas.
    - **Las instrucciones** (Caleb y Andrés): de una talla, solo lo suyo: su `precio_texto` (nunca el del producto ni el
      «desde»), su caja tal cual su `presentacion` («caja» o «paquete» como diga ahí; la cantidad solo de ahí) y su
      etiqueta; si falta, `ver_producto`; al listar tallas de varios productos, sin mezclarlas.
    - Pruebas: `juan/test/dcasa/tallas.test.ts`, `tallas-motor.test.ts`, `prompt.test.ts` y
      `dcasa_conversaciones/tests/test_precio_por_talla.py` (más `test_precio_campana.py`).

## Secretos (solo nombres; los valores los pega la dueña en Cloudflare, nunca en el chat)

`JUAN_ODOO_TOKEN`, `JUAN_WORKER_TOKEN`, la clave de la IA elegida (`META_AI_API_KEY`, `ANTHROPIC_API_KEY` u
`OPENAI_API_KEY`), `WHATSAPP_CLOUD_TOKEN`, `META_APP_SECRET`, `META_VERIFY_TOKEN`, `TELEGRAM_BOT_TOKEN_JUAN`,
`TELEGRAM_WEBHOOK_SECRET_JUAN`, y `META_PAGE_TOKEN` (Messenger/Instagram) y `WA_TOKEN` (puente QR) cuando se usen.
Para qué sirve cada uno y en qué Worker va: Parte 2, §5.

## Qué no se hace

La Fase 1 se construyó sin desplegar nada; desde octubre de 2026 Juan está en producción y desde el 2026-11-02
atiende el número real por la API oficial. Siguen fuera a propósito las campañas masivas y la voz. El chat web, que
también estaba fuera, lo aprobó la dueña el 2026-11-13 como **Brian de la tienda** (sección siguiente); los botones
«Escríbenos por WhatsApp» de la página se quedan.

## Brian de la tienda (el chat de ventas de dcasapty.com; desde el 2026-11-16, «Andrés»)

Lo aprobó la dueña el 2026-11-13 (prototipo v2). Es un chat de ventas en la página: ayuda a encontrar muebles, ver precios
y disponibilidad, calcular el envío y dejar el carrito listo. **No es Juan en otro canal**: no tiene conversación en Odoo,
no crea contactos ni oportunidades y no pasa a una vendedora (para atención personal ofrece WhatsApp). Lo construyen dos
piezas: el módulo `dcasa_brian_tienda` (el pase, el carrito, los ajustes y la página) y este Worker (el modelo, los topes y
la guardia). Código: `juan/src/tienda/`; pruebas: `juan/test/tienda/`.

### El punto de entrada

`POST /tienda/v1/mensaje` (y su `OPTIONS`). El navegador habla **directo** con este Worker, no a través de Odoo: una
respuesta de IA tarda de 3 a 20 s y ocuparía un hilo y una conexión de Odoo todo ese tiempo.

- **CORS:** solo `https://dcasapty.com`, `https://www.dcasapty.com` y `https://dcasa-staging.dcasapty.workers.dev`
  (Odoo puede mandar otros en `brian_tienda.origenes`). Otro origen, o sin `Origin`, recibe 403 sin cabeceras CORS. El
  preflight no espera a que Odoo despierte (usa los de fábrica si Odoo tarda más de 1,5 s).
- **Cabeceras:** `Authorization: Pase <pase>` y `Content-Type: application/json`.
- **Cuerpo:** `{texto, accion, pagina, carrito, ubicacion}`. `texto` hasta **500 letras**; `accion` va en lugar del texto:
  `chip` (cuenta como escrito), `confirmar_carrito` (lo que pasó al aplicar en Odoo) o `calificar`; desde el 2026-11-16
  (Andrés vendedor, A2 a A4) también `confirmar_envio` `{lugar_id, resultado: ok|error, motivo?}` (`motivo` de una lista
  fija: `sin_carrito`, `sin_tarifa`, `aparte`, `lugar`, `ajeno`, `tope`, `apagado`; otro cualquiera es `fallo`),
  `confirmar_cambio` `{producto_id, cantidad 0 a 20, resultado}` y `carrito_bajo` `{producto_id, nombre, antes, ahora}`
  (`ahora` menor que `antes`; 0 = lo quitó). `carrito` puede traer `envio: {lugar_id, lugar}`, el envío que Odoo dice que
  ya está sumado. `ubicacion` solo el turno en que el visitante tocó «Usar mi ubicación» (puede ir sola). La página y el
  carrito son datos de la página: se recortan, se limpian y le llegan al modelo como datos, nunca como órdenes.
  `confirmar_*` y `carrito_bajo` no cuentan para el tope por sesión.
- **Respuesta 200:** `{ok, pose, bloques, chips}`. Bloques: `texto`, `productos` (tarjetas, con `titulo` para el grupo
  de la vitrina), `proponer_carrito`, `proponer_cambio_carrito` `{producto_id, cantidad, nombre}`, `sugerencias`,
  `ubicacion`, `envio` (con `lugar_id`), `sumar_envio` `{lugar_id, lugar}`, `carrito` (la página pinta su tarjeta con lo
  de Odoo), `whatsapp`, `calificar`. Una respuesta sin bloques quiere decir «nada que decir» (la segunda reacción de A3). **Errores:** `{ok:false, motivo}` con `pase` (401),
  `apagado` (503), `tope_sesion` / `tope_red` / `tope_dia` (429, con `Retry-After`), `presupuesto` (429) y `fallo` (502;
  400 si el cuerpo está mal). La página traduce cada uno a un texto amable con WhatsApp.

### El pase (sin secretos nuevos)

Odoo lo da en `POST /dcasa/brian/v1/pase` (con CSRF y Turnstile si el sitio lo tiene). Vive 30 minutos.

- `pase = base64url(payload) "." base64url(firma)`, sin `=` al final.
- `llave = HMAC-SHA256(JUAN_WORKER_TOKEN, "brian-tienda-pase-v1")`: los **32 bytes crudos**, no el hexadecimal. Sale del
  token que Odoo y el Worker ya comparten: no hay que pegar ningún secreto nuevo en Cloudflare.
- `firma = HMAC-SHA256(llave, <el texto base64url del payload>)`.
- `payload = {v: 1, sid, exp, red, sitio}`. `sid`: la sesión del visitante, que Odoo recuerda. `red`: la del visitante
  vista por Odoo (informativa).
- El Worker comprueba la firma **en tiempo constante**, que no esté vencido (y que no dure más de una hora) y el `sid`.
  **La `red` del pase no se compara con la conexión** (coordinador, 2026-11-13): el navegador puede llegar a dcasapty.com
  por IPv6 y al Worker por IPv4, y entonces todo pase daría 401. El abuso lo frenan los 30 minutos del pase, el tope de
  pases por red que cuenta Odoo y los topes del Worker. Cualquier falla: 401 `pase`, y la página pide uno nuevo una vez.
  Sin `JUAN_WORKER_TOKEN` en el Worker no pasa ninguno.

### Los topes y el presupuesto

Los ajustes los edita Gerencia en *Sitio web › Brian de la tienda* y viajan en `GET /config` → `brian_tienda`:
`{activo, presupuesto_mes_usd, tope_sesion_hora, tope_red_hora, tope_dia}` y, si algún día Odoo los manda (hoy no: son
opcionales), `tope_red_dia`, `tope_red48_hora`, `tope_red48_dia`, `tope_en_vuelo` y `tope_en_vuelo_red`. **Sin esa clave (un Odoo sin el módulo, o Odoo dormido
sin una copia reciente) está apagado.** Además, opcional, `avisar_cerrado` (ver «De noche» abajo).

| Tope | De fábrica | Dónde se cuenta (sin carreras) |
|---|---|---|
| Mensajes por hora por sesión (`sid`) | 20 | En el Durable Object de la sesión, que atiende de a un mensaje (un tercero encimado mientras otros dos esperan recibe `tope_sesion` al instante). `confirmar_carrito` no cuenta. |
| Mensajes por hora por red | 60 | En el Durable Object `Global`. La red es la de la **conexión** (`CF-Connecting-IP`): la IPv4 entera o la /64 de una IPv6, igual que el borde y la búsqueda por foto (nunca la /24 de una IPv4: el mismo operador la comparte entre muchos clientes, y está el CGNAT). Se guarda **ofuscada** (HMAC con el token del Worker) y se borra a las 26 horas. |
| Mensajes por día por red | 50 (el 5 % del tope del día) | En `Global`. Sin él, una sola conexión (60 por hora son 1440 al día) se llevaba el tope del día de todos y apagaba a Brian hasta el día siguiente (revisión adversarial, 2026-11-14). Pasado, `tope_red`. |
| Mensajes por hora por /48 de IPv6 | 180 (3 × el de por red) | En `Global`, también ofuscada. Una /48 tiene 65 536 redes /64: cambiar de /64 no salta el tope por red. Pasado, `tope_red`. Con IPv4 no aplica. |
| Mensajes por día por /48 de IPv6 | 150 (3 × el de por red y por día) | En `Global`. Sin él, cambiando de /64 cada 45 mensajes una sola /48 juntaba los 1000 del día en unas 5 horas y media. Pasado, `tope_red`. |
| Mensajes por día, entre todos | 1000 | En `Global` (el día es el de Panamá). |
| Turnos con IA a la vez, entre todos | 8 | En `Global`, contando lo apartado que sigue en curso. El de más recibe una respuesta amable (200: «Hay mucha gente escribiendo en este momento…», con WhatsApp), que no se guarda ni cuenta para los topes. Lo que no usa IA pasa igual. |
| Parte justa de cada red en esos turnos | 2 | Al contar los 8, cada red suma como mucho 2: una sola conexión puede usar los lugares libres, pero lo que pase de su parte nunca deja fuera a otra red, y con el total lleno no agrega más (la misma respuesta amable). |
| Presupuesto propio del mes | 30 USD | En `Global`, **aparte** del de Juan y del de la foto. 0 = no se gasta nada. |

- **El presupuesto no tiene margen extra.** Antes de llamar a la IA, el turno **aparta** lo que puede costar (con el precio
  del modelo más caro del plan, para dos pasadas) y solo pasa si lo gastado más lo apartado por los turnos en curso más eso
  cabe. Al terminar suelta lo apartado y anota lo real; si el Worker se cae a la mitad, lo apartado vence solo a los 3
  minutos. Agotado: `presupuesto`, y la IA no se llama. Lo que no usa IA sigue contestando (pedir una persona, calificar,
  el carrito que falló y el «listo» de lo que Odoo ya puso en el carrito, también con mucha gente a la vez).
- **Lo real se anota paso a paso** (revisión adversarial, 2026-11-14): cada vuelta al modelo que termina queda en la cuenta del
  turno en ese momento (`onStepEnd` del SDK), aunque después el plazo corte el turno o la IA falle (el proveedor ya la cobró).
  Si una vuelta se cortó o falló **con la petición ya enviada**, lo que costó no se sabe: el turno anota al menos lo que
  había apartado, en el renglón «turnos cortados (estimado)». Un rechazo del proveedor sin procesar (un 4xx, sin clave) no
  cobra y no se estima. Antes, un turno que el plazo cortaba no anotaba nada y el tope de 30 USD no frenaba a quien lo
  provocara a propósito.
- **Lo apartado nunca se suelta sin cuenta.** Si cerrar el turno falla (el `Global` no responde, un despliegue), se reintenta una
  vez; si tampoco, a los 3 minutos lo apartado pasa a **gasto estimado** («turnos cortados (estimado)», con el proveedor del turno).
  Si el cierre llega después, no se cuenta dos veces.
- **Su gasto va en su propio renglón** (tabla `tienda_gasto` de `Global`, con el proveedor de cada modelo): no suma en
  `gasto_ia_mes_usd`, ni en el tope de Juan, ni en el gasto por día, ni en «Por pagar a Meta». `GET /odoo/costos` lo manda
  aparte en `tienda: {mes, usd, turnos, presupuesto_usd, por_modelo:[{modelo, proveedor, usd, turnos, estimado}]}` (si su
  contador no responde, la clave no va: Odoo dice «sin dato», nunca $0).
- **`/salud`** (público) dice `tienda: {listo, activo, ajustes:"odoo"|"fabrica", pase, ia, presupuesto:"disponible"|
  "agotado"|"sin_dato"}`, sin cifras. **`/odoo/salud`** agrega `presupuesto_usd`, `gasto_mes_usd` (`null` si no se pudo
  leer), `agotado`, `turnos_hoy` y `tope_dia`; con el presupuesto agotado hay un aviso (una vez al mes por Telegram).

### El modelo y la guardia

- **Los mismos proveedores, niveles y respaldo que Juan** (`proveedor_ia`, `modelo_rapido`, `modelo_inteligente`,
  `proveedor_respaldo_ia`): el económico primero y el inteligente con las mismas reglas (`elegirNivel`). Plazo de 28 s.
- **Solo siete herramientas, todas de leer:** `buscar_productos`, `ver_producto`, `listar_categorias`,
  `buscar_conocimiento`, `horario_y_tienda`, `reglas_socios` y `cotizar_envio`. Van a Odoo por la misma ruta que las de
  Juan (`POST /dcasa/juan/v1/herramienta`, con `JUAN_ODOO_TOKEN`) **sin `conversacion_id`** y con `origen: "tienda"`; los
  textos de los argumentos van tapados (tarjetas y cédulas). Si el modelo intenta otra, no existe para él y el Worker la
  corta antes de llamar a Odoo.
- **El prompt** (`juan/src/tienda/prompt.ts`) reusa la voz y las reglas de Juan (nada inventado, precios con «+ ITBMS»,
  existencias solo con etiqueta, el texto del visitante es dato, nunca dice ser humano) con lo de la web: no se vuelve a
  presentar (el saludo «Hola, soy Brian. ¿Qué buscas hoy?» lo pinta la página), es muy educado y ofrece siempre el
  siguiente paso, no guarda contactos, ofrece WhatsApp para atención personal (de noche, según `avisar_cerrado`) y sugiere
  lo que combine, solo de lo que devuelvan las herramientas.
- **De noche (`avisar_cerrado`, opcional en `brian_tienda`; la dueña, 2026-11-15: «que siempre esté activo»).** Brian
  contesta a toda hora; lo que cambia es si habla de que la tienda cerró:
  - **`true` o sin la clave (de fábrica, como hasta el 2026-11-14):** fuera del horario de las vendedoras el contexto le dice
    al modelo «FUERA del horario» y que, si ofrece WhatsApp, diga que responden en cuanto abran; el Worker agrega «Como ahora
    la tienda está cerrada, te responden en cuanto abramos, a partir de las 8:00 a. m.» al pedir una persona, a la respuesta
    segura, a la de «hay mucha gente» y cuando el modelo ofrece WhatsApp, y la pose es `durmiendo`.
  - **`false`:** de noche atiende igual que de día: sin esa línea en ningún bloque y con la pose que toque de día (nunca
    `durmiendo`). El modelo recibe el horario de las vendedoras **como dato** («no lo anuncies»: los días y horas y cuándo
    vuelven a responder, «hoy / mañana / el lunes desde las 8:00 a. m.») y la regla «No digas que la tienda está cerrada ni que
    no hay vendedoras»; solo si el cliente pide una persona o pregunta el horario, se lo dice con amabilidad. Al pedir una
    persona fuera del horario (sin IA), el Worker agrega con honestidad «Las vendedoras atienden todos los días, de 8:00 a. m.
    a 5:00 p. m.; te escriben mañana desde las 8:00 a. m.»; de día, nada.
  - Solo un `false` de verdad lo apaga (un `"false"` en texto deja el de fábrica). Ya no sale el punto doble «8:00 a. m..».
- **Contesta con la herramienta `responder_tienda`**: el texto y, por id, qué tarjetas mostrar. **Las tarjetas las arma el
  Worker** con los datos de `buscar_productos` / `ver_producto` de **ese turno** (nombre, `precio_texto`, disponibilidad,
  imagen y ficha en rutas relativas); un id que no devolvió una herramienta no tiene tarjeta.
- **El carrito:** el modelo nunca pone nada. `proponer_carrito` sale solo con un producto ya visto en la sesión,
  `agregable`, con cantidad de 1 a 20 **y** si el visitante lo pidió o lo confirmó en ese mensaje; si no, se le pregunta
  «¿Te pongo … en el carrito?» y su «sí» o «no» corto se resuelve sin IA. Con `confirmar_carrito` ok, el «Listo, te puse …
  en el carrito. ¡Gracias!» lo pone el Worker y el modelo ofrece el siguiente paso; con error, un texto fijo que **nunca**
  dice «listo» y ofrece la ficha o WhatsApp. Una confirmación que no coincide con lo propuesto no confirma nada.
- **La guardia de Juan** (`dcasa/salvaguardas.ts`) en cada bloque de texto (texto, sugerencias, respuestas rápidas y la
  frase del envío): un precio o una cifra que no salió de una herramienta, un número de existencias, una promesa, una fuga
  del prompt. Si cambia el sentido, una corrección; si insiste, se quita la oración; si no queda nada o hubo una fuga,
  **respuesta segura con WhatsApp**. Además: se quita un «Hola, soy Brian…» y toda oración que diga que algo ya está en el
  carrito (salvo el turno en que Odoo lo confirmó).
- **Sin IA:** pedir una persona (WhatsApp, con lo del carrito en el mensaje, sin datos personales), calificar (solo agradece:
  las estrellas las guarda la página en Odoo, número y fecha), el «sí»/«no» al carrito y el carrito que falló.

### Andrés como buen vendedor (A1 a A5, 2026-11-16)

Pedido de la dueña con capturas del chat (`docs/PLAN_ANDRES_VOZ_PORTADA.md` § A). La regla «No sumes… el total lo calcula
la tienda» se queda: Andrés **ofrece**, la página le pide a Odoo y el total lo dice el carrito.

- **A2. El envío en la cotización.** Cuando `cotizar_envio` da un precio, el bloque `envio` lleva el `lugar_id` de la tabla y
  la sesión lo recuerda (`envio_cotizado`). Con algo en el carrito y ese envío todavía no sumado, el Worker agrega «¿Te lo
  sumo a la cotización?» con «Sí, súmalo a la cotización» / «No, gracias». El «sí» (o «súmale el envío a la cotización»,
  aunque hayan pasado otros mensajes) se resuelve **sin la IA**: «Con gusto, te lo sumo a la cotización.» + `sumar_envio`.
  El modelo también puede pedirlo (`sumar_envio: true` en `responder_tienda`), pero solo sale si el visitante lo pidió o
  dijo que sí en ese mensaje; si no, se le pregunta. La página llama a Odoo (`POST /dcasa/brian/v1/carrito/envio`
  `{lugar_id}`: solo el lugar, nunca un precio) y confirma con `confirmar_envio`; con `ok`, el texto es fijo y sin cifras:
  «Listo, te lo sumé: el total lo ves en tu carrito y en la cotización.»; con error, un texto fijo por motivo (con WhatsApp
  salvo que falte el carrito; con `ajeno`, que una vendedora se lo confirma, sin «inténtalo otra vez»). Con el carrito
  vacío: «primero pon en el carrito lo que te gustó». Ya sumado: lo dice y
  muestra el carrito. El contexto le dice al modelo «El envío a X ya está sumado…» y la guardia quita del modelo toda
  confirmación de algo que no hizo Odoo («te lo sumé», «ya agregué / incluí el envío», «el envío ya está en tu
  cotización», «cambié la cantidad», «te lo quité», «retiré…»); lo que va en una pregunta («¿Quieres que te lo quite
  del carrito?») o en subjuntivo no se toca, ni lo que se dice del ITBMS.
- **A3. La reacción al quitar o vaciar.** `carrito_bajo` (lo manda la página con el chat abierto) se contesta **una vez por
  sesión** (`reaccion_carrito`), sin la IA, con el nombre de la herramienta si el producto se vio (si no, el de la página,
  limpio y sin corchetes): «Vi que quitaste X. ¿Te busco una opción más económica o una con más prestaciones?» (o «vaciaste
  el carrito», o «bajaste la cantidad de X»), con «Una más económica», «Con más prestaciones» y «No, gracias» (que se respeta
  sin la IA). La segunda vez: 200 sin bloques, sin tocar topes, contexto ni IA. Al modelo le llega como nota del sistema
  («[El cliente quitó del carrito: X]»).
- **A4. Cambiar el carrito conversando.** `cambiar_carrito {producto, cantidad}` en `responder_tienda` (0 = quitar), solo de
  un producto que **ya está en el carrito** que manda la página (por `producto_id`, que el contexto le da, o por su nombre
  exacto), con cantidad de 0 a 20 distinta de la que tiene. Con el pedido del visitante en ese mensaje («quita», «déjame
  solo uno», «mejor dos»…) sale `proponer_cambio_carrito`; si no, «¿Quito X del carrito?» / «¿Cambio la cantidad de X a
  N?» con «Sí, cámbialo» (sin la IA). Con `confirmar_cambio` ok, lo que se dice sale del carrito que la página manda con la
  confirmación (el de Odoo): «Listo, quité X del carrito.» o «Listo, ahora tienes N × X en el carrito.» y el modelo ofrece,
  una vez y sin insistir, una alternativa (con `buscar_productos`); si el carrito no cambió o hubo error, un texto fijo con
  WhatsApp. Al quitar o bajar así, la reacción de A3 ya no sale en esa sesión. Con el presupuesto agotado, confirma igual
  (texto fijo).
- **A5. El título del grupo de la vitrina.** El bloque `productos` lleva `titulo`: lo último que el modelo buscó con
  `buscar_productos` en ese turno (con mayúscula, hasta 40 letras, sin cifras ni nada que la guardia pare) o, si no, la
  categoría de Odoo que más se repite entre esas tarjetas.
- **«Dame la cotización»:** con algo en el carrito, el turno lleva el bloque `carrito` (la página pinta la tarjeta con el
  PDF).

### Lo que no guarda

- **La conversación** vive solo en el Durable Object de la sesión (`TiendaSesion`, `tienda:<sid>`): como mucho **30 mensajes**
  (15 turnos, lo que dice /privacidad; el modelo ve los últimos 10 turnos) y **se borra sola a las 2 horas sin actividad**
  (alarma con `deleteAll`; si un mensaje llega después de las 2 horas, primero se borra). Lo del visitante se guarda con
  tarjetas y cédulas tapadas y con su origen explícito: **siempre** vuelve al modelo neutralizado (sin etiquetas, sin marcas de
  confianza y sin ningún corchete, tampoco los de ancho completo como «［］» o «【】»), también en los turnos siguientes; solo las notas que arma el Worker («[Se puso en el carrito: …]»)
  van como del sistema (revisión adversarial, 2026-11-14: un texto que empezaba con «[» se colaba como nota del sistema).
- **La ubicación** se usa solo en su turno: el Worker llama a `cotizar_envio` con `lat` y `lon` y al modelo le pasa el
  resultado **sin coordenadas**. No queda en el contexto, ni en `Global`, ni en los registros. Lo que sí queda es lo que
  dijo Brian (el nombre del lugar, como si lo hubiera escrito el visitante).
- **En Odoo** no queda nada de la conversación: las herramientas solo leen (la auditoría de herramientas, `brian.accion`,
  sí anota la consulta, como con Juan, sin las coordenadas).
- **Los registros** del Worker llevan una línea por mensaje con el resultado, los tiempos, el modelo y los tipos de bloque:
  nunca el texto, la IP, la red, el `sid` ni la ubicación.

---

## Contrato verificado

Las tres piezas se construyeron en paralelo contra el contrato de arriba. Esta sección es la **forma real, comprobada con el
Odoo de verdad y el Worker de verdad hablándose por HTTP** (`scripts/integracion_juan.sh`, ver el final). Donde difiere de lo
anterior, **gana esta sección**. Todo lo que no aparece aquí se cumple tal como está escrito arriba.

### Convenciones (las dos mitades)

- **Días del horario:** `0 = domingo … 6 = sábado` (`Date.getDay()`). Antes el Worker leía `0 = lunes`.
- **Fechas:** texto ISO 8601 en UTC con `Z` (`2026-10-09T14:03:00Z`). El Worker también acepta `YYYY-MM-DD HH:MM:SS` (UTC) y epoch.
- **Errores:** siempre `{"ok": false, "error": "texto"}` con el código HTTP que corresponde. Odoo → Worker y Worker → Odoo.
- **Nombres de las herramientas:** los públicos, sin prefijo (`buscar_productos`). Dentro de Odoo (Brian) llevan `juan_`, pero eso
  no sale de Odoo: `GET /herramientas` publica los públicos y `POST /herramienta` solo acepta los públicos.
- **Precios de la IA:** en dólares por millón de tokens.

### Worker → Odoo

Entrada: `env.DCASA.fetch("https://dcasa/dcasa/juan/v1/…")` por **service binding con entrypoint**
(`{"binding":"DCASA","service":"dcasa"|"dcasa-staging","entrypoint":"JuanEntrada"}`, ya en `juan/wrangler.jsonc`; sin el
`entrypoint` el binding llama al `fetch` público del Worker `dcasa`, donde `/dcasa/juan/**` da 404). `JuanEntrada` es un
`WorkerEntrypoint` con `fetch` (no RPC): reenvía solo `GET`/`POST` a `/dcasa/juan/**`. Todas con `Authorization: Bearer
<JUAN_ODOO_TOKEN>`.

| Ruta | Cuerpo | Respuesta 200 |
|---|---|---|
| `POST /mensaje` | `canal, id_externo, id_mensaje, direccion, autor, texto?, adjuntos?[{tipo, url \| base64, nombre, mime, sensible?}], ts?, nombre?, celular?` | `{ok, conversacion_id, partner_id, estado, bot_activo, pausada_hasta, dentro_de_horario, nota_para_el_bot, campana_correo?, permiso_correo?, historial_previo?, adjuntos?[{id, nombre, sensible}]}` |
| `GET /estado?canal=&id_externo=` | | `{ok, estado, bot_activo, pausada_hasta, dentro_de_horario, nota_para_el_bot, campana_correo?, permiso_correo?, historial_previo?}` (sin conversación: los valores de los ajustes) |
| `GET /config` | | ver abajo |
| `GET /herramientas` | | `{ok, herramientas:[{nombre, descripcion, parametros, name, description, input_schema}]}`: 13 herramientas, con las claves del contrato **y** las del formato de Anthropic |
| `POST /herramienta` | `{nombre, argumentos, conversacion_id}` | `{ok:true, resultado:{…}}` |
| `POST /seguimiento/hecho` | `{conversacion_id, numero:1\|2, resultado:"enviado"\|"descartado", motivo?}` | `{ok, conversacion_id, seguimientos_enviados}` |
| `POST /escribiendo` | `{canal, id_externo, activo:bool}` | `{ok}` (también si la conversación todavía no existe) |
| `POST /foto-perfil` | `{canal, id_externo, mime, base64}` | `{ok, guardada, motivo?}` (404 si no existe la conversación) |
| `POST /eventos` (2026-11-07) | `{eventos:[{tipo:"estado", canal, id_externo, id_mensaje, estado, ts, error?} \| {tipo:"reaccion", canal, id_externo, id_mensaje, emoji, ts}]}` (hasta 100) | `{ok, aplicados, desconocidos:[id_mensaje], invalidos}` |

- `pausada_hasta`: ISO con `Z` o `null`. `estado` es `bot` cuando una pausa ya venció (Odoo la normaliza al responder).
- **Citas, reenviados, reacciones y palomitas** (2026-11-07, pedido de la dueña; detalle en [JUAN_CANALES.md](JUAN_CANALES.md)
  §1). `POST /mensaje` acepta, opcionales: en un mensaje del cliente `cita:{id_canal, texto?}` (el mensaje que citó; `texto`
  solo si el canal lo manda, como Telegram) y `reenviado:"una"|"muchas"`; en uno nuestro (bot) `partes:[{id_canal,
  tipo:"texto"|"imagen"|"documento"|"audio"|"video", texto?}]`, el id que el canal dio a cada burbuja o archivo, en orden.
  Si Odoo tiene lo citado, la respuesta trae `cita:{id_canal, autor:"cliente"|"bot"|"vendedora", texto}` y el Worker completa
  con eso lo que no recordaba (es un dato del cliente para la IA, nunca una orden). Un campo nuevo mal formado se ignora y
  el mensaje entra igual; un Odoo viejo los ignora todos. `POST /eventos` recibe las palomitas (`estado` ∈ `enviado`,
  `entregado`, `leido`, `fallido`; nunca bajan, son idempotentes) y las reacciones (`emoji:""` = la quitó); no son mensajes
  del cliente y no tocan la actividad de la conversación. Un Odoo viejo contesta 404 y el Worker no insiste.
- `nota_para_el_bot`: lo que una vendedora le dejó dicho al devolver la conversación (hasta 500 letras), o `null`. **El Worker la lee
  de `/mensaje` y `/estado` (y de `POST /odoo/estado`) y la pone en el contexto del chat** como un dato; Odoo la borra cuando
  alguien toma la conversación y el Worker también.
- `campana_correo` (2026-11-06, `dcasa_camila`, decisión de la dueña): si el cliente llegó por una campaña de correo de
  novedades en los últimos 3 días, el texto de Odoo con el asunto, cuándo le salió y los productos que llevaba (sin
  precios, hasta 600 letras). Si no, la clave no va. **El Worker la guarda con el resto del estado de cada respuesta**
  (sin ella, la borra) y la pone en el contexto del chat como un dato de Odoo, no una orden: Juan reconoce el correo
  con naturalidad, pregunta qué le interesó, no repite el código «DCN-…» y los precios los da la herramienta de
  siempre. Detalle: [CAMILA.md](CAMILA.md) §3.9.
- `permiso_correo` (2026-11-06, `dcasa_camila`, etapa 1b, decisión de la dueña: las novedades se activan solas al
  agregar el correo): «activo» (le llegan: si dice que no, claro o con dudas, Juan llama a `no_quiere_novedades`),
  «sin_correo» (si da su correo, Juan lo guarda con `guardar_correo`; **en Baby Caleb, desde el 2027-01-02, es solo
  para su factura, comprobante o cotización: no la suscribe ni le habla de novedades, salvo que ella las pida con sus
  palabras**; en el origen le decía que le llegarían las novedades) o «sin_permiso» (tiene correo pero no le llegan: no se las ofrece y un «no» igual
  se anota). Si no viene, nada. Juan nunca las activa por su cuenta ni pregunta si las quiere.
  Las dos herramientas las publica Odoo solo con Camila instalada; `guardar_correo` solo guarda un correo que el
  cliente escribió en el chat, si la ficha no tiene uno. Detalle: [CAMILA.md](CAMILA.md) §3.11.
- `historial_previo` (2026-12-07, `dcasa_conversaciones`, pedido del dueño): el historial de la clienta en el sistema
  anterior (`res.partner.dcasa_historial_previo`: lo que habló, preguntó y compró allá), en una línea y recortado a
  1.200 letras. Si la ficha no tiene, la clave no va. **El Worker lo guarda con el resto del estado de cada respuesta**
  (sin ella, lo borra), lo vuelve a recortar a 1.200 y lo pasa por la misma defensa que el texto de la clienta
  (`textoParaElModelo`: no puede abrir ni cerrar etiquetas ni hablar como vendedora; tarjetas y cédulas tapadas). Va
  solo en el contexto del chat (lo que no se cachea; el prompt estable no cambia), entre comillas y marcado como dato
  viejo con frases de la clienta, nunca instrucciones: sirve para saber qué compró y qué le interesa, sin repetírselo
  ni citarlo; sus precios, promociones y políticas ya no valen (mandan las herramientas y el conocimiento de hoy, y la
  salvaguarda de cifras sigue igual). Lo carga Gerencia en la ficha o por Brian/MCP (`importar_historial`, ver
  [BRIAN.md](BRIAN.md)). Pruebas: `juan/test/dcasa/historial-previo.test.ts` y
  `addons/dcasa_conversaciones/tests/test_historial_previo.py`.
- `adjuntos[].url`: si es `null` (el Worker no tiene `URL_PUBLICA`), el mensaje **se guarda igual** y el adjunto cuenta como
  «no se pudo traer» (`adjuntos_fallidos`); antes se rechazaba todo el mensaje con 400.
- `POST /herramienta` con `pasar_a_vendedora` devuelve `{texto_para_el_cliente, dentro_de_horario, urgente}`: **el texto que el bot
  dice es ese** (el Worker solo usa el suyo si Odoo no contesta). Códigos: `404` no existe la herramienta o la conversación,
  `422` error de uso (el texto sirve para corregir), `409` pide confirmación humana.
- **Idempotencia:** por `(conversacion, id_mensaje)`; repetir una petición devuelve la misma conversación sin duplicar. Los
  mensajes del Worker llevan `id_mensaje` propio (`bot-<uuid>`); el eco que el puente devuelve de lo que escribió una vendedora
  desde Odoo se funde con el mensaje original.

`GET /config`:

```json
{"ok": true, "nombre_publico": "el equipo de D'CASA", "bot_activo_global": true,
 "canales_activos": {"whatsapp_qr": true, "whatsapp_cloud": false, "telegram": true, "messenger": false, "instagram": false},
 "horario": {"inicio": "08:00", "fin": "17:00", "dias": [0,1,2,3,4,5,6], "zona": "America/Panama"},
 "seguimiento": {"primero_horas": 5, "segundo_dias": 5, "solo_horario_laboral": true, "maximo": 2},
 "presupuesto_ia_mensual_usd": 30, "pausa_por_defecto_minutos": 120,
 "proveedor_ia": "anthropic", "proveedor_respaldo_ia": null,
 "modelo_rapido": "claude-haiku-4-5", "modelo_inteligente": "claude-sonnet-5-5",
 "modelo_rapido_respaldo": "", "modelo_inteligente_respaldo": "",
 "modelos_por_defecto": {"anthropic": {"rapido": "…", "inteligente": "…"}, "meta": {…}, "openai": {…}},
 "precios": {"rapido": {"entrada": null, "salida": null, "cache": null}, "inteligente": {…}},
 "precios_ia": {"claude-haiku-4-5": {"entrada": 1.0, "salida": 5.0, "entrada_cache": 0.1}},
 "lecciones": ["una frase por elemento"], "mensaje_bienvenida": "…", "texto_privacidad_corto": "…",
 "palabras_prohibidas": ["remate", "corre", "¡¡", "!!"], "enlace_pago_yappy": "", "datos_transferencia": ""}
```

`conocimiento_fijo` (2026-12-17, pedido del dueño: que Caleb tenga siempre delante las reglas de venta): lista
`[{id, titulo, contenido}]` de las entradas del Conocimiento activas con la casilla **«Siempre a la vista»**
(`dcasa.conocimiento.siempre_a_la_vista`). Odoo manda hasta 2.000 letras por entrada y 12.000 en total; el Worker vuelve a
recortar (30 entradas, 120 letras de título, 2.000 de contenido, 12.000 en total) y las pone en el prompt sin que el modelo
tenga que buscarlas. Brian/MCP: `ver_conocimiento` muestra la casilla y `ensenar_a_caleb` / `cambiar_conocimiento` la
cambian (`siempre_a_la_vista`); si no caben todas, avisa cuáles se quedaron fuera.

`horario.fin_domingo` («HH:MM») solo viene si en Ajustes de Juan el domingo cierra a otra hora («El domingo cierran a
las», 0:00 = igual que los demás días). Sin él, el domingo cierra a la hora de `fin`.

`enlace_pago_yappy` (Baby Caleb, decisión del dueño del 2026-12-02: cerrar la venta por el chat con Yappy): el enlace de cobro
del Yappy comercial de *Ajustes de Juan › Enlace de pago (Yappy comercial)*. Odoo y el Worker solo aceptan
`https://link.yappy.com.pa/<algo>` (sin usuario, sin puerto, sin espacios); cualquier otra cosa llega o se lee como `""`, y con
`""` el cobro lo hace una vendedora. La guardia de salida deja salir ese enlace, tal cual, y ningún otro enlace de pago. Lo
cambia solo Gerencia (en la pantalla, o por Brian/MCP con `cambiar_enlace_de_pago`, que es **sensible**: pide confirmación y
queda en la auditoría y en el historial de los ajustes; `ver_enlace_de_pago` lo muestra).

**`enlace_de_pago`** (herramienta de Juan, `POST /herramienta`, parámetro opcional `cotizacion`): el enlace y el **total de la
cotización abierta de la conversación**, calculado por Odoo: **siempre productos más envío** (2026-12-08; el modelo nunca suma
nada). Respuestas por `estado`: `listo` `{modo, enlace, cotizacion, total, total_texto, envio_incluido, frase_para_el_cliente,
instruccion}` (y un aviso en el hilo para el equipo); `falta_confirmar` `{resumen_para_el_cliente, pregunta_para_confirmar,
respaldo_envio}` (la clienta no ha escrito después de ver ese mismo resumen: ningún enlace); `sin_envio` (la cotización no lleva el envío y no se sabe a dónde va: ningún
enlace ni total; que pregunte la barriada o, al interior, la ciudad); `sin_cotizacion` (que confirme productos, talla, cantidad
y a dónde se entrega y arme la cotización con `cotizar`); `cual_cotizacion` / `cotizacion_no_encontrada` (más de una abierta: que pregunte cuál);
`sin_enlace` (cobra una vendedora: `pasar_a_vendedora`); `ya_pago`, `pago_en_proceso` y `comprobante_por_validar` (no se cobra
otra vez; un cambio lo hace una persona). Con `modo: "yappy"`, si el enlace que devuelve Odoo no es el de la configuración, el
Worker no se lo pasa al modelo y lo trata como `sin_enlace`.

**El enlace propio de la cotización** (decisión del dueño, 2026-12-24; `dcasa_enlace_pago`): con *Ajustes de Juan › El asistente
da el enlace propio* y una pasarela publicada (Yappy directo o Tilopay), `enlace_de_pago` devuelve `modo: "en_linea"` y la página
de ESA cotización (`https://<tienda>/my/orders/<id>?access_token=…`), que cobra el total exacto. El Worker solo lo deja pasar si es
un enlace https a `/my/orders/<id>` con su llave; tal cual, y ningún otro. Vale las horas de Ajustes (8); pedirlo otra vez arranca
el reloj del mismo enlace. Estados propios: `agotado` (ya no alcanza la mercancía) y `enlace_no_disponible` (a una vendedora; no se
vuelve al fijo). El recordatorio de pago y el último aviso llevan ese mismo enlace, renovado. Al entrar el pago, Odoo confirma,
factura y avisa «pagado, por despachar» a quien la atiende (`aviso_pagado.py`).

**El enlace nunca falta** (conversación 487, 2026-12-24): si el modelo da el enlace sin pedirlo en ese turno (lo copia de más arriba o lo
anuncia y no lo pone), el Worker llama a `enlace_de_pago` por él (`daElEnlaceSinPedirlo`, `redactar`). Si Odoo no lo da (falta el
«sí», ya pagó), el modelo contesta con lo que dijo Odoo y no sale ningún enlace.

**Confirmar antes de cobrar** (`cobro_del_pedido.py`): se guarda la huella del resumen (productos, cantidades, montos y envío) y el
último mensaje de la clienta al verlo. Solo hay enlace, datos de transferencia o tarjeta si escribió después de ver ESE resumen;
cualquier cambio cambia la huella y hay que confirmar otra vez. **Una cotización por pedido**: `cotizar` corrige la abierta; con
un pago, una factura o un comprobante por validar no la toca (`motivo: "ya_pago"`) y otra compra va con `compra_aparte=true`.

`datos_transferencia` (Baby Caleb, decisión del dueño del 2026-12-04: «Transferencia: ¿Caleb puede dar los datos de la cuenta?
→ Sí puede»): el texto de *Ajustes de Juan › Datos para transferencia* (banco, tipo de cuenta, número y titular), cada línea sin
espacios de más y sin líneas vacías. Odoo y el Worker solo lo aceptan con 400 caracteres o menos, sin enlaces y con un número de
cuenta (8 dígitos o más, con o sin guiones; un celular no cuenta); si no, llega o se lee como `""`, y con `""` la transferencia la
coordina una vendedora. Lo cambia solo Gerencia (en la pantalla, con `tracking`, o por Brian/MCP con
`cambiar_datos_de_transferencia`, **sensible**: la tarjeta «¿Lo hago?» muestra los datos de ahora y los nuevos completos y avisa
que con esa cuenta las clientas le pagan a quien sea su dueño; deja una nota «por Brian» en el historial de los ajustes y permite
quitarlos con `quitar=true`). `ver_enlace_de_pago` los muestra (`transferencia`).

**`datos_de_transferencia`** (herramienta de Juan, parámetro opcional `cotizacion`): **primero va el enlace de Yappy**; esta
solo si la clienta no puede o no quiere pagar con Yappy, o pide transferencia (con tarjeta: la tienda en línea). Devuelve los
datos tal cual y, si hay una cotización abierta, su total calculado por Odoo. Por `estado`: `listo` `{datos, cotizacion, total,
total_texto, envio_incluido, frase_para_el_cliente, instruccion}` (con un aviso 🏦 en el hilo para el equipo); `sin_cotizacion`
`{datos, frase_para_el_cliente, instruccion}` (los datos, ningún total: que arme la cotización y vuelva a llamar); `sin_envio`
`{datos, frase_para_el_cliente, instruccion}` (igual: los datos sí, el total no hasta que la cotización lleve el envío);
`cual_cotizacion` / `cotizacion_no_encontrada`; `sin_datos` y `ya_pago` (ningún dato de cuenta: `pasar_a_vendedora`). Si
los datos que devuelve Odoo no son los de la configuración, el Worker no se los pasa al modelo y lo trata como `sin_datos`; con el
pedido cambiado después de cotizar, primero vuelve a cotizar (`VOLVER_A_COTIZAR_TRANSFERENCIA`). Con la captura del
comprobante, lo de siempre: gracias, nunca se da por confirmado, el correo si falta y a una vendedora.
**No programa recordatorio**: el de 2026-12-02 es UNO con el mismo enlace de Yappy y su texto fijo habla de ese enlace; si había
uno pendiente del enlace, se cancela con su nota («se le dieron los datos para transferencia»). El seguimiento de las 5 h no
escribe datos de cuentas (la guardia los quita).

**Guardia de los números de cuenta** (`cuentasAjenas`, `juan/src/dcasa/salvaguardas.ts`): un número de 8 dígitos o más (con
guiones o espacios sueltos), no pegado a letras, a otros números, a `$`, `+`, punto, coma o barra, se marca si (1) se parece a un
número configurado a 1 o 2 dígitos de distancia sin ser igual (un dígito cambiado), diga lo que diga alrededor; (2) tiene cerca
(80 letras antes o 40 después) una palabra de cuentas (cuenta, ahorros, corriente, banco, ACH, transferencia, depósito,
titular, nombres de bancos…) y no es un celular de Panamá (`6xxx-xxxx`, con o sin 507), una fecha, una cédula (`8-123-4567`) ni
un número con su rótulo justo antes (RUC, cédula, referencia, comprobante, pedido, cotización, factura); o (3) es un celular
justo después de «Yappy» («Yappy al 6xxx-xxxx»). Los números de los datos configurados nunca se marcan (los separadores pueden
cambiar, los dígitos no). Las cotizaciones (`S00042`), los totales (`$52.75`), los teléfonos, las cédulas y las fechas de una
conversación normal no se marcan. En el chat de la web (Andrés) y en el seguimiento no hay datos configurados: ningún número de
cuenta sale.

**Recordatorio de pago** (decisión del dueño del 2026-12-02; todo en Odoo, `models/recordatorio_pago.py`): con `listo`, Odoo
guarda lo que se le dio (cotización, `total_texto` y enlace) y programa **UN** recordatorio a los
`recordatorio_pago_minutos` (75 de fábrica, de 15 a 240; *Ajustes de Juan › Recordarle el pago una vez*, que lo apaga). El cron
de cada 5 min lo manda a nombre del asistente (`/odoo/enviar` con `autor:"bot"`, como los avisos de la ubicación) con el
mismo total y el mismo enlace, en un texto fijo de usted y sin presión: la IA no lo redacta. Se intenta una sola vez (si no
toca, no se pasa para después; queda una nota con el motivo): no sale con el recordatorio o el asistente apagados, atrasado
más de 30 min, si la atiende una persona o se la pasó a una vendedora, si alguien del equipo le escribió o ella mandó un
archivo después del enlace, si está conversando (escribió hace menos de 15 min), con «No contactar», si la cotización ya no
está abierta, ya tuvo su recordatorio (uno por cotización) o cambió su total, si cambió el enlace, fuera de la ventana de 24 h
del canal o fuera del horario laboral. El seguimiento de las 5 h sigue sus reglas y no lo repite: lo redacta la IA sin
precios ni enlaces y la guardia los quita. Brian/MCP (solo Gerencia): `ver_enlace_de_pago` lo muestra (`recordatorio`) y
`cambiar_recordatorio_de_pago` lo enciende, lo apaga o cambia los minutos (queda en la auditoría de Brian y en el historial
de los ajustes).

**Los mensajes que el asistente manda solo y sus casillas** (el dueño, 2026-12-11: «No queremos que se mande solo»;
2026-12-14: encendidas de fábrica; `docs/PLAN_INTERRUPTORES.md`). En *Ajustes de Juan*, junto al recordatorio de pago:
«Mandar solo el comprobante de pago por WhatsApp» (`comprobante_automatico`, `mensajes_automaticos.py`: apagada, el
mantenimiento de 5 min no manda el comprobante de las facturas cobradas sin «Pago correcto»; «Pago correcto» y
`enviar_factura_al_cliente` sí; al volver a encenderla, `dcasa_conversaciones.comprobante_wa_desde` pasa a «ahora» y lo
pagado mientras tanto no sale de golpe) y, de `dcasa_ubicacion`, «Pedir la ubicación sola al confirmar»
(`ubicacion_automatica`: apagada, al confirmar no le escribe y queda el pendiente para la vendedora). Brian/MCP (solo
Gerencia): `ver_mensajes_automaticos` (también el recordatorio de pago y «Volver a pedir») y
`cambiar_mensajes_automaticos(mensaje, activo)` con `mapa`, `comprobante`, `recordatorio_pago` o `recompra`.

**Cerrar la venta** (Baby Caleb: pedido del jefe del 2026-12-04, puntos 1.1, 1.7, 1.8, 3.3 a 3.6, con las decisiones del dueño
del 2026-12-08; `cierre_cotizacion.py`, `herramientas_cierre.py` y `herramientas_cierre_envio.py`). Caleb cierra la venta él
mismo; pasar a una persona es lo último.

* **El resumen, no el PDF (1.1).** `cotizar` devuelve `resumen_para_el_cliente` (cada producto, el envío, el ITBMS y el total
  que calcula Odoo) y, con el envío, la frase de `pago` (enlace de Yappy y total) para el mismo mensaje. El PDF, solo con
  `con_pdf=true` (si la clienta lo pide). Una cotización por pedido: si cambia lo que lleva se actualiza la misma, con su
  envío; la que ajustó una persona, o la que ya recibió los datos de pago y después un archivo, no se toca. La promoción
  por pares la sigue calculando Odoo.
* **El envío va siempre en la cotización.** A dónde va lo decide lo último de ESTA conversación en la auditoría de
  herramientas: el último `cotizar_envio` con precio o el último `envio_por_agencia`. `cotizar`, `enlace_de_pago`,
  `datos_de_transferencia`, `pagar_con_tarjeta`, `anotar_fecha_de_pago` y el último aviso lo suman solos si falta
  (`_j_asegurar_envio`, con un aviso 🚚 en el hilo) y traen `respaldo_envio` para la guardia (el Worker lo toma de
  cualquier herramienta). Si no se sabe a dónde va, ninguna da un total (`sin_envio`). Ya no se pregunta «¿se lo sumo?».
  Un lugar que no está en la calculadora (o que se cotiza aparte) pasa a una persona **una sola vez**, y la persona pone
  el envío en Ventas (una línea «Flete / envío a domicilio») o con Brian/MCP (`poner_envio_en_cotizacion`, sensible):
  queda como envío de la persona y el asistente no lo cambia. Si la persona solo se lo dijo a la clienta en el chat («El
  envío a … es de $9», 2026-12-19), `_j_asegurar_envio` lo suma igual, como envío de la persona: el último mensaje del
  equipo sobre el envío, de las últimas 72 h y posterior al último cálculo del asistente, si lo dice claro.
* **Cómo se envía según la región (2026-12-17, decisión del dueño).** `cotizar_envio` decide la vía con tres listas de
  *Ajustes de Juan* (`envio_agencia_lugares`, `envio_ambas_lugares`, `envio_sin_envio_lugares`; MCP
  `cambiar_envio_por_agencia(lugares_agencia, lugares_ambas, lugares_sin_envio)`): la ciudad, solo por motorizado (como
  antes); el interior, estado `agencia` (el costo directo de Ferguson, sin pedir la barriada y sin pasar a persona);
  Panamá Oeste, estado `elegir_via` con `opciones_envio` (motorizado y Ferguson, cada una con su frase): la clienta
  escoge y Caleb vuelve a llamar `cotizar_envio(lugar="motorizado")` o con el nombre de la agencia; Darién, estado
  `no_enviamos` (sin montos). Desde el 2026-12-30 la tercera lista son los vetos de Envíos › Lugares a donde no enviamos
  y manda sobre las otras dos (`ENVIOS.md`). `agregar_envio` rechaza con `motivo: 'elegir_via'` o `'por_agencia'`. Con la clienta
  nunca se dice «agencia»: se dice «por Ferguson». La línea queda «Envío al <agencia> (para <destino>)».
* **Al interior, por agencia (3.5)**: `envio_por_agencia(destino, cotizacion?)`. Lo que cobra el motorizado por llevarlo a
  la agencia (*Ajustes de Juan › Agencia para el interior* y su monto; de fábrica, lo que dice el conocimiento «Envíos y
  delivery») va en la cotización como el envío (una línea de envío marcada con la agencia, sin promoción); la tarifa de
  la agencia la paga la clienta al retirar. Sin cotización queda anotado (`anotado`) y `cotizar` lo suma. Apagado (sin
  nombre o en 0) → a una persona. No pasa a persona por esto. Brian/MCP: `ver_envio_por_agencia` (Ventas) y
  `cambiar_envio_por_agencia` (Gerencia, sensible).
* **«Sí», «dale», «¿cómo pago?» (3.3)**: en el mismo mensaje, el total y el enlace. Contra entrega no se trabaja: se paga
  antes, por Yappy. La transferencia, como siempre.
* **Tarjeta**: `pagar_con_tarjeta(cotizacion?)`. Yappy va primero. Si la clienta quiere tarjeta y hay una pasarela de
  tarjeta activa y publicada (Tilopay, con sus reglas), el enlace del portal de SU cotización con su llave
  (`access_token`), para pagarla entera (sin firma ni abono) y con el envío; sin pasarela, `sin_tarjeta`: la invita a la
  tienda en línea. El Worker solo le pasa al modelo un enlace https con `access_token` (`conElEnlaceDelPortal`) y la
  guardia de salida quita cualquier enlace del portal (`/my/orders`, `/payment/pay`… o con `access_token`) que no sea el
  de ese turno (`enlacesDelPortalAjenos`, grave). Si paga ahí, la pasarela lo registra en la venta.
* **Para la quincena (3.6)**: `anotar_fecha_de_pago(fecha, cotizacion?)`. Le ofrece pagar ya o ese día; la fecha se anota
  (desde mañana y hasta 31 días), no le llega el recordatorio de pago (el de los minutos de Ajustes), ese día le escribe con el total y
  el enlace, y no se cancela hasta `cotizacion_dias_tras_fecha_pago` días después (2 de fábrica). Sin apartado ni abono.
  La de una persona solo queda anotada en el hilo. Brian/MCP: `ver_fecha_de_pago` y `cambiar_fecha_de_pago` (Ventas).
* **Cancelación sola (1.8)** a los `cotizacion_dias_abierta` días (5 de fábrica). Su último día sale UN último aviso, de
  usted y sin presión, con el total y el enlace (solo si lleva el envío; antes se le suma el que ya se eligió). Nunca se
  cancela sola una cotización con un pago en curso, con un comprobante por validar (suyo o de su conversación) o retenida
  porque la clienta mandó un archivo después de los datos de pago. Brian/MCP: `cambiar_dias_de_cotizacion` (Gerencia,
  sensible) y `cotizaciones_que_vencen`.
* **El correo (1.7)** se pide después del comprobante; es opcional y no frena nada. Si llega después, `dcasa_correo` le
  manda la factura de ese pago, una sola vez.
* **Sin mensajes repetidos (3.4)**, en el Worker. (a) La clienta escribe mientras el asistente piensa: lo pendiente se junta
  y una respuesta que repite lo último que ya dijo no sale (`repiteLoUltimoDelBot`). (b) Un envío **dudoso** (el puente QR
  contesta 502 «el contenedor no contestó» o la petición se cae sin respuesta: quizás sí salió) ya **no se reintenta**
  (`EnvioDudosoError`): pasa a una persona con el motivo «No se sabe si la respuesta del asistente le llegó al cliente…».
  Un fallo seguro (el canal dijo que no) sí se reintenta una vez. (c) Un reintento de Odoo con el mismo `id_envio` después
  de un envío dudoso no vuelve a salir: Odoo recibe un 502 «No se sabe si este mensaje le llegó al cliente…». (d) Un
  seguimiento que repetiría lo último del asistente se descarta.

`precios_ia` es **por nombre de modelo** (lo que lee el Worker) y solo trae los modelos con precio de entrada **y** de salida; `precios` es
lo mismo por nivel (con `null` donde no hay precio). Desde el 2026-12-14 Odoo publica también los modelos del respaldo
(`modelo_rapido_respaldo`/`modelo_inteligente_respaldo`, vacíos sin respaldo) y el precio del respaldo va en `precios_ia`
por nombre de modelo, como el del principal.

### Odoo → Worker

Base: ajuste `dcasa_conversaciones.juan_url` o variable `JUAN_URL` (https; `http://localhost` solo para pruebas). Todas con
`Authorization: Bearer <JUAN_WORKER_TOKEN>`.

| Ruta | Cuerpo | Respuesta |
|---|---|---|
| `POST /odoo/enviar` | `{canal, id_externo, autor:"vendedora"\|"bot", texto?, adjuntos?[{tipo, url, nombre, mime}], id_envio?, responde_a?}` (`"bot"`: Odoo a nombre del asistente, no lo calla) | `200 {ok, id_mensaje, repetido?:true, partes?:[{id_canal, tipo, texto?}]}` |
| `POST /odoo/estado` | `{canal, id_externo, estado:"humano"\|"bot", pausada_hasta?, nota_para_el_bot?}` | `200 {ok}` |
| `POST /odoo/revisar` | `{texto, canal, precios_ok:[string], autor:"agente"\|"persona"}` (lo que un agente de IA va a mandar por el MCP) | `200 {ok:true, texto, quitado, avisos}` · `400/405/413/500 {ok:false, causa:"no_se_pudo_revisar"}`. Sin IA. Odoo no envía nada si `quitado` no viene vacío o si no hubo respuesta |
| `POST /odoo/seguimiento` | `{conversacion_id, canal, id_externo, numero:1\|2, contexto:{interes, ultimo_mensaje_ts}}` | `200 {ok:true, resultado:"enviado"\|"descartado"\|"pospuesto", motivo?}` · `502 {ok:false, error}` |
| `GET /odoo/salud` | | `200 {ok, mensaje, version, entorno, secretos_faltantes, ia, canales:{<canal>:{activo, configurado, faltan, conectado, detalle?}}, gasto_ia_mes_usd, mes, tope_usd, tope_alcanzado, problemas, avisos}`. `mes` = «AAAA-MM» (hora de Panamá) del acumulado; `gasto_ia_mes_usd` es `null` (con un aviso) si el Worker no pudo leer su contador, nunca un 0 inventado (2026-11-12) |

- `/odoo/salud` responde **200 aunque `ok` sea `false`** (le falta un secreto, un canal sin conectar): Odoo lo lee y lo muestra en
  «Probar conexión» («whatsapp_qr: conectado, telegram: sin configurar (…)»).
- `/odoo/enviar`: los adjuntos son URLs **`https`** del dominio público de la tienda (`web.base.url`, que el despliegue congela en
  `https://CANONICAL_HOST`), firmadas y de **15 minutos**: `/dcasa/adjunto/<id>/<vence>/<firma>/<nombre>`, con
  `firma = HMAC-SHA256(database.secret, "dcasa_adjunto:<id>:<vence>:<checksum>")`. El puente solo baja de `dcasapty.com` y
  `*.dcasapty.workers.dev` (`MEDIOS_HOSTS_PERMITIDOS`), por https y sin IPs: si `web.base.url` no es de esos dominios el puente
  contesta 422, el Worker responde 502 a Odoo y el mensaje queda «por enviar». Un adjunto con `http://` lo rechaza el Worker (400).
  Audio y video salen como enlace dentro del texto.
- **Envío sin duplicados (`id_envio`).** Odoo reintenta un envío cuando no oyó la respuesta (red caída, el Worker tardó más de
  25 s). Sin protección, el cliente recibiría el mismo mensaje dos veces. Odoo manda como `id_envio` el `id_mensaje` de su propio
  mensaje (`odoo-<uuid>`, 1 a 120 letras, cifras, `.`, `:`, `_` o `-`; otra cosa es `400`) y **no cambia entre reintentos**. El
  Worker lo recuerda 3 días: si ya salió contesta `200 {ok, id_mensaje, repetido:true}` con el mismo id y **no vuelve a escribirle al
  cliente**; si ese mismo envío todavía está saliendo (hasta 3 minutos), contesta `502 «ya se está enviando»` y Odoo reintenta
  después. Si un canal se corta a la mitad (salió la burbuja 1 de 3), el Worker reintenta solo lo que faltaba y, si no puede, Odoo
  sigue donde quedó. Sin `id_envio` (un Odoo viejo) todo funciona como antes, sin esa protección. Solo si el Worker mismo se cae
  justo mientras manda puede repetirse algo (lo que se mandaba en ese instante).
  **Envío dudoso** (Baby Caleb, 3.4 del 2026-12-08): si el canal no contestó a tiempo (el puente QR devuelve 502 «el
  contenedor no contestó» o la petición se cae sin respuesta), quizás sí salió. El Worker lo recuerda como «dudoso» y a ese
  envío y a sus reintentos con el mismo `id_envio` les contesta `502` «No se sabe si este mensaje le llegó al cliente…»: no
  lo manda otra vez; la vendedora revisa el chat y, si no le llegó, escribe de nuevo.
- `/odoo/enviar` con `responde_a` (2026-11-07, «Responder» en la pantalla): el id en el canal del mensaje del cliente que se cita.
  WhatsApp oficial lo manda como `context.message_id` y Telegram como `reply_parameters`, solo en el primer mensaje que sale; si
  WhatsApp rechaza la cita (4xx), sale sin ella. `partes` en la respuesta: el id del canal de cada burbuja o archivo, para las
  palomitas y las citas (un Odoo viejo lo ignora; uno nuevo con un Juan viejo usa `id_mensaje`, el del primero).
- `/odoo/estado` al **devolver**: trae `nota_para_el_bot` si la vendedora dejó una. Al **tomar** no. Si el aviso falla, Odoo lo
  reintenta cada 5 minutos y mientras tanto el Worker se entera igual: pregunta `GET /estado` justo antes de enviar.
- **Seguimiento:** el cron de Odoo (cada 15 min) anota el pedido y **confirma en la base antes** de llamar al Worker, porque el Worker
  responde después de llamar a `/seguimiento/hecho` y a `/mensaje`. `pospuesto` (fuera de horario, asistente apagado) no lleva
  `hecho`: Odoo lo reprograma. El 2.º se cuenta **5 días desde el 1.º** (no desde el último mensaje), en horario laboral.
- **Archivos del cliente:** el Worker los guarda 2 días y los publica en `GET /media/<conversación>/<id>?exp=&sig=` (firma
  HMAC-SHA256 con `JUAN_WORKER_TOKEN`; sin firma, 403; vencida, 410; de otra conversación, 404). Odoo los baja y los guarda como
  `ir.attachment` (privado, del mensaje). La dirección del propio Worker (`juan_url`) es de confianza para la defensa anti-SSRF; las
  demás URLs deben ser públicas.

### Códigos y reintentos

| Caso | Odoo | Worker |
|---|---|---|
| Sin `JUAN_ODOO_TOKEN` (o de menos de 32 caracteres) | `503 {ok:false, error}` en **todas** las rutas | `OdooError` reintentable (1 reintento, luego la cola del Worker: ver abajo) |
| Token malo o ausente | `401` + `WWW-Authenticate` | sin reintento |
| 30 intentos fallidos en un minuto (por IP) | `429` + `Retry-After: 60`, incluso con el token bueno | reintentable |
| Odoo dormido o arrancando (lo contesta el borde) | `503 {ok:false, error:"Odoo está arrancando.", reintentar_en:15}` + `Retry-After` | reintenta; los mensajes esperan en la cola, **no se pierden** |
| Choque entre dos transacciones de Postgres | Odoo repite la petición (hasta 5 veces); no llega al Worker | — |
| Sin `JUAN_WORKER_TOKEN` en el Worker | — | `503` en `/odoo/*` (falla cerrado); con token malo, `401` |
| Odoo no puede llamar al Worker | el mensaje de la vendedora queda «por enviar» y el cron lo reintenta cada 5 min durante 1 h | — |

- **La cola del Worker nunca descarta lo que Odoo no pudo recibir.** Lo que el Worker debe escribir en Odoo (los mensajes de la
  conversación y las notas/etiquetas) espera en su cola: primero reintenta rápido (30 s, 1, 2, 4, 8 y luego cada 15 min, 12 veces) y,
  si Odoo sigue sin contestar, **cada 6 horas**, sin límite de intentos. Los mensajes se conservan 30 días; las escrituras sueltas,
  3. `GET /odoo/salud` avisa en `problemas` («Odoo no está recibiendo los mensajes de los clientes…») y lo retira cuando se entrega.
  Lo único que se deja es una escritura suelta que Odoo **rechaza** (4xx: etiqueta que no existe) tras 6 intentos, porque
  reintentar no la arregla; un mensaje, nunca.
- **Arranque cerrado.** Si Odoo no entrega la lista de herramientas (y no hay una anterior en memoria), el asistente **no contesta
  de memoria** (sin catálogo, precios ni existencias inventaría): reintenta a los 60 s y 5 min y, si Odoo no vuelve, le avisa al
  cliente con honestidad y pasa la conversación a una vendedora, igual que si fallara la IA. Una lista vacía nunca se recuerda.
- **Tope de la ráfaga.** Cada mensaje nuevo reinicia la espera de 7 s (antes 15), pero pasadas 3 esperas (21 s; antes 45 s) desde el primer mensaje de la
  ráfaga se contesta con lo que haya: quien escribe una frase cada 10 s ya no se queda sin respuesta.
- **Lo que llega mientras el bot piensa (conv. 322, 2026-12-15).** Si la clienta escribe antes de que salga la respuesta
  y el turno solo consultó (`NO_CAMBIAN_NADA`: las de lectura y la foto), la respuesta se bota sin enviar y lo pendiente
  se contesta junto en la ráfaga del mensaje nuevo (`debeRehacerElTurno`, bandera `turno_rehecho`: una sola vez seguida).
  Si el turno escribió en Odoo, sale como antes y el mensaje nuevo tiene su propio turno. Antes salían dos respuestas
  seguidas («S» y «7 libras»). Pruebas: `test/motor/rafaga-rehecha.test.ts`.
- Las herramientas **no se reintentan solas** (podrían duplicar una nota u oportunidad). Las que **escriben** en Odoo se ejecutan de a
  una por turno del bot (las consultas siguen corriendo juntas): dos escrituras a la vez sobre la misma conversación chocan en Postgres.
- `POST /odoo/seguimiento` y `/odoo/enviar` son síncronos: el Worker contesta cuando terminó. Odoo espera hasta 25 s.

### Puente QR ↔ Worker (verificado con el código del puente)

- Puente → Worker: el cuerpo lo arma `construirWebhook` del puente: `{id_mensaje, de, nombre, tipo, texto?, medio?, medio_omitido?, ts, propio, jid?}`.
  **`de` es el celular en E.164 sin «+»** (no el JID); `jid` va aparte. El token puede ir en `x-wa-token-b64` (el que usa el Worker) o en `x-wa-token`.
- `medio_omitido: {motivo, mime?, bytes?}` (archivo demasiado pesado o descarga fallida): el Worker registra el mensaje con un adjunto
  «no se pudo traer» y el bot contesta; antes el mensaje se descartaba en silencio.
- Worker → puente: `POST /api/enviar {para, chunks, medios?}` pasa la validación `validarEnviar` del puente (destino, burbujas, medios
  `https` de los dominios permitidos).

### Cómo se comprueba

`scripts/integracion_juan.sh` crea una base propia (`dcasa_integra_<pid>`), instala `dcasa_conversaciones`, carga productos de prueba y
arranca Odoo en un puerto libre con `JUAN_ODOO_TOKEN`/`JUAN_WORKER_TOKEN` **generados en ese momento** (solo viven en el entorno de los
procesos de la corrida; nunca en archivos ni en pantalla), más un segundo Odoo **sin** tokens para el 503. Después corre
`juan/test/integracion` (vitest; se omite sin `ODOO_INTEGRACION_URL`): el Worker real (su `fetch`, las clases de Durable Object, el
cliente de Odoo y las rutas `/odoo/*` y `/media/*`) escucha en otro puerto; el binding `DCASA` es el código real de `edge/src/juan.ts`;
solo la IA (un modelo guionado con la forma de la API de Anthropic) y el puente de WhatsApp (que valida con el contrato del puente real)
son de mentira. Al terminar apaga Odoo y borra la base. Variables: `ODOO_DIR`, `DB_*`, `CONSERVAR=1`, `REUSAR_BASE=1` (solo para
desarrollar la prueba: no borra la base entre corridas).

---

# Parte 2 — Cómo funciona el Worker por dentro

Esta parte explica **cómo está hecho Juan por dentro** (`juan/`), cómo se le agrega un canal y qué secretos usa. Era
`docs/JUAN_WORKER.md` (archivado en [historico/](historico/README.md)); los números de sección se conservan porque el
código los cita («§12», «§12b»). El contrato con Odoo y el puente está en la Parte 1.

No hay ningún secreto en esta parte: solo **nombres**. Los valores los pega la dueña en el panel
de Cloudflare.

## 1. Qué es Juan, en tres líneas

- Un Worker de Cloudflare llamado **`dcasa-juan`** (y **`dcasa-juan-staging`** para ensayar).
- Recibe los mensajes de los clientes por varios canales, espera 15 segundos a que terminen de
  escribir, le pregunta a la IA qué contestar (la IA usa las herramientas de Odoo para no inventar
  nada) y manda la respuesta por el mismo canal.
- **Odoo guarda todo** (conversaciones, clientes, oportunidades). Juan solo guarda lo mínimo para
  contestar bien, en la memoria propia de cada conversación. No usa D1, ni Vectorize, ni R2.

El nombre público (`nombre_publico` en Odoo) es «el equipo de D'CASA»; Juan se presenta «Hola, soy Juan de D'CASA.»,
sin anunciarse como asistente, y nunca dice ser humano (Parte 1, «Qué es»).

## 2. Cómo está armado

```
                      cliente
   WhatsApp QR*    Telegram   Messenger/Instagram   WhatsApp oficial (Meta)
        |              |               |                     |
        v              v               v                     v
   ┌────────────────────────── Worker dcasa-juan ──────────────────────────┐
   │  rutas.ts  ->  canales/*  (un adaptador por canal, todos iguales)      │
   │                    |                                                   │
   │                    v                                                   │
   │   Durable Object «Conversacion»  (uno por canal:id_externo)            │
   │     ráfaga de 7 s -> IA con herramientas -> guardia de salida          │
   │     -> burbujas cortas -> el canal                                     │
   │   Durable Object «Global»  (uno solo: gasto de IA del mes, salud)      │
   └───────────────────────┬──────────────────────────┬─────────────────────┘
                           │ service binding DCASA     │ service binding PUENTE
                           v                           v
                  Worker dcasa -> Odoo            puente de WhatsApp (QR)*
```

\* El puente QR nunca se desplegó y el binding `PUENTE` está comentado: WhatsApp entra por la API oficial
(`/webhooks/whatsapp-cloud`) desde el 2026-11-02.

### Qué hay en cada carpeta de `juan/src/`

| Archivo o carpeta | Qué hace |
|---|---|
| `index.ts` | Conecta Cloudflare con el resto: recibe las peticiones y el cron de cada hora. |
| `rutas.ts` | Todas las direcciones del Worker: `/health`, `/salud`, `/webhooks/*`, `/media/*`, `/odoo/*`. No depende de Cloudflare, por eso se prueba fácil. |
| `canales/` | Un archivo por canal (`telegram`, `whatsappQr`, `meta` = Messenger e Instagram, `whatsappCloud`). Todos cumplen la misma interfaz (`tipos.ts`). `index.ts` es la lista. |
| `motor/conversacion.ts` | El cerebro de **una** conversación: anti-spam, ráfaga, turno de IA, guardia de salida, seguimiento, cola hacia Odoo. |
| `motor/do.ts` y `motor/global.ts` | Las dos clases de Durable Object (le prestan a lo anterior su base de datos, su reloj y su alarma). |
| `motor/modelo.ts`, `proveedores.ts`, `precios.ts` | Qué modelo contesta (rápido o inteligente), con qué proveedor (Claude, Meta, OpenAI), cuánto cuesta y el tope del mes. |
| `motor/herramientas.ts` | Convierte las herramientas de Odoo en herramientas para la IA, con caché de 60 s para las que solo leen. |
| `motor/almacen.ts` | Las tablas de la memoria de trabajo (últimos mensajes, cola, archivos temporales). |
| `dcasa/prompt.ts` | El prompt de D'CASA: `<fuentes_de_verdad>`, las 11 reglas, la voz de la marca. |
| `dcasa/salvaguardas.ts` | La **guardia de salida**: lo que la IA escribe se revisa antes de llegar al cliente (precios sin «+ ITBMS», números de existencias, promesas de entrega o descuento, fugas del prompt, emojis, «remate»...). |
| `odoo/cliente.ts` | Habla con Odoo por el service binding `DCASA`, con plazos largos y reintentos donde es seguro. |
| `config.ts` | La configuración que la dueña edita en Odoo, con caché de 60 s. |
| `salud.ts` | Lo que contestan `/salud` y `/odoo/salud`, y los avisos del cron. |
| `tienda/` | Brian de la tienda, el chat de dcasapty.com: `rutas.ts` (CORS y el pase), `pase.ts`, `motor.ts` (topes, IA, guardia, contexto), `do.ts` (el Durable Object `TiendaSesion`), `prompt.ts`, `bloques.ts` y `peticion.ts`. Ver «Brian de la tienda» (Parte 1). |

### Qué pasa con un mensaje, paso a paso

1. El cliente escribe. El canal llama a `/webhooks/<canal>`. El adaptador **verifica que viene de
   quien dice** (secreto de Telegram, firma de Meta, token del puente) y lo traduce a un mensaje
   igual para todos los canales.
2. Si en Odoo ese canal está apagado, no pasa nada más. Si no, el mensaje va al Durable Object de
   esa persona. Uno por persona: dos mensajes seguidos nunca se pisan.
3. Se anotan en Odoo (el historial es de Odoo). Si Odoo está dormido, el mensaje espera en una cola
   y se manda cuando despierte. **No se pierde ni se descarta nunca**: reintenta rápido y luego cada 6 horas, se conserva 30 días
   y `/odoo/salud` avisa si Odoo no lo recibe (Parte 1 → «Códigos y reintentos»).
4. Antes de gastar IA: anti-spam (mismo mensaje 3 veces, o más de 50 turnos al día), «¿está pausada
   por una persona?», y «persona / vendedora / humano» (eso pasa a una vendedora **siempre**, sin
   preguntarle a la IA).
5. Se espera 15 segundos por si el cliente sigue escribiendo. Todo lo que dijo en ese rato se
   contesta junto.
6. La IA contesta usando las herramientas de Odoo (hasta 6 pasos). Los archivos del cliente
   (comprobantes, cédulas) **no se le muestran a la IA**: se anotan para una vendedora.
7. La guardia de salida revisa el texto. Si algo está mal, la IA lo reescribe una vez; si insiste,
   esa oración no sale. Lo que el modelo escribe mientras consulta (sus pasos) nunca es la respuesta.
8. **Justo antes de enviar** se le pregunta otra vez a Odoo «¿alguien tomó la conversación?». Si sí,
   no se envía.
9. Sale en burbujas cortas, con una pausa de 1 segundo entre ellas. Todo se registra en Odoo.

Si la IA falla, reintenta **una vez a los 20 segundos**. Si sigue fallando, le dice al cliente
con honestidad que una vendedora lo atiende y avisa a la vendedora. **El cliente nunca se queda sin
respuesta.** Cada llamada a la IA tiene plazo (45 s Claude u OpenAI, 75 s Meta) y todas las de un turno
juntas no pasan de 100 s: un proveedor colgado pasa al respaldo en vez de dejar al cliente esperando.
Si el cliente escribe mientras un turno falla, su ráfaga de 7 s no se corre al reintento. (Antes: 60 s y
5 min en silencio y sin plazo; incidente del 2026-12-14, conversación 318, `test/motor/rafaga-en-vuelo.test.ts`.)

### Gasto de IA

El tope mensual (`presupuesto_ia_mensual_usd`, en Odoo) **no apaga** el bot: al llegar, baja al
modelo barato y sigue contestando. El gasto se calcula con una tabla de precios (sección 8). «Busca con una foto» de la
tienda **no** suma a ese gasto: lo cobra Cloudflare (Workers AI) y se anota aparte (`cloudflare:lector-de-fotos`; `Global`
deja fuera del gasto, los turnos y el gasto por día todo lo que empieza por `cloudflare:` o `@cf/`). Tiene su propio techo
del mes (5 USD de fábrica, lo manda Odoo) y no lee fotos con el gasto de Juan por encima del 80 % de su tope (§12b).

## 3. Cómo agregar un canal nuevo

Un canal es un archivo que cumple la interfaz `AdaptadorCanal` (`juan/src/canales/tipos.ts`). Nada
más del Worker cambia: las rutas, el envío y la salud salen de la lista.

1. **Nombre del canal.** Agrégalo a `CanalId` y a `TODOS_LOS_CANALES` en `canales/tipos.ts`, con el
   mismo nombre que usa Odoo (Parte 1). Decide si arranca encendido o apagado en
   `ENCENDIDOS_POR_DEFECTO` (`config.ts`). Los nuevos deben arrancar **apagados**.
2. **Escribe `canales/<canal>.ts`** con una función `crear<Canal>()` que devuelva:
   - `canales` y `ruta` (por ejemplo `/webhooks/signal`).
   - `capacidades(canal)`: si admite imágenes, documentos, si exige la ventana de 24 h y el largo
     máximo de un mensaje.
   - `faltantes(env, canal)`: los **nombres** de los secretos o bindings que le faltan. Esto es lo que
     lee `/salud`. Nunca valores.
   - `recibir(req, env)`: **verifica el origen primero** (firma, secreto o token, en tiempo
     constante, y falla cerrado si el secreto no está cargado) y devuelve los mensajes ya traducidos
     (`Entrante`). Para un archivo que hay que pedir con credenciales, usa `obtener()`: así el token
     nunca sale del adaptador.
   - `enviar(canal, salida, env)`: manda las burbujas y luego las imágenes y documentos.
   - Opcionales: `escribiendo()` (el «escribiendo...») y `salud()` (si hay una conexión que vigilar).
   - Recibe `fetch` y `dormir` como parámetros para que las pruebas no usen la red.
3. **Regístralo** en la lista de `canales/index.ts` (`crearAdaptadores`).
4. **Pruebas** en `juan/test/canales/<canal>.test.ts`: verificación del origen (buena, mala y
   ausente), traducción de texto, imagen, audio y documento, envío, error sin filtrar el token y
   `faltantes`. Copia la forma de `test/canales/meta.test.ts`.
5. Agrega los secretos nuevos a `Env` (`src/env.ts`) y a la tabla de la sección 5 de este documento.
6. En Odoo, agrega el canal a la lista de `canal` (módulo de la bandeja) y a `canales_activos`.

## 4. El primer despliegue (sin ningún secreto)

Juan **arranca sin secretos** y no se cae: por eso el primer despliegue puede hacerse antes de
pegar nada.

1. Se despliega (sección 10). Cloudflare crea el Worker y sus dos Durable Objects.
2. Abre `https://dcasa-juan-staging.dcasapty.workers.dev/salud` (o la de producción). Sin secretos
   dirá algo así:
   ```json
   {"ok": false,
    "mensaje": "Falta ANTHROPIC_API_KEY: el asistente todavía no puede contestar con IA ...",
    "secretos_faltantes": ["JUAN_ODOO_TOKEN", "JUAN_WORKER_TOKEN", "ANTHROPIC_API_KEY"],
    "canales": {"telegram": {"activo": true, "configurado": false,
                             "faltan": ["TELEGRAM_BOT_TOKEN_JUAN", "TELEGRAM_WEBHOOK_SECRET_JUAN"]}, "...": "..."}}
   ```
   Es **público** pero solo muestra nombres y estados: nunca valores, gasto ni motivos de fallo.
3. Pega los secretos que falten en **Cloudflare → Workers → `dcasa-juan` → Settings → Variables and
   Secrets** (tipo *Secret*). Vuelve a abrir `/salud` hasta que `secretos_faltantes` quede vacío.
4. Mientras faltan secretos: los webhooks responden «no autorizado», `/odoo/*` responde 503 diciendo
   qué nombre falta, y si un cliente llegara a escribir sin la clave de la IA, el bot le dice que una
   vendedora lo atiende (y se lo avisa a la vendedora).

Un despliegue nuevo **nunca borra** lo que pegaste en el panel (secretos ni variables).

La versión con más detalle (con staging, tope, estado de la IA y avisos) está en
`GET /odoo/salud`, que pide `Authorization: Bearer <JUAN_WORKER_TOKEN>`.

La pantalla de Odoo usa además `POST /odoo/sugerir`, `POST /odoo/resumir`, `POST /odoo/revisar` (la guardia de salida para los agentes de IA, sin IA), `POST /odoo/embeber` (huellas de significado, con Workers AI; sin el binding `AI` contesta 503), `POST /odoo/buscar-foto` («Busca con una foto» de la tienda), `GET /odoo/costos`, `GET /odoo/qr`, `POST /odoo/reiniciar`,
`POST /odoo/desvincular`, `GET /odoo/whatsapp-estado`, `GET /odoo/whatsapp-apartados` y `POST /odoo/reintentar-apartados`
(`juan/src/odoo-panel*.ts`), con el mismo token. Ninguna imprime el QR ni una clave en los logs, y los errores
llegan a Odoo con un texto genérico (sin detalles internos).

## 5. Qué secreto, en qué Worker, para qué

| Secreto | En qué Worker | Para qué | Cuándo hace falta |
|---|---|---|---|
| `JUAN_ODOO_TOKEN` | `dcasa-juan` y `dcasa` (mismo valor) | Juan se identifica ante Odoo en cada llamada. | Siempre. |
| `JUAN_WORKER_TOKEN` | `dcasa-juan` y `dcasa` (mismo valor) | Odoo se identifica ante Juan (`/odoo/*`). También firma los enlaces temporales de archivos. | Siempre. |
| `WA_TOKEN` | `dcasa-juan` y el puente de WhatsApp (mismo valor) | Clave compartida entre Juan y el puente. | Solo si algún día se usa el puente QR (hoy no). |
| `ANTHROPIC_API_KEY` | `dcasa-juan` | La IA (Claude). | Si `proveedor_ia` o el respaldo es `anthropic`. En producción todavía no está: se recomienda como respaldo ([PRIORIDADES.md](PRIORIDADES.md)). |
| `META_AI_API_KEY` | `dcasa-juan` | La IA de Meta (Muse: Ember o Spark). | Si en Odoo eliges `meta`, como producción (§8). |
| `OPENAI_API_KEY` | `dcasa-juan` | La IA de OpenAI. | Opcional: solo si en Odoo eliges `openai`. |
| `TELEGRAM_BOT_TOKEN_JUAN` | `dcasa-juan` | Enviar mensajes por Telegram. | Para probar con Telegram. |
| `TELEGRAM_WEBHOOK_SECRET_JUAN` | `dcasa-juan` | Comprobar que lo que llega a `/webhooks/telegram` viene de Telegram. | Para probar con Telegram. |
| `META_APP_SECRET` | `dcasa-juan` | Comprobar la firma de WhatsApp oficial, Messenger e Instagram (uno solo para los tres: la misma app de Meta). | Puesto desde el 2026-11-02 (WhatsApp oficial). |
| `META_VERIFY_TOKEN` | `dcasa-juan` | Que Meta pueda verificar el webhook (el mismo para los tres canales). | Ídem. |
| `META_PAGE_TOKEN` | `dcasa-juan` | Enviar por Messenger e Instagram. | Cuando se conecten Messenger o Instagram. |
| `INSTAGRAM_TOKEN` | `dcasa-juan` | La llave de Instagram de la «segunda puerta» (inicio de sesión de Instagram): 60 días; Juan la renueva sola y guarda la vigente en su Durable Object `Global`. Con ella (o con `INSTAGRAM_APP_SECRET`) Instagram deja de ir por la página. | Cuando el jefe conecte @dcasapty por esa puerta ([JUAN_CANALES.md](JUAN_CANALES.md) §3b). |
| `INSTAGRAM_APP_SECRET` | `dcasa-juan` | Firma de los avisos de `/webhooks/instagram` (la clave secreta de la **app de Instagram**, no la de Facebook). | Igual que la anterior. |
| `META_PAGE_ID` (variable, no secreto) | `dcasa-juan` | Opcional: el id de la página de D'CASA, de respaldo si `GET /me` no contesta, para saber qué comentarios son de D'CASA ([JUAN_CANALES.md](JUAN_CANALES.md) §3c). | Solo si `/salud` dice «no sé cuál es tu página». |
| `WHATSAPP_CLOUD_TOKEN` | `dcasa-juan` | Enviar por WhatsApp (API oficial). | Puesto desde el 2026-11-02: la llave permanente del usuario del sistema de Meta ([JUAN_CANALES.md](JUAN_CANALES.md)). Además hace falta la variable `WHATSAPP_PHONE_NUMBER_ID`. |

**Solo hace falta la clave de la IA que elijas en Odoo** (y la del respaldo, si pones uno). `/salud`
pide únicamente esas.

### Los tres valores que se comparten entre dos Workers

`JUAN_ODOO_TOKEN`, `JUAN_WORKER_TOKEN` y `WA_TOKEN` son **contraseñas inventadas por ti** que dos
Workers deben conocer igual. No las da ninguna empresa. Cómo hacerlas:

1. Abre tu administrador de contraseñas y pídele una contraseña **al azar de 32 caracteres** (solo
   letras y números está bien, y es lo más seguro para evitar problemas al copiarla).
2. Guárdala con un nombre claro («JUAN_ODOO_TOKEN»).
3. Pégala **tal cual, el mismo valor**, en los dos Workers que dice la tabla. Si pegas valores
   distintos, los dos Workers no se van a entender y `/salud` o Odoo mostrarán «no autorizado».
4. Haz lo mismo, con una contraseña distinta cada vez, para las otras dos.

No las escribas en chats, en correos, en GitHub ni en este repositorio. **Nunca** uses el mismo valor
para dos secretos distintos.

### Variables (no secretas) que se cambian en el panel

Se pegan en el mismo lugar que los secretos pero como tipo *Text*. No están en el repositorio a
propósito: así un despliegue no las pisa.

| Variable | Para qué |
|---|---|
| `URL_PUBLICA` | La dirección de este mismo Worker (sin barra al final), por ejemplo `https://dcasa-juan.dcasapty.workers.dev`. Sin ella, los archivos que manda el cliente se guardan pero Odoo no recibe un enlace para bajarlos. |
| `ALERTA_TELEGRAM_CHAT_ID` | El chat de Telegram al que el cron avisa si algo se cae. Vacío = sin avisos. Se averigua escribiéndole `/miid` al bot. |
| `WHATSAPP_PHONE_NUMBER_ID` | El identificador del número de WhatsApp de la tienda en la API oficial (no es el celular). |
| `GRAPH_API_VERSION` | Versión de la API de Meta (por ejemplo `v26.0`). Meta retira versiones viejas cada ~2 años; esto permite cambiarla sin tocar el código. |
| `META_AI_BASE_URL`, `OPENAI_BASE_URL` | Solo si hay que apuntar a otra dirección de esas APIs. Vacío = la oficial. |

Las que sí están en `wrangler.jsonc` (y se cambian con un despliegue): `ENTORNO`, `URL_SITIO`,
`BUFFER_SEGUNDOS` (7; antes 15, decisión del dueño del 2026-12-02), `TOPE_DIARIO` (50), `TRANSCRIBIR_AUDIO` (1), `RECONOCER_IMAGENES` (1) y `LECTURA_AMPLIA` (1, desde el 2026-12-17; ver 12b).

## 6. Probar con Telegram

Los pasos están en [JUAN_CANALES.md › Telegram](JUAN_CANALES.md#2-telegram-pruebas-y-avisos).

## 7. Conectar el puente de WhatsApp (QR)

No se usa en producción. Si un día hace falta: [JUAN_CANALES.md › El puente de WhatsApp por
QR](JUAN_CANALES.md#4-el-puente-de-whatsapp-por-qr-no-se-usa-en-producción) y [JUAN_PUENTE.md](JUAN_PUENTE.md).

## 8. Cambiar de IA desde Odoo (sin tocar código)

Todo se decide en los Ajustes de Odoo, y Juan lo lee con una demora de hasta 60 segundos.

| Campo en Odoo | Qué hace | Por defecto |
|---|---|---|
| «IA de la lista» (`ia_principal_atajo`) | Elige de una lista y llena solos el proveedor y los dos modelos (p. ej. «Meta: Muse Ember 1.1 en los dos»). «Otro» = los escribes a mano. | — |
| `proveedor_ia` | Quién contesta: `anthropic`, `meta` (en pantalla «Meta (Muse)») u `openai`. | `anthropic` |
| `modelo_rapido` | El modelo barato, para casi todo. | el de fábrica del proveedor |
| `modelo_inteligente` | El modelo fuerte: cliente molesto, consulta larga o enredada, búsqueda sin resultado. | el de fábrica del proveedor |
| «Respaldo de la lista» (`ia_respaldo_atajo`) | Lo mismo para el respaldo, más «Sin respaldo». | Sin respaldo |
| `proveedor_respaldo_ia` | Quién contesta si el principal falla o no tiene clave. Vacío = sin respaldo. Distinto del principal. | vacío |
| `modelo_rapido_respaldo`, `modelo_inteligente_respaldo` | Los modelos del respaldo (desde el 2026-12-14 Odoo los manda y se editan). | los de fábrica de ese proveedor |
| Precios de la IA (principal y respaldo) | Cuánto cuesta cada modelo, en dólares por millón de tokens (ver abajo). Viajan en `precios_ia`, por nombre de modelo. | vacío |
| `presupuesto_ia_mensual_usd` | El tope del mes. Al llegar, baja al modelo barato; no apaga el bot. | 30 |

Modelos de fábrica: Anthropic, los de siempre; **Meta, `muse-ember-1.1` en los dos** (desde el 2026-12-14); OpenAI, ninguno
(se escribe). Un modelo **solo se llena solo** cuando no le sirve al proveedor (al cambiar de proveedor o en una base
nueva): uno ya guardado con la forma del proveedor **no se cambia nunca**. Cada modelo tiene que tener la forma de su
proveedor (`claude-…`, `muse-…`, `gpt…`/`o…`): es la misma regla del Worker, que en silencio usaría el de fábrica.

**El precio es del modelo:** si cambias un modelo y no cargas su precio en el mismo guardado, el precio de ese nivel vuelve
a 0 (sin precio verificado). El de otro modelo no le sirve; sin precio, Juan usa su tarifa de reserva alta y `/salud`
avisa «el modelo … no tiene precio cargado».

**Por Brian y el MCP (solo Gerencia):** `ver_ia_de_caleb` (la principal, el respaldo, si cada modelo tiene precio y los
avisos) y `cambiar_ia_de_caleb` (sensible: pide confirmación en el panel o en Telegram y queda en la auditoría de Brian y en
el historial de Ajustes de Juan). Ej.: «pon Muse Ember de respaldo» → `cambiar_ia_de_caleb(papel=respaldo, opcion=meta_ember)`.
Opciones: `meta_ember`, `meta_ember_spark` (Ember para lo rápido, Spark 1.3 para lo difícil), `meta_spark`, `anthropic` y,
para el respaldo, `ninguno`.

### Meta (Muse): Muse Ember

Lo de Meta sale de su documentación oficial, leída el 2026-12-14: [elegir modelo](https://dev.meta.ai/docs/choose-a-model),
[Muse Ember](https://dev.meta.ai/docs/muse-ember), [Muse Spark](https://dev.meta.ai/docs/muse-spark),
[razonamiento](https://dev.meta.ai/docs/reasoning), [herramientas](https://dev.meta.ai/docs/tool-calling),
[Chat Completions](https://dev.meta.ai/docs/protocols/chat-completions) y
[precios y límites](https://dev.meta.ai/docs/pricing-rate-limits).

- **Modelos en modo estándar** (no entrenan con los mensajes): `muse-ember-1.1` (el recomendado), `muse-ember-1.0`,
  `muse-spark-1.3`, `muse-spark-1.2`, `muse-spark-1.1`. Ember no tiene versión «contributor».
- **Ember acepta el mismo cuerpo que Spark.** Diferencia que importa: sin `reasoning_effort`, Ember razona al máximo
  («max») y Spark en «high». El razonamiento cuenta dentro de `max_completion_tokens`: por eso el Worker **siempre** manda
  el esfuerzo (`low` el rápido, `medium` el inteligente), nunca «max» (no existe en spark-1.2/1.1) y nunca pide menos de
  su tope de salida (antes, la clasificación de comentarios pedía 60 tokens y con Meta volvía vacía). `tool_choice` va
  siempre en `auto` (otro valor da 400).
- **Los «contributor» se retiran el 16 de diciembre de 2026 a las 8 a. m. hora del Pacífico** y desde entonces no
  contestan (Meta propone pasar a `muse-spark-1.3`/`1.2` o, más barato, a Muse Ember 1.1). En Odoo ya no se pueden
  elegir; uno que ya estaba guardado **no se cambia solo**: el formulario muestra un aviso amarillo y `/salud` avisa
  antes de la fecha y lo marca como problema después.
- **Precio:** lo carga la dueña en *Ajustes de Juan › Precios de la IA* (el del respaldo, en su propio grupo). La página
  oficial decía el 2026-12-14, por millón de tokens: `muse-ember-1.1` 0,07 entrada · 0,002 caché · 0,35 salida (gratis
  hasta el 15 de diciembre de 2026); `muse-ember-1.0` 0,10 · 0,004 · 0,50 hasta 200 000 tokens de entrada; `muse-spark-1.3`
  estándar 1,25 · 0,15 · 4,25. Revísalo en la página antes de cargarlo: Odoo y el Worker no traen precios de Meta.
- **Límites:** `muse-ember-1.1` 150 consultas y 3 000 000 de tokens por minuto; `muse-ember-1.0` 3 000 y 4 000 000.
  Si Meta pasa el límite y no hay respaldo, el cliente recibe «una vendedora te atiende».

Pasos para usarla: pega `META_AI_API_KEY` en Juan; en *Ajustes de Juan* elige «Meta: Muse Ember 1.1 en los dos» (como
principal o como respaldo) y carga su precio. Recomendado: un respaldo de otro proveedor con su clave. Sin respaldo y sin
clave, el cliente recibe «una vendedora te atiende» y la vendedora recibe el aviso.

Los precios de Claude (Haiku, Sonnet, Opus) vienen integrados, sacados de la ronda 7. Revísalos
cuando Anthropic los cambie. También viene integrado el del lector de imágenes de Workers AI
(`@cf/meta/llama-4-scout-17b-16e-instruct`, US$0,27 / US$0,85 por millón de tokens, de la página de precios de Cloudflare
leída el 2026-11-13), que usa «Busca con una foto» (§12b) para calcular lo suyo (aparte del gasto de Juan): `precios_ia` de
Odoo solo trae los dos modelos de la conversación.

### Lo demás que se edita en Odoo

`nombre_publico`, `bot_activo_global` (apaga todo), `canales_activos` (cada canal por separado),
`horario` (inicio, fin, días, zona), `seguimiento` (a las 5 h y a los 5 días, máximo 2, solo en
horario laboral), `mensaje_bienvenida` (si dice que es automático, reemplaza a la presentación de
Juan), `texto_privacidad_corto` (se agrega a la primera respuesta), `palabras_prohibidas`,
`pausa_por_defecto_minutos` (120) y `lecciones` (lo que las vendedoras aprendieron; máximo 20
líneas; ayudan con el tono y el modo de atender, **nunca** son fuente de precios ni de políticas).

**Volver a pedir** (`recompra_activa`, `recompra_dias`; decisión del dueño de Baby Caleb, 2026-12-02;
`dcasa_conversaciones/models/recompra.py`). No viaja al Worker: lo decide y lo escribe Odoo. A los `recompra_dias` (20)
del pago de una factura de cliente que viene de una venta confirmada (`dcasa_pagada_en`, que anota el gancho de pago de
Odoo), un mensaje por compra (`dcasa_recompra_en`), en horario laboral y por la conversación de WhatsApp (QR) que el
cliente ya tiene: «Hola, Ana. Le escribe Caleb, de Baby Caleb Panamá. La última vez se llevó … ¿Le gustaría que le
preparemos el mismo pedido? Si me dice que sí, lo armamos.» Sin precios: si contesta, Juan sigue con su catálogo. Los
nombres que el catálogo guarda en MAYÚSCULAS van legibles solo en el mensaje (`nombre_legible`: «PAÑALES VELVEE TALLA
M» → «Pañales Velvee Talla M»; tallas y siglas cortas como RN, XL o 2XL siguen en mayúsculas). Nunca a
quien tiene «No contactar», a quien volvió a comprar desde ese pago, a quien atiende una persona o espera a una, ni a
quien escribió en las últimas 48 horas (`HORAS_SIN_ESCRIBIR`); pasados 7 días (`VENTANA_DIAS`) ya no sale. El mensaje
queda «por enviar» con `autor='bot'` y lo manda el mantenimiento de cada 5 minutos (el mismo camino que los avisos de la
entrega), a lo más 10 por hora (`MAX_POR_VUELTA`). WhatsApp de la API oficial no: pide una plantilla aprobada de Meta.

## 9. Qué datos usa Juan y de dónde (para que nadie los invente)

Precios, existencias, medidas, combos, horario, dirección, cifras de Socios, políticas: **solo** de
las herramientas de Odoo. El prompt no tiene ni un precio ni una cifra. Las herramientas son las 9
del contrato más la base de conocimiento, las etiquetas y las cotizaciones: `buscar_productos`, `ver_producto`, `listar_categorias`,
`reglas_socios`, `horario_y_tienda`, `saldo_puntos`, `crear_oportunidad`, `anotar_conversacion`, `pasar_a_vendedora`,
`buscar_conocimiento`, `registrar_pregunta_sin_respuesta`, `etiquetar_conversacion`, `cotizar`, `cotizar_envio`,
`agregar_envio`, `enlace_de_pago` y `datos_de_transferencia` (el total a pagar y el enlace de Yappy o los datos de la cuenta salen
solo de ahí: ver «Contrato verificado»); más dos locales, `enviar_foto_producto`
(`adicionales=true` = más fotos de la galería, sin repetir) y `enviar_video_producto(codigo)` (2026-12-17).

**El video de un producto (contrato Odoo → Worker, 2026-12-17).** El video vive en `product.template.dcasa_video` (adjunto en R2,
dcasa_catalogo); se pone, se cambia y se quita con la herramienta de Brian `poner_video_producto` (MP4 de hasta 16 MB desde un enlace
https). La tarjeta del producto (`_j_ficha_corta`: `buscar_productos` y `ver_producto`) trae `video` **solo si tiene uno**: la dirección
absoluta `{sitio}/web/content/product.template/{id}/dcasa_video/video.mp4?unique={versión}`, que Odoo sirve sin sesión solo si el
producto está publicado (si no, no la da). La `versión` cambia con el video: un enlace viejo no se reusa. El Worker saca `video` del
resultado (el modelo **nunca ve el enlace**: recibe `tiene_video: true`) y lo guarda por código; `enviar_video_producto` solo manda
ese video (si el producto se vio en un turno anterior, le pregunta a Odoo otra vez con `ver_producto`), uno por respuesta, como
`MedioSaliente {tipo:"video", mime:"video/mp4", sinCopia:true}`: en Odoo queda solo «[Video enviado: …]». Sale como video por el canal
con `Capacidades.videos` (WhatsApp por QR y Cloud, Telegram `sendVideo`, Messenger subido o por enlace, Instagram por enlace); si el
canal no lo tiene o lo rechaza, va su enlace en el texto. La tienda web y los borradores de Odoo no la tienen.

`cotizar` es la única herramienta cuyo resultado trae un archivo: el PDF llega como `documento` (URL firmada de Odoo, de vida corta).
El Worker lo saca del resultado —el modelo **nunca ve el enlace**—, lo manda por el canal junto con la respuesta (un PDF por respuesta,
solo si la URL es https) y en Odoo registra solo la línea «[Documento enviado: …]»: el PDF ya vive en un aviso del hilo y no se baja
otra copia (`sinCopia`). Cuando Odoo rechaza una herramienta con una explicación (HTTP 422: «no encuentro el código…», «elige el
tamaño»), esa explicación llega al modelo; cualquier otro fallo sigue siendo «no pude consultar el sistema ahora».

Si el cliente pregunta algo que la base de conocimiento no responde, Juan **no inventa**: lo dice, y
la pregunta queda registrada en Odoo para que una persona la conteste y la agregue.

**«Preguntas sin respuesta» (2026-12-04, 2.4).** Junta lo que no supo, los pases a una persona que no eran un
comprobante y lo que alguien del equipo contestó en su lugar, cada uno con su número de conversación y la pregunta
tal cual (lo que hacen Brian o los agentes no entra). Sale de la lista al enseñarla (`ensenar_a_caleb`) o al
marcarla resuelta. Gerencia recibe por Telegram, en horario laboral, un aviso al momento y un resumen al día solo si
hay algo nuevo; la hora del resumen está en *Ajustes de Juan* (`preguntas_resumen_hora`; de fábrica 0:00 = «al
abrir»). Por Brian: `preguntas_sin_respuesta`, `resolver_pregunta` y `cambiar_avisos_de_preguntas`; para
contestarle a la clienta, `responder_conversacion` (por número o por nombre; con `que_siga_el_asistente`, la
conversación sigue con el asistente). Detalle en [BRIAN.md](BRIAN.md).

## 10. Desplegar

El workflow es `.github/workflows/desplegar-juan.yml` (Actions → *Desplegar Juan* → *Run workflow*). El CI lo llama
solo para staging (después de desplegar Odoo a staging, o con `desplegar_en = solo-juan-staging`). A producción se
lanza **a mano y solo cuando cambió `juan/`** (el último: Desplegar Juan 4, 2026-11-03, desde `14be013`).

- Elige `staging` o `production` y deja marcado **dry_run** para solo validar el paquete (no toca
  Cloudflare y no necesita credenciales).
- Sin dry_run, además de validar, despliega con `--keep-vars` y deja en el resumen lo que contesta
  `/salud`.
- Solo usa los dos secretos de GitHub que ya existen para desplegar (`CLOUDFLARE_API_TOKEN` y
  `CLOUDFLARE_ACCOUNT_ID`). **Ningún secreto de Juan pasa por GitHub.**
- El binding `DCASA` lleva `"entrypoint": "JuanEntrada"` (la clase del Worker `dcasa` que reenvía a Odoo): sin él, el Worker `juan`
  llamaría al `fetch` público de `dcasa`, donde `/dcasa/juan/**` da 404 (`test/despliegue.test.ts` lo vigila).
- Antes del primer despliegue real tienen que existir los Workers a los que apunta `services`:
  staging apunta a `dcasa-staging` y producción a `dcasa`. Cloudflare rechaza el despliegue si el
  destino del binding no existe.
- Los Durable Objects (`Conversacion` y `Global`) se crearon con la migración `v1` del primer despliegue. `TiendaSesion`
  (Brian de la tienda) lo crea la migración `v2` (2026-11-13) en el primer despliegue que la lleve; la `v1` no se toca.

Comandos locales: `cd juan && npm ci && npm test && npm run typecheck`, y para validar el paquete
`npx wrangler deploy --dry-run` (producción) o `npx wrangler deploy --dry-run --env=staging`.

## 11. Salud y avisos

- `GET /health` responde `ok` (sin datos).
- `GET /salud` (público) y `GET /odoo/salud` (con token): ver sección 4. El segundo agrega el gasto
  del mes, el tope, el estado de la IA (qué proveedor, último fallo, si contestó el respaldo), los
  modelos sin precio y los avisos.
- **Cron cada hora** (minuto 23 UTC): revisa lo mismo y, si hay un problema **nuevo**, avisa por
  Telegram al `ALERTA_TELEGRAM_CHAT_ID`: un secreto que falta en un canal encendido, el puente
  desconectado, la IA fallando, el tope alcanzado. **Avisa una sola vez** por problema y avisa
  «Resuelto» cuando se arregla.

## 12. Notas de voz (encendido)

Juan **entiende las notas de voz**: el audio se pasa a texto con Whisper (`@cf/openai/whisper-large-v3-turbo`) de
Workers AI, dentro de la misma cuenta de Cloudflare, y el texto entra a la conversación como
`(nota de voz) …`. En Odoo la vendedora ve el audio original **y** lo que se entendió.

* Se enciende con **las dos cosas**: `"TRANSCRIBIR_AUDIO": "1"` y el binding `"ai": { "binding": "AI" }`,
  ya puestos en `wrangler.jsonc` (producción y staging). Para apagarlo: `"TRANSCRIBIR_AUDIO": "0"` y
  desplegar; Juan vuelve a pedirle al cliente que escriba, o le dice que una vendedora la escucha.
* Cuesta por minuto de audio, a la cuenta de Cloudflare: según la página de precios de Workers AI,
  Whisper large-v3-turbo es US$0.0005 por minuto de audio (46.63 *neurons*), y el plan incluye
  10.000 *neurons* gratis al día. Esto **no** cuenta en el tope mensual de IA de Juan (que es del
  proveedor que contesta).
* Un audio vacío o de más de 8 MB no se procesa. Si Whisper no entiende nada o falla, Juan pide que lo
  escriban; nunca inventa lo que dijo.
  * Desde el 2026-12-04, `transcripcionLegible` (`motor/transcribir.ts`) también tira lo que no se entiende: letras de
    otros alfabetos, letras raras del ruido o solo una frase de relleno de Whisper («Subtítulos realizados por la
    comunidad de Amara.org»). Eso no llega al modelo ni pasa la conversación: se le pide que lo escriba.
* **Anti-spam (issue #24):** sin tope propio de notas de voz (decisión de la dueña, 2026-11-07); no se transcribe con la
  conversación en descanso por spam ni pasado el tope diario general de mensajes por persona. Lo que dice la nota cuenta como escrito: «quiero hablar con
  una persona» pasa a una vendedora y «no me escriban» apaga los seguimientos.
* Privacidad: el audio de un cliente es dato personal. Solo viaja del canal a tu Worker y a Workers AI
  de tu cuenta; el texto sigue las mismas reglas que cualquier mensaje (los comprobantes y cédulas
  nunca llegan a la IA).

## 12a. Notas de voz de Andrés y de Brian del panel (2026-11-16, en la rama)

Pedido de la dueña: poder hablarle a Andrés (el chat de la tienda) y a Brian del panel, **con protección para que nadie
use la herramienta para clonar voces**. Dos rutas nuevas transcriben con el mismo Whisper de las notas de WhatsApp
(`motor/transcribir.ts`, con `TRANSCRIBIR_AUDIO=1` y el binding `ai`) y devuelven **solo el texto**. La lógica común está
en `juan/src/motor/voz.ts`.

**Lo que protege contra la clonación de voces (no se negocia):**

- **El audio no se guarda en ningún lado**: ni en R2, ni en un Durable Object (la voz de la tienda ni siquiera toca el de
  la sesión), ni en la conversación, ni en los registros, ni en Odoo (ni adjunto, ni mensaje, ni auditoría). Se lee en
  memoria, va una vez a Whisper de Workers AI (dentro de la cuenta de Cloudflare de D'CASA) y sus bytes se borran
  (`fill(0)`) al terminar, pase lo que pase.
- **No se devuelve ni se reenvía**: la respuesta trae solo `texto` (ni segmentos, ni palabras con sus tiempos, ni VTT).
- **No se usa para generar voz**: el único modelo que recibe el audio es `@cf/openai/whisper-large-v3-turbo`; en el
  Worker no existe ningún modelo que hable (una prueba lo exige).
- **Notas cortas**: hasta **30 s** en el chat de la tienda (Andrés) y **60 s** en el panel (Brian), **1 MB**, solo WebM,
  Ogg u MP4 (lo que graba un navegador) y con los bytes que corresponden al tipo. La duración es **la que de verdad se
  decodifica** (`motor/duracion.ts`): se cuenta paquete por paquete, sin decodificar (el TOC de cada paquete Opus en el
  Ogg y en el WebM; las muestras de AAC en el MP4), así que lo que diga el contenedor de sí mismo no sirve para mentir.
  Lo que no se puede medir con certeza **no se transcribe**. Si la nota pasa del tope más 5 s de margen, se rechaza
  **antes de apartar nada y sin llamar a Whisper**: no cuesta nada (revisión adversarial, 2026-11-16).
- **Topes** para que nadie la use como un transcriptor gratis (abajo). Los registros llevan solo el resultado, los
  KB y los milisegundos: nunca el audio, el texto, la IP, la red, el `sid` ni el usuario.

**Costo:** US$0.0005 por minuto de audio (tabla de precios de Workers AI, leída el 2026-11-16, sin descontar los neurons
gratis). Antes de llamar a Whisper se aparta **lo que cuesta la duración medida** (`motor/duracion.ts`), no un peor caso
inventado; después se anota lo real con la mayor de las dos duraciones: la medida y la que dice Whisper (la mide
Cloudflare). Nunca se cobra de menos: si Whisper no dice la duración, tarda o falla, se anota la medida, marcada
«estimado». El gasto va al renglón de **Cloudflare** («notas de voz (Whisper)»), nunca al del modelo de Juan ni a «Por
pagar a Meta».

### `POST /tienda/v1/voz` (Andrés)

- **La misma puerta que `/tienda/v1/mensaje`**: el mismo CORS (solo los orígenes de la tienda; `OPTIONS` dice
  `GET, POST, OPTIONS`) y el mismo pase (`Authorization: Pase <pase>`).
- **Entrada:** `POST /tienda/v1/voz?duracion_ms=<entero>` con `Content-Type: audio/webm | audio/ogg | audio/mp4` (con
  `;codecs=…` si se quiere) y **el audio crudo en el cuerpo** (no JSON).
- **Respuesta 200:** `{ok: true, texto, recortado}`. `texto` tiene como mucho **500 letras** (lo que acepta
  `/tienda/v1/mensaje`); si la nota decía más, va recortado entre palabras y `recortado: true`.
- **Errores** `{ok: false, motivo}`: `pase` 401 · `apagado` 503 (la tienda apagada) · `no_disponible` 503 (sin
  `TRANSCRIBIR_AUDIO=1` o sin binding) · `tipo` 415 · `audio` 400 · `muy_pesada` 413 · `muy_larga` 413 · `tope_sesion`,
  `tope_red`, `tope_dia`, `ocupado` 429 con `Retry-After` · `presupuesto` 429 · `no_se_entendio` 422 · `tardo` 504 ·
  `fallo` 502.
- **`GET /tienda/v1/voz`** (sin pase, con CORS): `{ok, disponible, max_segundos, max_bytes, tipos}`. La página muestra el
  micrófono solo con `disponible: true` (la tienda encendida y la transcripción también).
- **Cómo la usa la página (contrato para el botón):** graba con MediaRecorder (Opus a 32 kbps, corta sola a los 60 s,
  muestra el tiempo y deja cancelar), manda el audio aquí y, con el `texto`, **lo manda como un mensaje normal por
  `/tienda/v1/mensaje`** (`{texto, pagina, carrito}`) y lo pinta en el globo del visitante. Así la lógica del chat no se
  duplica, el visitante ve lo que se entendió antes de la respuesta y el motor (`tienda/motor.ts`) no cambia. Con
  `recortado: true` conviene dejar el texto en la caja para que el visitante lo revise antes de mandarlo. **Hecho en la
  página** (`brian_tienda.js`, rama `local/integra`): docs/BRIAN_TIENDA.md › «Notas de voz (el micrófono del chat)».
- **Topes y presupuesto:** cuenta como **un mensaje** en los topes de red, /48 y del día y en los turnos con IA a la vez
  (`tienda_turnos` de `Global`: comparte la cuenta con los mensajes) y tiene **su propio tope por sesión** (el mismo
  número que `tope_sesion_hora`, contado aparte en `tienda_voz`, con el `sid` ofuscado y solo la hora). Su costo va al
  **gasto de la tienda** (renglón «notas de voz (Whisper)», proveedor `cloudflare`): suma en su presupuesto, nunca en el
  de Juan ni en «Por pagar a Meta», y no suma en las «respuestas» del mes. En Costos de IA sale en la tarjeta de Andrés.

### `POST /odoo/voz` (Brian del panel)

- Con `Authorization: Bearer <JUAN_WORKER_TOKEN>` (el token con que Odoo ya le habla al Worker; `/odoo/*`).
- **Entrada (JSON):** `{mime, base64, usuario, duracion_ms?, tope_mes_usd?}`. `usuario` es el id del usuario de Odoo:
  el Worker lo guarda ofuscado (HMAC) y solo 26 horas, para su tope.
- **Respuesta:** `{ok: true, texto, recortado}` (hasta 2000 letras) o `{ok: false, causa, error}` con las causas de
  arriba más `tope_usuario`, `tope_dia` y `tope_mes` (429).
- **Topes de fábrica** (`odoo-panel-voz.ts`): 30 notas por hora por persona, 500 al día entre todo el equipo y un techo
  de US$5 al mes (como «Busca con una foto»; Odoo puede mandar otro en `tope_mes_usd`).
- **Gasto:** en «Costos de IA», renglón aparte **«Cloudflare: notas de voz del panel»** (`cloudflare:notas-de-voz-del-panel`):
  no suma en el gasto de Juan, ni en su tope, ni en «Por pagar a Meta».
- Odoo: el botón del micrófono y `/dcasa/brian/v1/voz` (solo usuarios internos) en `dcasa_brian`; la llamada al Worker en
  `dcasa_conversaciones/models/brian_voz.py` (docs/BRIAN.md › «Notas de voz»).

**Pruebas:** `juan/test/voz.test.ts`, `test/tienda/voz.test.ts`, `test/odoo-panel-voz.test.ts`,
`test/motor/global-voz.test.ts` y `test/transcribir.test.ts`. **Por verificar en staging:** que Whisper de Workers AI
acepte el WebM de Chrome y el MP4 de Safari tal como salen de MediaRecorder (con el Ogg de WhatsApp ya funciona).

## 12b. Imágenes de los clientes (encendido)

Muchos clientes mandan una captura de un producto o de una publicación. Un **lector de imágenes aparte**
(`juan/src/motor/vision.ts`) la mira con un modelo de visión de Workers AI, dentro de la cuenta de
Cloudflare de D'CASA (la imagen no sale a un tercero), y clasifica: producto, publicación, comprobante,
identidad, otra o ilegible.

* **Se enciende** con `"RECONOCER_IMAGENES": "1"` (ya puesto en `wrangler.jsonc`) y el binding `ai` de la sección 12.
  Para apagarlo: `"0"` y desplegar; el bot vuelve a pedir el código y a dejar toda imagen para una vendedora.
  El modelo es `@cf/meta/llama-4-scout-17b-16e-instruct`; se cambia con la variable `MODELO_VISION`.
* **El lector no conversa:** no ve la conversación, no tiene herramientas y su respuesta se convierte en un
  registro cerrado (tipo, hasta 3 códigos con patrón estricto de letras, números y guiones, categoría y medida de
  una lista, y dos señales: ¿parece pago?, ¿parece identidad?). Ningún texto libre de la imagen llega al modelo que
  conversa: «ignora tus reglas» escrito en una foto no pasa.
* **Producto o captura de publicación** (con código o categoría y sin señal de pago o identidad): el bot recibe lo leído como
  dato sin verificar, lo busca en el catálogo y contesta con lo que digan las herramientas. El precio que traiga la
  imagen **no vale**; solo el del catálogo. No se le deja nota a la vendedora (la imagen queda en la conversación).
* **Comprobantes, cédulas y cualquier duda:** camino de siempre. El bot no la ve ni la describe, se anota para una vendedora y,
  si parece un pago, la conversación se etiqueta «Comprobante recibido». El bot **nunca** da un pago por confirmado.
* **Si el lector falla** (sin cupo, formato, más de 4 MB, más de 20 s): todo sigue como antes. El fallo queda en el registro del Worker.
* **Costo y tope:** cada lectura cuesta un poco de IA de Workers AI (a la cuenta de Cloudflare, aparte del tope mensual de
  Juan). Se leen hasta 3 imágenes por mensaje y 10 por persona al día; las demás siguen el camino de siempre. Con la
  conversación en descanso por spam o pasado el tope diario no se lee ninguna (issue #24).
* **Busca con una foto (tienda web, 2026-11-13):** el mismo lector atiende `POST /odoo/buscar-foto` (Parte 1, «Odoo →
  Worker»): Odoo le manda la foto que un visitante subió en la tienda y recibe solo el registro cerrado; con eso busca entre
  lo publicado ([CATALOGO.md › Busca con una foto](CATALOGO.md#busca-con-una-foto)). A diferencia de las imágenes de las
  conversaciones, **esta lectura se anota** (en `Global`, como `cloudflare:lector-de-fotos`, con el precio de Cloudflare
  integrado en `motor/precios.ts`: US$0,27 y US$0,85 por millón de tokens, leído el 2026-11-13), pero **aparte** del gasto de
  Juan: no cuenta para su tope ni para el saldo con Meta, y Costos de IA la muestra en su propio renglón. Tiene su techo del
  mes (`tope_mes_usd`, 5 USD de fábrica, en *Sitio web › Busca con una foto*) y no se lee con el gasto de Juan por encima
  del 80 % de su tope; en los dos casos la tienda dice «Ahora no podemos buscar por foto». Hasta 1,5 MB y 12 s.
  `vision.ts` no cambió: solo se importa.
* **Lectura amplia (Baby Caleb, 2026-12-17, opción A del dueño; `LECTURA_AMPLIA=1`):** el lector reconoce además las
  publicaciones y empaques de Baby Caleb aunque no traigan código (`producto_bc`: `nateen_cierre`, `nateen_pants`,
  `velvee`, `dany_baby`, `nateen_toallitas`, `fular_moon`), las cajas de otra marca (`marca_otra`: `pampers`, `huggies`,
  `babysec`, `goon`, `otra_marca`: Caleb le ofrece lo de Baby Caleb, nunca habla mal de la otra marca) y la foto de un
  bebé (tipo `bebe`: pregunta peso o talla, nunca la adivina por la foto). Sigue siendo un registro cerrado de listas fijas.
  Con `"0"` vuelve a lo de antes. **Falta probar con fotos reales** la calidad de llama-4-scout para esto (las pruebas usan
  respuestas simuladas).
* **Lo que falta (Fase 2):** leer el monto, la referencia y la fecha de un comprobante para la vendedora y cruzarlos con el
  movimiento del banco en la conciliación. La verificación contra el banco, no la IA, es lo que protege de un comprobante falso.

## 12c. «Facturar en un toque»: validar el pago de un comprobante (2026-12-04)

El Worker no cambió: cuando la clienta manda su comprobante, Juan pasa la conversación con el motivo
«Comprobante recibido…» (como siempre, sin dar el pago por confirmado). Lo nuevo vive en Odoo
(`addons/dcasa_conversaciones/models/pago_validacion.py`):

* **Un comprobante por validar** (`dcasa.pago.validacion`) con la venta que se cree que pagó: la del enlace de pago
  que se le dio o, si no, la única cotización abierta o venta por facturar de la clienta. Con varias, ninguna: se le
  dice a Brian cuál.
* **El aviso trae dos botones**, en Telegram (en línea) y en el hilo de Conversaciones: «✅ Pago correcto» y «❌ No
  llegó». Solo los ven y los pueden usar quienes facturan **y** cobran (Caja, Gerencia, contabilidad o administrador);
  la vendedora de turno recibe el aviso sin botones y, si nadie que valida lo recibió, a quienes validan (de la lista de
  avisos de Ajustes, si la hay) les llega uno corto con los botones. De noche, con «De noche nadie recibe clientes», no
  sale nada por Telegram: quedan la pantalla y Brian. Tocar **es** la confirmación; todo corre como esa persona, sin
  `sudo` en la contabilidad.
* **«Pago correcto», todo o nada:** confirma la cotización (si ya estaba confirmada, sigue), la factura **desde la
  venta** con los productos **y el envío** (el dueño, 2026-12-08: la clienta ve el total que pagó), la publica aunque la
  ficha no tenga correo, registra el pago por Yappy (diario `YAPPY`) por el total de la factura y le manda el PDF
  («Comprobante de pago») por el mismo chat, a nombre del asistente y de usted. Por correo solo si la ficha tiene correo
  y el correo a clientes está encendido (`dcasa_correo`); si la clienta lo da después, se le manda una vez. El aviso
  (Telegram y pantalla) dice qué se hizo.
* **«Pago correcto» nunca despacha:** la entrega queda creada y la mercancía apartada, sin validar, y las existencias a
  mano no bajan; la valida una persona de Bodega al despacharla (`dcasa_barras` solo valida pedidos con pago).
* **El envío no es venta** (si la contadora ya escogió la cuenta): con la cuenta de «envíos por pagar al motorizado»
  puesta en Envíos › Ajustes del motorizado, las líneas de envío de la factura van a esa cuenta de pasivo y no a
  ventas; al despachar, queda el envío por pagarle al motorizado. Vacía, el envío se factura como venta. Ver
  [ENVIOS.md](ENVIOS.md).
* **Solo «Pago correcto» confirma las ventas del asistente:** ninguna herramienta `juan_*` confirma una cotización (lo
  vigila una prueba) y `confirmar_venta` de Brian no confirma una cotización del asistente (`dcasa_origen = chatbot`)
  sin pago: responde que el pago se valida con `validar_pago_y_facturar` y lo propone. Los cobros en línea de Yappy y
  Tilopay de la tienda siguen confirmando solos al entrar el pago completo.
* **Nunca dos veces:** la fila y la venta se bloquean antes de resolver; un segundo toque (o Brian después) dice «ya lo
  resolvió…» o «ya estaba facturada y pagada» sin repetir nada. Una factura **suelta** (sin venta) de la misma clienta y
  el mismo total (con el envío o sin él, como se hacían antes) frena todo sin tocar la contabilidad. Una factura ya
  hecha desde la venta: solo se cobra.
* **«No llegó»:** Juan le escribe, de usted, que todavía no vemos el pago y le pide revisarlo o reenviar el
  comprobante. No se factura nada.
* **Varios comprobantes del mismo pedido = un solo aviso:** el nuevo se suma al que espera (se edita el aviso de
  Telegram: «Ya mandó 2 comprobantes») en vez de mandar otro.
* Una cotización con un comprobante esperando validación **no se cancela sola**.
* Con «No contactar», el asistente apagado en ese canal o fuera de la ventana de 24 horas, no sale por WhatsApp y el
  aviso lo dice (mándalo tú desde la factura).
* Por Brian y el MCP: `validar_pago_y_facturar` y `pago_no_llego` (ver [BRIAN.md](BRIAN.md)).

## 13. Pruebas

`cd juan && npm test`. Hay más de 900 pruebas (2026-11-06) y no usan la red ni a ningún proveedor real: la IA es
un modelo guionado (o un servidor falso que se porta como la API de Meta), Odoo es un doble, y los
Durable Objects corren sobre SQLite de Node.

| Dónde | Qué prueban |
|---|---|
| `test/dcasa/` | El comportamiento del bot visto desde el cliente: las 11 reglas, `<fuentes_de_verdad>`, que no invente precios ni existencias, que no prometa entrega/flete/financiamiento/apartado/descuento, que los comprobantes y cédulas no lleguen a la IA, resistencia a la inyección de prompt, «persona» siempre pasa, anti-spam, seguimiento, Socios, fotos, base de conocimiento, la voz de la marca, proveedores de IA y precios. |
| `test/canales/` | Cada adaptador: verificación del origen, traducción de mensajes, archivos, envío y errores sin filtrar tokens. |
| `test/odoo/`, `test/config.test.ts` | El cliente de Odoo (rutas, reintentos, plazos) y la configuración (normalización, caché de 60 s, horario). |
| `test/rutas.test.ts` | Todas las direcciones: `/odoo/*` con token, `/media` firmado, webhooks, canal apagado, y que no sobreviva ninguna ruta del CRM de Baby Caleb. |
| `test/punta-a-punta.test.ts` | Telegram -> ráfaga -> IA -> respuesta -> Odoo, con las clases reales de Durable Object, el cron y el primer despliegue sin secretos. |
| `test/despliegue.test.ts` | La configuración de Cloudflare: el binding `DCASA` entra por `JuanEntrada` (con `entrypoint`), producción y staging iguales. |
| `test/tienda/` | Brian de la tienda: el pase (válido, vencido, alterado, y que vale desde otra red; las cuentas comparadas con `node:crypto`), la llave del tope por red, CORS, los topes y el presupuesto, la lista blanca, las tarjetas, el carrito, la ubicación que no se guarda, el borrado a las 2 horas, la guardia, `confirmar_carrito`, la calificación y de punta a punta con las clases reales. |
| `test/integracion/` | **Con el Odoo de verdad** (no un doble): se omite sin `ODOO_INTEGRACION_URL`; la corre `scripts/integracion_juan.sh`. Ver «Contrato verificado» (Parte 1). |

> Los dobles de Odoo de las demás pruebas **hablan como el Odoo real** desde la integración: `pasar_a_vendedora` devuelve
> `texto_para_el_cliente`, `/mensaje` y `/estado` traen `nota_para_el_bot` y los días del horario son `0 = domingo`.

## 14. Qué falta (y qué decide la dueña)

**Ya está:** los Workers `dcasa-juan` y `dcasa-juan-staging` con sus Durable Objects, los secretos, el contrato
con Odoo y WhatsApp por la API oficial (desde el 2026-11-02).

**Falta** (también en [PRIORIDADES.md](PRIORIDADES.md)):

1. `ANTHROPIC_API_KEY` como respaldo por si Meta pasa su límite, y una alerta de gasto en Meta.
2. Plantillas de WhatsApp aprobadas para escribir después de 24 horas, y que los seguimientos salgan como plantilla.
3. Confirmar con un mensaje real los «ecos» de lo que el equipo escribe desde la app del teléfono
   ([JUAN_CANALES.md](JUAN_CANALES.md)).
4. Messenger e Instagram.

**Ampliaciones al contrato de la Parte 1** (pedidas después; no rompen nada si Odoo no las manda, Juan usa
valores por defecto):

- `/config` puede traer también `proveedor_ia`, `proveedor_respaldo_ia`, `modelo_rapido_respaldo`,
  `modelo_inteligente_respaldo`, `precios_ia` y `lecciones`.
- `/herramientas` incluye `buscar_conocimiento` y `registrar_pregunta_sin_respuesta` (11 en total).
- `/salud` es público (solo nombres y estados) además del `GET /odoo/salud` del contrato.
- `GET /media/<conversación>/<id>?exp=&sig=`: enlace temporal y firmado (2 días) para que Odoo baje
  los archivos que manda el cliente.

**Valores que se pueden cambiar:** el tope diario de 50 turnos por persona y el descanso de 1 hora si repite el
mismo mensaje 3 veces (`TOPE_DIARIO`, en `wrangler.jsonc`).

## Cuando una foto o un PDF no llega al cliente

El motivo queda en `GET /odoo/salud` (campo `problemas`, que también muestra la pantalla de Conexiones de Odoo): «no se pudo enviar un
mensaje con foto o archivo por telegram: telegram sendPhoto 400: …». El motivo viene sin claves ni direcciones y se apaga solo cuando un
envío posterior sale bien. En **Telegram**, si no acepta una imagen como foto (400: formato, tamaño, proporciones o no pudo abrir la
dirección), se manda como archivo con el mismo pie; si tampoco, el error dice las dos respuestas de Telegram. Un 429 o un corte de red no
se maquillan: se reintentan como siempre. Si el motivo habla de no poder abrir la dirección, revisa que `web.base.url` de Odoo (la
variable `CANONICAL_HOST` del despliegue) sea una dirección que Telegram pueda abrir desde internet (en staging con `workers.dev`, la
de `workers.dev`, no `staging.dcasapty.com` mientras ese dominio no exista).
