# Instrucción para la sesión de D'CASA (2026-12-10)

Viene de la sesión de Baby Caleb (BC), que tiene el mismo sistema. Allá aparecieron estos problemas y ya están
arreglados en BC: repositorio `juanarrietabusiness-pixel/System-Baby-Cale`, rama `claude/nifty-keller-k8rcmz`, en el
commit «Auditoría 2» del 2026-12-10, que se sube hoy. Si no puedes leer ese repositorio, pídele al dueño que lo agregue a
tu sesión, o sigue la descripción de cada arreglo. **Primero audita D'CASA (solo lectura) y enséñale al dueño lo que encuentres. Después
aplica lo que corresponda, adaptado a D'CASA.** Nada se despliega sin el «sí» del dueño. Antes de cada despliegue de
Odoo avísale que el sistema queda caído unos 13 minutos y propón hacerlo fuera del horario de la tienda.

Responde siempre al dueño en español y en palabras sencillas.

---

## Paso 1 — Auditoría de la cuenta de D'CASA (sin cambiar nada)

1. **Ramas y versiones.**
   - Corre `git fetch origin --prune`. Lista cada rama con trabajo que no está en `main`: `git rev-list --count origin/main..<rama>`.
   - Revisa también los worktrees de `.claude/worktrees/`: hay commits «A medias… sin probar» que pueden haberse quedado fuera.
   - Compara lo que corre en producción con `main`. Para Odoo, `/dcasa/salud` (`app_version`). Para el chatbot y el puente, la última corrida de `desplegar-juan.yml` y `desplegar-puente.yml`.
   - En BC no se había subido ninguna versión vieja. Confírmalo también en D'CASA.
2. **WhatsApp por QR (puente).**
   - Revisa el estado: si está conectado, la memoria (rss), las reconexiones de la última hora, los reinicios forzados y el último código de salida.
   - Revisa el `instance_type` y el `max_instances` de `puente-wa/wrangler.jsonc`.
   - Revisa si en los últimos días quedó «conectado pero sordo»: conectado, pero sin mensajes que entran.
   - Revisa qué pasa al reiniciar la máquina: ¿vuelve a conectar sola con las llaves guardadas o pide QR?
3. **Facturas que no le llegan a la clienta.**
   - Revisa las facturas de cliente pagadas de los últimos 7 días. ¿El PDF salió por WhatsApp (mensaje del asistente con el documento) y por correo (`estado_del_correo`)?
   - En BC, el PDF solo salía con «✅ Pago correcto». Si la factura y el cobro se hacían a mano, por Brian o desde Contabilidad, la clienta no recibía nada.
   - En D'CASA no existe `pago_validacion.py`. Averigua por dónde sale hoy el comprobante (`enviar_factura_por_qr`, `pagos_ia.py`, el correo) y si se queda sin enviar cuando se cobra a mano.
4. **Cotización cancelada y reemplazada.**
   - Busca comprobantes de pago que quedaron pegados a una cotización que el asistente canceló y cambió por otra nueva. En BC, S00065 pasó a S00066: el comprobante seguía en la vieja y no se pudo validar.
5. **Mensajes internos que le llegaron a la clienta.**
   - Busca mensajes salientes a clientes con frases como «crea la factura», «regístrala como pagada», «pago confirmado del número».
   - En BC pasó esto: alguien respondió en Telegram a un aviso que decía «Responde a este mensaje para escribirle al cliente». Escribió una orden para el sistema y pulsó «Enviar», así que la orden le llegó a la clienta.
   - Revisa si los avisos de D'CASA traen ese mismo pie (`telegram_consola.py`).
6. **Ventas infladas por el delivery.** Revisa si `resumen_ventas`, `ventas_por_dia`, `reporte_del_dia`, `comparar_*`, el Inicio y «Ventas de hoy» de Telegram suman el flete o el envío como venta.

Entrégale al dueño un informe corto con lo encontrado, punto por punto, antes de programar.

## Paso 2 — Los arreglos (copiarlos de BC adaptados, cada uno con sus pruebas y su MCP)

A. **El comprobante por WhatsApp de toda factura cobrada, también a mano.**
   - Archivo nuevo en BC: `addons/dcasa_conversaciones/models/comprobante_whatsapp.py`, con sus pruebas en `tests/test_comprobante_whatsapp.py`.
   - Cada factura guarda si su comprobante salió por WhatsApp: `dcasa_comprobante_wa` (enviado o no se pudo), con la fecha y el motivo.
   - El mantenimiento de cada 5 minutos manda el PDF de las facturas pagadas que no lo tienen:
     - solo facturas nuevas: la primera vuelta solo anota «desde cuándo», y la fecha de factura tiene que ser de ayer u hoy;
     - con 2 minutos de espera, para no cruzarse con la persona que la manda a mano;
     - nunca a quien pidió «No contactar»;
     - no lo repite si el número de la factura ya salió en ese chat;
     - cada factura va en su propio savepoint.
   - Brian y el MCP (`ver_factura`) dicen si el comprobante salió y, si no, por qué. `enviar_factura_al_cliente` la marca como enviada.
   - **En D'CASA quizás el dueño no quiere que salga solo.** Pregúntale y, si hace falta, ponlo con un interruptor en Ajustes (por MCP también).
B. **La validación sigue a la cotización que reemplazó a la cancelada.**
   - En BC está en `_seguir_a_la_que_la_reemplazo` de `pago_validacion.py`.
   - Si «Pago correcto» encuentra cancelada la cotización del comprobante, valida la que la reemplazó y lo dice en el resultado.
   - Si ya estaba cobrada a mano, manda el comprobante.
   - Adáptalo a cómo valida pagos D'CASA (`pagos_ia.py`).
C. **Telegram: que una orden para el sistema no le llegue a la clienta.** En `telegram_consola.py`:
   - si el borrador parece una orden («crea», «factura», «valida el pago», «Brian», «el sistema»…), sale la advertencia «⚠️ Ojo: esto parece una orden para el sistema»;
   - se agrega el botón **«Es para Brian»**: no le escribe nada a la clienta y le pasa el texto a Brian con el número de la conversación.
   - Pruebas: `test_telegram_consola.py`.
D. **El puente de WhatsApp (QR): que no se caiga y que vuelva solo.** Compáralo primero: el `puente-do.ts` y el
   `auth-remoto.mjs` de D'CASA no son iguales a los de BC. BC ya tenía alarmas, poda y las llaves guardadas en el
   Durable Object. Lo que se agregó en BC:
   - el arranque se hace una sola vez a la vez, con una época nueva, para que dos arranques no se pisen las llaves;
   - el contenedor se apaga y vuelve a arrancar limpio si el Worker le dice que su sesión es vieja (409 «obsoleto») o
     si una llave no se pudo guardar; nunca sigue con llaves a medias;
   - detector de «conectado pero sordo»: si no entra nada por un rato, reinicia solo, avisa por Telegram, y avisa
     aparte si hace falta escanear el QR. Esto se ve en `/api/estado` y en el MCP `estado_del_whatsapp`;
   - cuidado de la memoria en la caja «lite» de 256 MB: tope del heap de Node, límite de tamaño y de tiempo para las
     fotos y audios, un mensaje que siempre falla no traba la fila, y limpieza automática al pasar un umbral de memoria;
   - envíos sin duplicar: cada envío lleva un `id_envio` y, si no se sabe si salió, queda «dudoso» en vez de repetirse.
   - **No cambies el tamaño de la caja** (`instance_type`) sin el «sí» del dueño: cuesta más.
   - **Al reiniciarse la máquina**, el arranque vuelve a leer las llaves guardadas y se conecta sin QR. Solo pide QR si
     WhatsApp cerró la sesión. Compruébalo en D'CASA con un reinicio fuera de horario y con el «sí» del dueño.
E. **Ventas sin el delivery.** En BC, «venta» es ahora solo lo de productos, en todas partes:
   - el Inicio, Por día, Comparar, el ticket promedio y por vendedora;
   - Brian y el MCP: `resumen_ventas`, `ventas_por_dia`, `reporte_del_dia` y `comparar_*`;
   - «Ventas de hoy» en Telegram.
   El envío o el flete se muestra aparte, como «Envíos», y no infla la venta. Hay pruebas y la Guía está al día.
   En D'CASA el flete también se cobra: revisa dónde se suma y aplica lo mismo si el dueño está de acuerdo.

**No aplica a D'CASA:** quitar el código `DCASA-FLETE`/`DCASA-ENTREGA` de la columna «Código» de facturas y
cotizaciones. En BC ponía «D'CASA» en las facturas de otra marca. En D'CASA es su propia marca, así que es decisión
del dueño.

Al terminar: `ruff check addons`, las pruebas de los módulos tocados (`scripts/test.sh`, cada uno con su propia
`DB_NAME`, `LOG` y `HTTP_PORT`), `npm test` y `npm run typecheck` en `puente-wa/` y `juan/`, la entrada en la
bitácora y en `docs/CONTEXTO_AGENTICO.md`. Después, el «sí» del dueño para desplegar.
