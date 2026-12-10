# Instrucción: revisar en Cloudflare el consumo, los errores y el rendimiento de todo (Baby Caleb y D'CASA)

Eres Claude y vas a hacer un análisis **solo de lectura**. No cambies ninguna configuración, ningún plan, ningún tamaño
de máquina, ningún secreto ni ningún despliegue. Si algo se debe cambiar, lo propones y el dueño decide. No pegues
claves ni tokens en el chat. Responde al dueño en español, en palabras sencillas.

## Qué está pasando (los síntomas)

En Baby Caleb (y quizás en D'CASA), según el dueño, el 2026-12-10:

1. **El WhatsApp por QR se desconecta mucho.** El puente lleva 23 reinicios forzados acumulados. Hoy salió con código 0,
   usa 123 MB de 256 y tuvo 1 reconexión en la última hora.
2. **El bot a veces no manda lo que debe** (facturas) o lo manda tarde.
3. **Cada despliegue de Odoo deja el sistema caído unos 13 minutos.**
4. El dueño quiere saber si es **memoria**, si hay que **ampliarla** o poner **autolimpieza**, y qué pasa cuando **se
   reinicia la máquina**: ¿vuelven las llaves y se reconecta solo?

## Dónde mirar: TODO lo que hay en las dos cuentas

Revisa **cada Worker, contenedor, Durable Object, base y bucket** de las dos cuentas, no solo los de Baby Caleb. En una
cuenta todo comparte el mismo plan, los mismos límites y la misma factura: un proyecto ajeno puede estar gastando o
chocando con los límites del otro. Esta es la lista del 2026-12-10, sacada con el MCP de Cloudflare. Vuelve a sacarla,
porque puede haber más, y agrega también KV, colas, Hyperdrive y lo que aparezca.

**Cuenta de Baby Caleb (Juanarrietabusiness), 16 Workers:**

- **Producción del sistema:**
  - `sistemabk`: el borde, que lleva el sitio y el contenedor de Odoo;
  - `sistemabk-chatbot`: Caleb;
  - `sistemabk-puente-wa`: el WhatsApp por QR, con el contenedor «lite» y el Durable Object `PuenteWa`.
- **Pruebas del sistema:** `sistemabk-staging` y `sistemabk-chatbot-staging`. Staging está prendido 24/7 por pedido del
  dueño; mide cuánto cuesta.
- **Viejos, de antes del sistema nuevo:** `babycaleb-sistema`, `babycaleb-sistema-staging`, `babycaleb-web` y
  `dcasa-staging`. Este último es una copia de D'CASA que quedó en esta cuenta. Revisa si reciben tráfico, si tienen
  contenedores o tareas programadas encendidas y cuánto gastan. **No borres nada**: propónselo al dueño.
- **Otros proyectos del dueño en la misma cuenta:** `juancitoads-bot`, `juancitoads-bot-wa` (otro bot de WhatsApp),
  `calendarios`, `agenda-personal`, `gestor-de-gastos`, `nebula-storefront` y `nebula-admin`.
- **R2:**
  - del sistema: `sistemabk-production` y `sistemabk-staging`;
  - viejos: `babycaleb-privado`, `babycaleb-privado-staging` y `babycaleb-respaldos`;
  - de otros proyectos: `juancito-contenido`, `nebula-media` y `nebula-media-privada`.
- **D1:** `babycaleb-db`, `babycaleb-db-staging`, `calendarios-db` (60 MB, la más grande), `juancitoads-bot-wa-auth`,
  `juancitoads-bot-db`, `agenda-personal-db` y `gastos-db`.

**Cuenta de D'CASA (Dcasapty), 5 Workers:**

- `dcasa`: el borde con Odoo;
- `dcasa-juan`: Juan;
- `dcasa-puente-wa`: el WhatsApp por QR;
- `dcasa-staging` y `dcasa-juan-staging`;
- **R2:** `dcasa-respaldos` y `dcasa-respaldos-staging`.

En **cada** Worker, revisa los últimos 7 y 30 días:

- solicitudes, errores (4xx, 5xx y excepciones), tiempo de CPU, tiempo total y subsolicitudes;
- si alguna vez tocó un límite: CPU, memoria, subsolicitudes o duración;
- sus tareas programadas (cron) y sus colas;
- sus registros (Workers Logs u Observabilidad): los errores más repetidos, con un ejemplo de cada uno.

En **cada** Durable Object (sobre todo `PuenteWa` y los del chatbot), revisa:

- solicitudes, duración y alarmas;
- el tamaño del almacenamiento y las filas leídas y escritas;
- los errores de «reset», de memoria excedida o de sobrecarga.

En **cada** contenedor:

- El del puente es «lite»: 1/16 de procesador, 256 MB, máximo 1 instancia. El de Odoo es otro.
- Revisa arranques, reinicios y apagados con su motivo, y los códigos de salida (137 = sin memoria).
- Revisa la memoria y la CPU a lo largo del tiempo, si se duerme por inactividad (`sleepAfter`), si Cloudflare lo movió
  o lo reinició por mantenimiento, y si **cada despliegue del Worker lo reinicia**.
- Revisa también si algún Worker viejo o ajeno tiene contenedores encendidos.

Revisa también el **consumo y la factura del mes**, por servicio y por Worker:

- Workers, Durable Objects (GB-s), Containers (vCPU, memoria y disco), R2 (almacenamiento y operaciones de clase A y B),
  D1 y KV;
- qué crece sin razón, y cuánto se va en staging y en los Workers viejos.

Cruza todo con las fechas:

- de los despliegues, en GitHub Actions de los dos repositorios (`desplegar-puente.yml`, `desplegar-juan.yml` y el
  despliegue de Odoo);
- de las desconexiones, con el MCP de Brian `estado_del_whatsapp` y `/api/estado` del puente.

## Pregúntale a la IA de Cloudflare

En el panel de Cloudflare está su asistente de IA (Cloudy o «Ask AI»). Úsalo en cada cuenta: con Claude en Chrome si
tienes el navegador, o pídele al dueño que pegue las preguntas y te pase las respuestas. Si no está disponible, usa la
búsqueda en la documentación de Cloudflare (MCP de Cloudflare `search_cloudflare_documentation`) y di que no se pudo
preguntar.

Preguntas, como mínimo:

1. «¿Por qué el contenedor del Worker `puente-wa` se reinició en los últimos 7 días? ¿Hubo salidas por memoria (137),
   mantenimiento del host o despliegues?»
2. «¿Un contenedor `lite` de 256 MB alcanza para un proceso Node que mantiene un socket de WhatsApp (Baileys) abierto
   24/7? ¿Qué pasa si se pasa de memoria?»
3. «¿Cada despliegue del Worker reinicia sus contenedores? ¿Se puede desplegar el Worker sin reiniciar el contenedor?»
4. «¿Cloudflare mueve o reinicia contenedores por su cuenta? ¿Cada cuánto, y cómo nos enteramos?»
5. «¿El Durable Object `PuenteWa` tiene errores, reinicios o límites alcanzados (memoria, CPU, almacenamiento)?»
6. «¿Qué está consumiendo más este mes en esta cuenta y cuánto costaría pasar el puente a la caja `basic`?»
7. «¿Por qué un despliegue del contenedor de Odoo tarda unos 13 minutos en quedar sano y cómo se acorta?»

Anota cada pregunta con su respuesta tal cual. **No tomes la respuesta de la IA como verdad:** compárala con lo que
muestran las métricas y los registros.

## Qué entregar

Un informe corto en español para el dueño (y una copia en `docs/` del repositorio de Baby Caleb, sin datos de clientes)
con:

1. **Lo que se vio**, con cifras y fechas: reinicios, memoria máxima, salidas, errores y consumo del mes por servicio.
   Una tabla por cuenta, con **todos** los Workers: nombre, para qué es, si está en uso, solicitudes, errores, costo
   del mes y el error principal.
2. **Las causas probables** de cada síntoma, de la más a la menos probable. Cada una con su prueba (métrica, registro
   o respuesta de la IA) y con qué tan seguro estás.
3. **Las respuestas al dueño:**
   - ¿es memoria?;
   - ¿hay que ampliarla, y cuánto cuesta de más?;
   - ¿conviene una autolimpieza?;
   - ¿qué pasa al reiniciarse la máquina?
4. **Recomendaciones**, cada una con su costo y su riesgo, para que el dueño decida. Nada se aplica sin su «sí».

Ten en cuenta que en la rama `claude/nifty-keller-k8rcmz` de Baby Caleb ya vienen arreglos del puente:

- arranque de uno en uno;
- salida limpia ante llaves viejas;
- detector de «sordo» con reinicio y aviso;
- tope de memoria y autolimpieza;
- reintento a mano de los mensajes apartados, también por MCP (`reintentar_mensajes_apartados`).

Si ya están desplegados (míralo en `estado_del_whatsapp`), cuenta también las salidas propias del contenedor: el
código **75** es «llaves sin guardar: releo la sesión» y el **76** es «memoria alta: me limpio». Muchas 76 en pocos
días, o una 137 aun con el tope, apuntan a pasar a `basic` (lo decide el dueño; ver `docs/JUAN_PUENTE.md`,
apartados G y H).

Di si lo que encuentres los confirma o si hace falta algo más.
