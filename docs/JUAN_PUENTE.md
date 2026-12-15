# El puente de WhatsApp de D'CASA (para Juan)

Esta guía es para la dueña. Está escrita sin tecnicismos; lo que es solo para quien opera el sistema va
al final, en el apéndice.

> **Estado (2026-11-06):** el puente está construido y probado con un WhatsApp de mentira (un doble), pero **nunca
> se conectó a un WhatsApp real ni se desplegó**. Desde el 2026-11-02 Juan atiende el WhatsApp de la tienda por la
> **API oficial de Meta** ([JUAN_CANALES.md](JUAN_CANALES.md)). Esta guía queda para otra instalación o como plan de
> emergencia; se mantiene aparte porque el código del puente y su flujo de despliegue la citan.
>
> **Actualización (2026-11-24): la caída del CRM de Baby Caleb.** El puente QR de ese CRM (del que salió este) pasó
> **14 horas en bucle**: al volver de un rato desconectado, WhatsApp le entregó de golpe lo acumulado, el puente tardaba en
> procesarlo, y un vigilante impaciente lo mataba antes de terminar, una y otra vez. Se destrabó limpiando las llaves
> acumuladas (pre-keys). Este puente ya trae los arreglos: un **vigilante paciente**, una **reconexión liviana**, la
> **autolimpieza de pre-keys** con respaldo, **avisos** antes de que alguien note el silencio y **métricas** de memoria y
> procesador (sección F y apartado G). Aun así, la conclusión de ese informe es la de esta guía: **el canal principal debe
> ser la API oficial de WhatsApp (Meta); el QR, como mucho, de respaldo** (sección 8).

---

## En una frase

El puente es el «teléfono» que sostiene WhatsApp las 24 horas para que el asistente («el equipo de D'CASA»)
pueda leer lo que escriben los clientes y contestarles, incluso con fotos y documentos. Funciona vinculando
un número **como si fuera WhatsApp Web** (por código QR).

## Lo importante antes de todo

1. **Es un camino no oficial.** WhatsApp (Meta) no lo aprueba y puede **bloquear el número** sin aviso y sin
   apelación. Tú lo decidiste sabiéndolo. Esta guía te dice cómo bajar ese riesgo (sección 6) y qué hacer si
   pasa (sección 7), pero **nadie puede garantizar que no te bloqueen**.
2. **Tu teléfono sigue funcionando igual.** Sigues leyendo y contestando desde el teléfono. Lo que tú
   escribes desde ahí el asistente lo nota y **se calla** en esa conversación (la toma una persona).
3. **Nunca pegues una contraseña o clave en un chat ni en GitHub.** Van solo en el panel de Cloudflare.

---

## 1. Qué necesitas tener listo

- La cuenta de Cloudflare de D'CASA (ya la usa la tienda).
- El **teléfono del negocio** con WhatsApp, con internet, en tus manos el día de vincular.
- Un gestor de contraseñas (para crear y guardar los dos secretos de abajo).
- Telegram, si quieres que el sistema te **avise** cuando WhatsApp se desconecte (recomendado).
- El Worker del asistente (`juan`) ya desplegado: el puente se conecta a él.

## 2. Poner los secretos (una sola vez)

Los secretos **no pasan por GitHub**: los pegas tú en Cloudflare, en el Worker del puente
(**dcasa-puente-wa**; el de pruebas se llama **dcasa-puente-wa-staging**):

> Cloudflare → Workers y Pages → **dcasa-puente-wa** → Configuración → **Variables y secretos** →
> Agregar → tipo **Secreto**.

| Nombre | Para qué sirve | Cómo es |
|---|---|---|
| `WA_TOKEN` | La contraseña que comparten el puente y el asistente (`juan`). | Generada por ti con tu gestor: **mínimo 24 caracteres, solo letras, números y guiones** (sin ñ, tildes ni símbolos raros). **El mismo valor** que en el Worker `juan`. |
| `WA_SESION_CLAVE` | Cierra con llave la sesión de WhatsApp guardada (nadie que vea la base de datos puede usarla). | Otra contraseña **distinta**, de **mínimo 32 caracteres**. **No se cambia nunca** una vez puesta (si se pierde o se cambia mal, hay que volver a escanear el QR). Guárdala en tu gestor. |
| `TELEGRAM_BOT_TOKEN_JUAN` | *(Opcional)* El bot de Telegram que te avisa. | El que te da BotFather. |
| `ALERTA_TELEGRAM_CHAT` | *(Opcional)* Tu chat de Telegram, a donde llegan los avisos. | El número de tu chat. También sirve con el nombre que usa el Worker `juan`, `ALERTA_TELEGRAM_CHAT_ID`: con uno de los dos basta. |

Mientras falten los dos primeros, **el puente no hace nada peligroso**: no enciende el contenedor, no intenta
conectar WhatsApp y, si le preguntas cómo está, contesta «sin configurar» y **solo los nombres** de lo que
falta. Cuando los pones, empieza solo (en un minuto).

> Al desplegar nuevas versiones **nunca se borran** los secretos que pusiste en el panel.

## 3. Enlazar el número con el código QR

Hazlo **solo cuando hayas decidido el número** y con el asistente ya probado.

1. En el teléfono del negocio: **WhatsApp → Ajustes → Dispositivos vinculados → Vincular un dispositivo**.
2. Pide el código QR (en Odoo, cuando esa pantalla esté lista; mientras tanto lo pide quien opera, apéndice A).
3. Apunta la cámara del teléfono al código. **Cada código dura poco** (el primero 60 segundos, los siguientes 20) y
   la pantalla te muestra cuánto le queda; cuando se acaba, sale otro solo. Si el teléfono dice «Revisa tu conexión y
   vuelve a intentarlo», escanea el código que se ve ahora.
   Tras escanear, la pantalla dice **«Vinculando…»**: no la cierres ni toques nada en el teléfono hasta que diga
   conectado (el puente está guardando la vinculación y subiendo sus llaves).
4. En unos segundos el estado pasa a **conectado**. Entonces en la lista de dispositivos del teléfono verás
   uno llamado **DCASA Panama**.
5. **La prueba que de verdad cuenta:** desde **otro** teléfono, escríbele al número. El asistente tiene que
   contestar. Pídele también una foto del catálogo: tiene que llegar la imagen. (Si solo miras que diga
   «conectado», puede pasar que el aparato haya quedado a medio instalar. Quien opera comprueba además que
   `instalacionCompleta` sea `true`, apéndice A.)

Una vez vinculado **no vuelve a pedir el código**, aunque se reinicie todo: la sesión queda guardada,
cifrada, dentro del propio sistema.

## 4. Cómo saber cómo está

El estado puede ser uno de estos:

| Estado | Qué significa | Qué haces |
|---|---|---|
| **conectado** | Todo bien. | Nada. |
| **necesita QR** | Nunca se vinculó, o se desvinculó desde el teléfono. | Escanear un código nuevo (sección 3). |
| **desconectado desde hace N min** | Estaba vinculado y se cayó la conexión. Se reintenta solo. | Esperar unos minutos; si pasa de 10, te llega el aviso de Telegram. |
| **desconectado**, con `ocupado: true` | Volvió de un corte y está **procesando lo que se acumuló** (no contesta todavía, pero avanza). | **Nada, y no lo reinicies**: lo cortarías a la mitad. Se le deja terminar. |
| **bloqueado** | WhatsApp **restringió o cerró** la cuenta del número. El puente se queda quieto: **no reintenta solo**. Te llega un aviso de Telegram al momento. | «Si WhatsApp bloquea el número» (sección 7). No lo reinicies ni vuelvas a vincular varias veces. |
| **apagado** | El interruptor `PUENTE_ACTIVO` no está en «on». | Solo si lo apagaste tú a propósito. |
| **sin configurar** | Faltan secretos (se listan por nombre). | Sección 2. |

## 5. Lo que el puente hace por ti

- **Responde con ritmo humano:** muestra «escribiendo…», marca el mensaje como leído, deja **al menos 1
  segundo entre burbujas** y un poco más al azar. No contesta nunca a grupos ni a estados.
- **Lo atrasado reciente sí se contesta; lo viejo no:** lo que un cliente escribió mientras el puente estaba
  desconectado se contesta si tiene **15 minutos o menos** (un corte corto ya no deja a nadie sin respuesta). Lo más
  viejo no se contesta solo —sería responder tarde y quizá encima de lo que tú ya contestaste desde el teléfono—: se
  cuenta, y **te llega un aviso** con cuántas conversaciones quedaron para contestar a mano. El historial viejo de
  WhatsApp ni se descarga.
- **Si Juan (el asistente) está caído un rato,** los mensajes de los clientes **no se pierden**: se guardan
  (cifrados, hasta 48 horas) y se entregan en cuanto vuelva. Si **uno solo** falla una y otra vez mientras los demás sí
  entran, se **aparta** para que no trabe a los demás; no se reintenta solo. En Conversaciones › Conexiones sale un
  aviso con cuántos hay y el botón **«Reintentar los mensajes apartados»** (o pídeselo a Brian): vuelven a la fila y
  Juan los recibe en orden en menos de un minuto.
- **Cuando escribes tú desde el teléfono,** el asistente se entera y deja de contestar esa conversación.
- **Copia de seguridad diaria** de la sesión (cifrada), 7 días.
- **Se limpia solo:** las llaves de un solo uso (pre-keys) que se acumulan se podan solas cuando pasan de 2.000 (una
  vez por semana), dejando las 1.000 más nuevas, con respaldo de 14 días y **sin tocar la vinculación** (no hay que
  volver a escanear el QR).
- **Te avisa por Telegram** si WhatsApp lleva 10 minutos desconectado (y cuando vuelve), y además:
  - si lleva 15 minutos **solo reponiendo llaves sin procesar ningún mensaje** (la señal exacta de la caída del 24-nov);
  - si en **horario de atención** (lunes a sábado, 9:00–18:00) pasa **una hora sin que entre ningún mensaje**;
  - si se **reinicia o reconecta en bucle** (muchas veces en una hora);
  - al volver de una caída, **cuántas conversaciones quedaron con mensajes atrasados sin contestar**;
  - si está **conectado pero no puede abrir los mensajes que le llegan** («sordo»): primero se reinicia solo y te avisa;
    si sigue igual, te avisa que **hace falta vincular con QR de nuevo** (apartado H). Esto vale a cualquier hora.

## 6. Cómo bajar el riesgo de bloqueo

Lo que más delata a un bot no es lo que dice, sino **cómo** escribe. Ya está puesto:

- **Topes de envío** (se pueden bajar, no conviene subirlos): 10 mensajes por minuto, 400 por día, 30 por
  hora a una misma persona, y **15 personas nuevas por día** (gente que nunca te escribió).
- **El asistente solo contesta** a quien escribe. Los seguimientos son los dos que tú decidiste (a las 5 horas
  y a los 5 días), nunca campañas masivas.

Lo que **te toca a ti**:

- Usa un número **con historia** (de uso real desde hace tiempo), no una línea recién comprada.
- **Pide a la gente que guarde el número** en sus contactos. Los números que muchos guardan y con los que
  se conversa van menos al bloqueo.
- **No envíes mensajes masivos** ni listas de difusión desde ese número, ni por el teléfono.
- Activa la **verificación en dos pasos** de WhatsApp en ese número.
- Mantén el teléfono con batería e internet y **ábrelo al menos una vez cada pocos días**.
- No vincules y desvincules muchas veces seguidas.
- Si alguien reporta o bloquea al número, o WhatsApp muestra un aviso de «actividad inusual», **para** (ver
  sección 7) antes de que se agrave.
- Ten el **plan B** (sección 8) preparado de antemano, no el día del bloqueo.

## 7. Si WhatsApp lo desconecta

| Qué ves | Qué hacer |
|---|---|
| «Desconectado hace 2 o 3 min» | Nada: se reconecta solo. Si no lo logra y **no avanza nada**, lo reinicia solo a los 10 minutos (y si eso no lo arregla, espera cada vez más entre un reinicio y otro: 20, 40, 60 min). |
| Aviso de Telegram: «lleva 10 min sin conexión» | Mira el estado. Pide a quien opera que lo **reinicie** (apéndice A, no pide QR). Revisa que el teléfono del negocio tenga internet. |
| Aviso: «sin contestar a clientas, pero está trabajando» | **No lo reinicies.** Está procesando lo que se acumuló; el sistema lo deja terminar. Si pasa una hora así, mira «Si WhatsApp se atasca» (abajo). |
| Aviso: «solo reponiendo llaves de seguridad (pre-keys)» | Es la firma de la caída del 24-nov. Mira «Si WhatsApp se atasca» (abajo). |
| Aviso: «no entra ningún mensaje desde hace N min» | Escríbele al número **desde otro teléfono**: si el asistente contesta, era un rato tranquilo. Si no contesta, pide a quien opera que mire `/api/estado`. |
| Aviso: «se reinició N veces en la última hora» | Algo lo tumba en bucle. Pide a quien opera que mire `/api/estado` (memoria y procesador). Si dice código 137 y la memoria cerca de 256 MB, el contenedor se está quedando chico (apartado G). |
| Aviso: «llegaron N mensajes atrasados de M conversaciones» | Contéstalas **a mano** desde el teléfono: el asistente no contesta lo que llevaba más de 15 min esperando. |
| **«Necesita QR»** o en el teléfono ya no aparece el dispositivo «DCASA Panama» | La vinculación se perdió (la quitaron desde el teléfono, o WhatsApp la cerró). Escanea un código nuevo (sección 3). Hasta entonces el asistente no contesta por WhatsApp. |
| Se desvincula **seguido** | No sigas reintentando: puede ser una señal de WhatsApp. Para y mira la sección 8. |
| Aviso: «WhatsApp restringió o cerró la sesión» (estado **bloqueado**) | El puente ya se detuvo solo. Mira «Si WhatsApp bloquea el número» (abajo). |
| WhatsApp **avisa o restringe** el número | **Para de inmediato:** borra el secreto `WA_TOKEN` en el panel de Cloudflare (el puente apaga el contenedor en un minuto; nada se borra y se puede reanudar). Sigue atendiendo desde el teléfono con normalidad y pasa al plan B. |
| Se perdió o se dañó la sesión guardada | Se restaura desde la copia diaria (apéndice B). Si no se puede, escanear un QR nuevo. |

El aviso de Telegram nunca lleva el código QR, contraseñas ni números de clientes; solo te dice qué pasa y dónde mirar.

### Si WhatsApp se atasca

Lo que pasó en el CRM de Baby Caleb el 24-nov-2026, y lo que hace este puente para que no se repita:

1. **Lo normal al volver de un corte es que tarde.** WhatsApp entrega de golpe todo lo acumulado y el puente lo procesa
   de a poco. Mientras haya **progreso** (se escriben llaves de sesión o entran mensajes), el sistema **no lo toca**: ni
   le pide reconectar ni lo reinicia, aunque no conteste. Por eso **no lo reinicies a mano** en ese momento.
2. **Si lleva 15 minutos solo «reponiendo pre-keys»** (te llega ese aviso), está dando vueltas sin procesar nada. El
   sistema espera media hora más; si sigue igual y hay más de 2.000 pre-keys guardadas, **las limpia solo**: deja las
   1.000 más nuevas, guarda lo borrado 14 días y **no toca la vinculación** (no hay que escanear el QR). Te avisa cuando
   lo hace. Fue lo que destrabó el CRM de origen.
3. **Si aun así no vuelve**, quien opera puede limpiar a mano (`POST /api/podar`, mismo respaldo) y, si algo sale mal,
   devolver lo podado (`POST /api/podar/deshacer`). Ver apéndice A.
4. **Si se cae en bucle con el código 137** y la memoria estaba cerca de 256 MB, el contenedor `lite` se quedó chico:
   es una decisión de dinero (apartado G).
5. Al volver, revisa el aviso de **mensajes atrasados**: esas conversaciones hay que contestarlas a mano.

### Si WhatsApp bloquea el número

Cuando WhatsApp **restringe, no deja entrar o cierra** la cuenta (cierres 402, 403 y 406), insistir es lo único que
empeora las cosas. Desde el 2026-12-14 (traído de D'CASA) el puente hace esto:

1. **Se queda quieto**: estado **bloqueado**. No reconecta, la vigilancia no lo reinicia y no genera códigos QR. La
   sesión guardada **no se borra**.
2. **Te avisa por Telegram al momento** (no espera los 10 minutos), con el código. Si sigue igual, repite a las 2 horas.
3. Brian lo dice en palabras claras (`estado_del_whatsapp`), y también Conversaciones › Conexiones y `/salud`.

Lo que **te toca a ti**, en este orden:

1. **No lo reinicies ni vuelvas a vincular** varias veces seguidas.
2. Abre WhatsApp **en el teléfono de ese número** y mira qué aviso muestra (restringido por un tiempo, revisión,
   cuenta cerrada). Sigue lo que diga WhatsApp; si ofrece pedir una revisión, pídela desde el teléfono.
3. Mientras tanto atiende desde el teléfono y, si hace falta, pasa al **plan B** (sección 8).
4. Cuando WhatsApp ya deje usar el número con normalidad en el teléfono, quien opera toca **«Reiniciar»** (vuelve con la
   sesión guardada, sin QR) o, si el teléfono ya no muestra el dispositivo vinculado, **«Desvincular»** y un QR nuevo.

## 8. «Coexistencia» y el plan B (la API oficial de Meta)

**La alternativa oficial** se llama *WhatsApp Cloud API*: Meta te da un acceso aprobado y el número está a
salvo. Cuesta poco: responder a un cliente dentro de las 24 horas de su último mensaje es gratis; escribir
primero o después de las 24 horas exige **plantillas aprobadas** que Meta cobra por mensaje (unos centavos).
Hay trámites con Meta (verificar el negocio con el RUC), y Meta ve que la atención es automatizada (lo
correcto: el asistente ya se presenta como automático y ofrece una persona).

**«Coexistencia»** es la forma de usar la API oficial **sin dejar de usar el teléfono**: el mismo número
queda a la vez en la app **WhatsApp Business** del teléfono y en la API. Tú y tus vendedoras siguen
contestando desde el teléfono y el asistente atiende por la API. Condiciones, según lo que leímos (no pudimos
abrir las páginas oficiales de Meta desde aquí: **confírmalas el día que decidas**):

- El número tiene que estar en la app **WhatsApp Business** (no en el WhatsApp normal).
- Hay que abrir la app en el teléfono **al menos cada 14 días** o se pausa el enlace.
- No sincroniza grupos ni mensajes temporales.

**Cuándo conviene pasar a la API oficial:**

- WhatsApp avisó, restringió o bloqueó el número, o se desvincula seguido sin explicación.
- El número de ventas se volvió demasiado importante para arriesgarlo (perderlo es perder el teléfono de la tienda).
- Quieres escribirle primero a muchos clientes (campañas, recordatorios): por QR eso es lo que más riesgo da.
- WhatsApp cambia su protocolo y el puente se rompe más de lo razonable.

El asistente **ya tenía el adaptador de la API oficial preparado** como plan B, y así se hizo: desde el 2026-11-02
WhatsApp va por la API oficial ([JUAN_CANALES.md](JUAN_CANALES.md)) y el puente nunca se encendió.

> Recomendación honesta de la auditoría (docs/auditoria/ronda7/crm-whatsapp.md): para **el número de
> ventas**, lo más seguro es la API oficial con coexistencia; el QR queda mejor sobre **un segundo número**
> o como respaldo. La decisión de usarlo igual es tuya y ya la tomaste sabiéndolo.

**Lo que confirmó la caída del 24-nov-2026 (CRM de Baby Caleb).** Ese CRM tiene **dos** canales de WhatsApp: el QR se
cayó 14 horas; otro CRM del mismo dueño, conectado por la **API oficial**, atendió a casi 6.000 clientes y **nunca** se
ha caído. No es suerte, es otra forma de conectarse:

| | WhatsApp por QR (este puente) | API oficial de Meta |
|---|---|---|
| ¿Quién sostiene la conexión 24/7? | Nosotros (un contenedor) | Meta; nosotros solo recibimos avisos |
| ¿Quién guarda las llaves de cifrado? | Nosotros: miles, y crecen | Meta |
| Si el sistema se cae un rato | Al volver le llega todo de golpe | Meta reintenta cada mensaje por separado |
| ¿Algo crece sin control? | Sí (llaves por contacto, pre-keys) | No |
| Riesgo de bloqueo del número | Sí, sube con el volumen | No, si se respetan las reglas de Meta |

**Recomendación:** la **API oficial como canal principal** (es lo que ya usa D'CASA desde el 2026-11-02); el QR, **solo
de respaldo** o sobre un segundo número. Con mucho volumen, el QR no: todo lo que causó esa caída crece con el volumen,
y el riesgo de bloqueo también. Con la API oficial lo que se vigila es otra cosa (el costo de la IA, las plantillas que
Meta cobra, la calidad del número y no procesar dos veces el mismo aviso de Meta); está en [JUAN_CANALES.md](JUAN_CANALES.md).

## 9. Qué guarda el puente y qué no

- **Guarda**, cifrada, la sesión de WhatsApp (lo que evita escanear el QR cada vez) y sus copias de 7 días.
- **No guarda** los mensajes ni los archivos de los clientes: pasan directo al asistente. La única excepción
  son los mensajes que el asistente no pudo recibir, que esperan cifrados hasta 48 horas.
- **En los registros del sistema nunca** aparece el QR, una contraseña, un texto de cliente ni un número de
  teléfono completo (solo los últimos 4 dígitos).
- Los archivos que **recibimos** de clientes tienen tope de tamaño (fotos y audios hasta 10 MB, documentos y
  videos hasta 12 MB); si uno pasa, el asistente igual recibe el mensaje y sabe que había un archivo.
- Una foto de comprobante de pago o de identidad **no la ve la IA**: se anota para una vendedora (regla del
  asistente, docs/JUAN.md).

## 10. Cuánto cuesta

El contenedor del puente encendido todo el mes se midió en el CRM de origen en **≈ $1.50 a $2.00 al mes**,
dentro del plan de Cloudflare que ya pagas. (La alarma que lo vigila cada 30 segundos no se ha medido aún;
se mirará a las 24 horas del primer despliegue.) La copia en R2 está apagada: si la enciendes, es otro recurso
(centavos). Un contenedor más grande (`basic`) costaría **≈ $7 al mes**; ver el apartado G antes de decidirlo.

Los arreglos del 24-nov (vigilante paciente, avisos, autolimpieza, métricas) **no cuestan nada**: corren dentro de lo
mismo que ya existe (unas filas más en la base del propio puente).

## 11. Decisiones que te tocan

1. **El número** que se vincula (tú lo decides al final). Recomendación: no el de ventas +507 6026-1919 si
   puedes evitarlo (sección 8).
2. ¿Quieres el **aviso por Telegram**? Necesita `TELEGRAM_BOT_TOKEN_JUAN` y `ALERTA_TELEGRAM_CHAT`.
3. ¿Quieres una **segunda copia de la sesión en R2**, fuera del sistema (protege si se borra el Worker por
   error)? Está apagada. Encenderla es un cambio pequeño de configuración y un bucket nuevo.
4. ¿Cuándo pasar al **plan B**? (sección 8).
5. **Las decisiones de infraestructura** que dejó la caída del 24-nov (contenedor más grande, forma nueva de pedir
   contenedores, una cola entre el puente y Juan): apartado G, con su costo.
6. **El horario de atención y la hora sin mensajes** del aviso «no entra ningún mensaje» (hoy: lunes a sábado,
   9:00–18:00, el que publica la web de Baby Caleb; 60 minutos). Se cambian en `puente-wa/wrangler.jsonc`.

---

# Apéndice para quien opera (técnico)

Todo con `WA_TOKEN` (**del gestor de contraseñas, no del chat**) en la variable `WA_TOKEN` de tu terminal:
`export WA_TOKEN='…'` y `PUENTE=https://dcasa-puente-wa.dcasapty.workers.dev` (o el de staging). El token va
siempre en la cabecera `Authorization: Bearer`; **nunca en la URL** (no se acepta).

## A. Rutas (todas con token salvo `/health`)

| Ruta | Para qué |
|---|---|
| `GET /health` | «ok». Sin token. |
| `GET /api/estado` | `estado` (`conectado` · `necesita_qr` · `desconectado` · `iniciando` · `apagado` · `sin_configurar`), `conectado`, `ocupado` (sin conexión pero avanzando: no reiniciar), `desconectado_min`/`desconectado_desde`, la sesión (`vinculado`, `instalacionCompleta`, `siguiente`, `sinSubir`, `preKeys`…), contadores, cuota, copias, `pendientes`, `secretos_faltantes`. Además (2026-11-24): `contenedor.metricas` (memoria rss/heap y pico, % de CPU de un núcleo —en `lite` el techo es ~6 %—, atraso del bucle de eventos, llaves escritas por clase y mensajes en los últimos 15 min, colas, reconexiones de la última hora, minutos desde el último mensaje), `contenedor.sincronizando`/`intentoEnCurso`/`ultimaReconexion` (atrasados atendidos y sin contestar), `ultimas_metricas` (la última lectura, aunque el contenedor ya no conteste), `actividad` (lo que escribió la sesión: últimos 15 min y hora por hora de las últimas 24 h; si una hora solo tiene `preKeysNuevas`, estaba en bucle), `paciencia` (gracia, reinicios seguidos, cuánto falta para el próximo martillo), `alarmas` y `poda` (respaldo y última poda). Sin `WA_TOKEN` configurado responde igual, sin token, pero solo con los **nombres** que faltan. |
| `GET /api/qr` | El QR como imagen (`data:image/png;base64,…`) mientras sirve (60 s el primero de la tanda, 20 s los demás, lo que Baileys lo deja vivo) con `venceEnMs`; `null` si ya está conectado o si su conexión se cerró. `estado`: `esperando-qr`, `vinculando` (ya se escaneó), `generando` (preparando otro), `conectada`… Pedirlo es lo que mantiene vivas las tandas de códigos (ver «QR a pedido»). Sin caché. Nunca se imprime en registros. |
| `POST /api/presencia` | `{para, estado:"composing"\|"paused"}`: «escribiendo…» mientras Juan piensa. El puente lo repite cada 10 s hasta que empieza el envío, llega `paused` o pasan 90 s. Solo a quien nos escribió y si todavía se le puede contestar (topes del día y de la persona); no escribe mensajes ni gasta cupo. |
| `POST /api/foto-perfil` | `{para}` (celular, jid de persona o `@lid`) → 200 `{ok, mime, base64}` con la foto pequeña de WhatsApp (`profilePictureUrl(jid,'preview')`, bajada solo de `pps.whatsapp.net` / `mmg.whatsapp.net`, hasta 300 KB); 404 si no tiene foto o no la deja ver (lo normal); 400 destino inválido (grupos y estados nunca); 409 sin conexión; 502 la descarga falló. No escribe nada ni cuenta para los topes de envío. |
| `POST /api/enviar` | `{para, chunks:[…], medios?:[{tipo:"imagen\|documento", url, nombre?, mime?, pie?}]}`. Respuestas: 200 `{ok, id_mensaje, ids, enviados}`; 400 cuerpo inválido; 409 sin conexión; 422 medio rechazado; 429 tope (`Retry-After`); 502 falla (con `parcial` e `ids` de lo que sí salió); 503 apagado o cola llena. |
| `POST /api/reiniciar` | Destruye y levanta el contenedor (**no pide QR**). Tras desplegar una imagen nueva, úsalo para que la tome. |
| `POST /api/desvincular` | Cierra la sesión en WhatsApp, borra la sesión guardada **entera** (credenciales, llaves y pre-keys de la identidad vieja; antes queda una copia) y abre una sesión nueva: en segundos hay un QR, sin «Reiniciar» (2026-12-02). |
| `GET/POST /api/copias` · `GET /api/copias/exportar?id=` | Listar · sacar una copia ahora · bajar una copia (cifrada) como archivo. |
| `POST /api/restaurar` | Ver B. |
| `POST /api/podar` · `POST /api/podar/deshacer` | Podar pre-keys a mano: deja las **1.000 de número más alto**, guarda lo borrado (cifrado) 14 días y **nunca toca `creds`** · devolver a la sesión las de la última poda. La poda también corre sola (`puente-wa/src/poda.ts`): una vez por semana si hay más de 2.000 y el canal está sano, o de emergencia (una vez al día) tras 30 min de la alarma «solo pre-keys». |
| `POST /api/recifrar` | Recifrar con la clave nueva (C). |
| `GET /api/apartados` | Los mensajes de clientas que se **apartaron** tras fallar 5 veces mientras otros sí entraban (apartado H): `{ok, total, apartados:[{id, llego_hace_min, apartado_hace_min, intentos, vencido}]}`. **Nunca** el mensaje ni el número (siguen cifrados). `vencido`: llegó hace más de 48 h y ya no se entrega. |
| `POST /api/apartados/reintentar` | Los devuelve a la fila de pendientes, **primero y en orden** (con su mismo id) y con los intentos en cero; la próxima vigilancia (≤ 30 s) se los entrega a Juan como a cualquier pendiente. → `{ok, devueltos, vencidos, sin_lugar, quedan_apartados, pendientes, mensaje}`. Idempotente: otra vez da `devueltos: 0`. Los de más de 48 h no vuelven; si la fila está llena (500), los que no caben se quedan apartados. |
| `/puente/*` | Solo del contenedor, con **su** token (derivado del `WA_TOKEN` por HMAC). Con `WA_TOKEN` no se abren, y con el del contenedor no se abre `/api/*`. |

Variables (en `puente-wa/wrangler.jsonc`): `PUENTE_ACTIVO`, `PUENTE_BASE_URL`, `MEDIOS_HOSTS_PERMITIDOS`
(dominios de los que se descargan medios: por defecto `dcasapty.com` y `dcasapty.workers.dev`),
`LIMITE_POR_MINUTO`, `LIMITE_POR_DIA`, `LIMITE_POR_DESTINATARIO_HORA`, `LIMITE_FRIOS_DIA`, `ALERTA_MINUTOS`,
`ALERTA_REAVISO_MINUTOS`, `ALERTA_SIN_MENSAJES_MINUTOS` (0 = sin ese aviso), `HORARIO_INICIO`/`HORARIO_FIN` («HH:MM»),
`HORARIO_DIAS` (0 = domingo … 6 = sábado), `HORARIO_ZONA` (IANA; si el horario no tiene la forma correcta, el aviso
«sin mensajes» se apaga solo), `COPIA_R2`, `SORDERA_ILEGIBLES` y `SORDERA_MINUTOS` (el detector de «conectado pero
sordo»: 5 mensajes ilegibles en 10 minutos por defecto, apartado H), `VERIFICAR_NUMERO_FRIO` («on» si no se pone; «off»
solo como salida de emergencia si WhatsApp cambia esa consulta y empieza a negar números buenos) y
`ESPERA_ARRANQUE_ENVIO_S` (15 si no se pone, máximo 20, «0» = apagada: cuánto espera un envío a que el contenedor termine
de arrancar y abra la sesión; apartado I). El mínimo entre burbujas (1 s) no baja de eso aunque se configure menos.
El chat de Telegram de los avisos puede llamarse `ALERTA_TELEGRAM_CHAT` (el del puente) o `ALERTA_TELEGRAM_CHAT_ID` (el
nombre que usa el Worker `juan`): con el mismo valor en los dos Workers basta. **Ningún secreto nuevo.**

Los umbrales del vigilante paciente están en `puente-wa/src/comun.ts` (con el porqué de cada uno): 10 min de gracia tras
cada arranque, 5 min de vigencia de un progreso, martillo a los 10 min sin conexión ni progreso (20, 40, 60 si se
repite), «ocupado» creíble hasta 60 min, y 20 s de tope para el `/estado` de la vigilancia (no contestar no es morir). En
el contenedor (`contenedor/nucleo.mjs`): 2 min para cada intento de conexión vivo (`GRACIA_INTENTO_MS`), tandas de 25
mensajes (`LOTE_ENTRANTES`). Lo atrasado que se contesta: 15 min (`ATRASADO_VIGENTE_MS`, `lib/propios.mjs`).

Cómo Juan debe usarlo (contrato, docs/JUAN.md): el celular va en E.164 sin «+» (`50760261919`); también se
aceptan `6026-1919`, `+507 6026 1919`, `00507…` y un jid. **Grupos, estados y canales se rechazan siempre.**
Se manda primero el texto y después los medios (cada imagen con su pie). Las imágenes y documentos los
**descarga el puente** (solo `https`, solo de los dominios permitidos, direcciones públicas, redirecciones
vigiladas, tipo y tamaño comprobados con el contenido real) y se envían ya descargados.

## B. Copias y restauración de la sesión

La sesión (`creds` y llaves de Signal) vive en el SQLite del Durable Object, **cifrada con `WA_SESION_CLAVE`**
(AES-GCM). Copias:

1. **Dentro del Durable Object**, siempre: una al vincular y luego **diaria**, 7 conservadas.
2. **R2, opcional y apagada** (`COPIA_R2` = «on» + bucket `COPIAS` enlazado en `wrangler.jsonc`). El código
   **no borra** objetos de R2: la retención se pone con una regla de ciclo de vida del bucket.
3. **A mano:** `curl -H "Authorization: Bearer $WA_TOKEN" "$PUENTE/api/copias/exportar" > sesion.json`
   (cifrada). **Guarda la copia y `WA_SESION_CLAVE` en lugares distintos**: la una sin la otra no sirve.

Restaurar (cuando la sesión se dañó pero WhatsApp no la desvinculó):

```
curl -s -H "Authorization: Bearer $WA_TOKEN" "$PUENTE/api/copias"                       # ver las copias
curl -s -X POST -H "Authorization: Bearer $WA_TOKEN" "$PUENTE/api/restaurar" \
     -d '{"copia":"2026-10-09T03-17-00Z"}'                                               # sin «copia»: la más reciente
# o desde un archivo exportado:  -d '{"archivo": <contenido de sesion.json>}'
# o desde R2:                    -d '{"origen":"r2","copia":"2026-10-09T03-17-00Z"}'
```

El puente apaga el contenedor, guarda lo que había como una copia más, comprueba que la copia se descifra con
la clave actual (si no, **no toca nada** y responde 422), la restaura de forma atómica y levanta el
contenedor con una **época nueva**. Si WhatsApp ya desvinculó el dispositivo desde el teléfono, ninguna copia
sirve: hay que escanear un QR nuevo. Si se pierde `WA_SESION_CLAVE`, las copias son inservibles.

## C. Rotar secretos

- **`WA_TOKEN`:** cámbialo en **los dos** Workers (puente y `juan`). El puente nota el cambio y reinicia solo
  el contenedor para que tome el token derivado nuevo (la sesión no se pierde). Habrá unos segundos de 401
  entre un cambio y el otro.
- **`WA_SESION_CLAVE`** (casi nunca): (1) pon la clave vieja en `WA_SESION_CLAVE_ANTERIOR` y la nueva en
  `WA_SESION_CLAVE`; (2) `POST /api/recifrar`; (3) `POST /api/copias` (las copias anteriores siguen cifradas
  con la clave vieja); (4) cuando ya no necesites las copias viejas, borra `WA_SESION_CLAVE_ANTERIOR`.

## D. Un solo escritor

Dos programas escribiendo la misma sesión de Signal la corrompen. Hay cuatro candados: `max_instances = 1`;
un único Durable Object (`idFromName("unico")`); una **cola** en el contenedor que manda de una petición a la
vez (así tampoco se entrelazan las burbujas de dos clientes); y una **época** que sube con cada arranque del
contenedor y que viaja en cada escritura: un contenedor «zombi» de una época anterior recibe 409 y no escribe.

## E. Despliegue (workflow manual)

`.github/workflows/desplegar-puente.yml` (Actions → *Desplegar puente de WhatsApp*), **solo a mano**:
`entorno` (staging / production) y `accion` (**dry-run** por defecto / desplegar). El ensayo corre tipos,
pruebas, la configuración de Wrangler de los dos entornos y construye la imagen, sin tocar Cloudflare. Para
desplegar usa **solo** `CLOUDFLARE_API_TOKEN` y `CLOUDFLARE_ACCOUNT_ID` (con permiso *Cloudflare Images: Edit*
para subir la imagen); no lee ni sube secretos del puente, y el primer despliegue sale bien sin ellos.
Comprueba antes que exista el Worker `dcasa-juan` (producción) o `dcasa-juan-staging` (staging), porque el
puente lo enlaza por service binding y Cloudflare no despliega un enlace a un Worker que no existe.
**Orden:** `juan` primero, puente después, secretos en el panel al final. Wrangler va **fijado** por el
`package-lock.json` (una versión nueva rompió el despliegue del CRM de origen sin que nadie tocara nada).
**Staging** (`dcasa-puente-wa-staging`) tiene su propia sesión y su propio contenedor: vincúlale siempre un
número de **pruebas**, nunca el del negocio, y nunca el mismo número en los dos entornos (se expulsarían).

## F. Tropiezos que ya pagó el CRM de Baby Caleb, y dónde quedaron cubiertos

| Tropiezo | Cómo queda cubierto aquí |
|---|---|
| El contenedor vive mientras vive su Durable Object (una noche muda) | El DO extiende `Container`, vigila por `schedule()` cada 30 s sin retroceso y renueva la actividad; **un cron cada minuto** revive la cadena si se cortó. Un solo dueño programa. |
| Un fallo al reconectar cortaba la cadena para siempre | `programarReconexion` encadena siempre el siguiente intento; el vigilante interno rescata sockets «zombi». |
| Dos sockets sobre el mismo número se expulsan | `cerrarAnterior()` + generaciones, `max_instances = 1`, época. |
| Vinculaba y se caía a los segundos (812 llaves en <30 s) | Almacén **por lotes**: una petición lleva todo el lote; probado con 812 llaves. `instalacionCompleta` (`sinSubir == siguiente`) es la señal que de verdad dice «terminó de instalarse». |
| 401 «mudo» por un token con caracteres fuera de ASCII | `WA_TOKEN` se exige ASCII (se reporta en `/api/estado`); el token del contenedor es hexadecimal. |
| Error 1042 al llamar Worker a Worker por URL pública | Todo por **service binding** (`JUAN`). |
| El bot contestaba encima de la dueña | Cada envío anota su id **antes** de enviar; un mensaje propio no anotado = persona → `propio:true`. Los ids se recuerdan 2 h en el DO (sobreviven a reinicios). |
| Conversaciones fantasma por estados/grupos | `esChatDeUnaPersona` al entrar y al salir. |
| Notas de voz y fotos llegaban vacías | Se descargan en el momento y viajan en base64; si no se puede, se dice (`medio_omitido`). |
| `unhandledRejection` mataba Node 22 | Capturado en `servidor.mjs`. |
| QR vencido → «revisa tu conexión» | El QR se sirve solo mientras Baileys lo deja vivo (60 s / 20 s), se olvida al cerrarse su conexión y nunca sale con la sesión conectada (2026-12-02; antes 45 s, también de una conexión ya cerrada). |
| **2026-12-02: vincular solo funcionó al décimo intento** | Ver «Vincular por QR sin tropiezos» abajo. |
| `npx wrangler@4` rompió el despliegue | Wrangler fijado en el lock; el workflow usa `npm ci`. |
| Una prueba que pasa no dice que el sistema funcione | Prueba de punta a punta (`test/integracion.test.ts`) y el estado muestra `instalacionCompleta`. |
| **24-nov-2026: 14 h en bucle al volver de un corte** (vigilante impaciente + avalancha de lo atrasado + 15.934 pre-keys en un `lite`) | Vigilante paciente, reconexión liviana, autolimpieza de pre-keys, avisos y métricas: detalle en la tabla de abajo. Prueba de carga: `test/carga.test.ts`. |
| Lo que llegaba mientras el puente estaba desconectado se tiraba entero | Baileys 7 lo entrega como `append`; antes todo `append` era «historial». Ahora lo de ≤ 15 min se contesta y lo más viejo se cuenta y se avisa (`lib/propios.mjs`). |

### Auditoría contra el informe de la caída del 24-nov-2026

Cada recomendación del informe del CRM de Baby Caleb, contra este puente (rutas dentro de `puente-wa/`):

| Recomendación del informe | Antes | Ahora | Dónde |
|---|---|---|---|
| Gracia tras cada arranque | **Faltaba** (reconectar desde la 1.ª vigilancia) | 10 min sin pedir reconectar ni destruir | `src/comun.ts` (`GRACIA_TRAS_ARRANQUE_MS`), `src/vigilancia.ts` (`aplicarVigilancia`) |
| No pedir reconectar mientras conecta | **Faltaba**: `/reconectar` cortaba el intento en curso; el vigilante interno lo reciclaba a los 30 s | `/reconectar` respeta un intento vivo; el intento vivo tiene 2 min; el DO no lo pide si el contenedor dice `intentoEnCurso` | `contenedor/nucleo.mjs` (`GRACIA_INTENTO_MS`, `intentoEnCurso`, ruta `/reconectar`), `src/vigilancia.ts` |
| No matarlo solo porque tarda en contestar | **Faltaba**: se destruía a la 5.ª vigilancia sin conexión (≈2,5 min), avanzara o no | Solo tras 10 min sin conexión **ni progreso** (llaves de tráfico o mensajes, vistos en el DO), y cada reinicio seguido espera el doble (20, 40, 60). Sin respuesta pero con progreso = «ocupado». El `/estado` de la vigilancia espera 20 s (no 4) y no contestar no es morir | `src/comun.ts`, `src/vigilancia.ts`, `src/puente-do.ts` (`vigilar`, `#estadoDelContenedor`), `src/almacen.ts` (`wa_actividad`) |
| No procesar historial viejo | **A medias**: `syncFullHistory: false`, pero Baileys igual bajaba el historial «RECENT» | Solo se baja lo chico y necesario (arranque inicial con los mapas de LID, nombres) | `contenedor/lib/historial.mjs`, `contenedor/nucleo.mjs` (`shouldSyncHistoryMessage`) |
| Atender los mensajes de a pocos | **A medias**: entrega a Juan de uno en uno (fila), pero un paquete grande se recorría de un tirón | Tandas de 25 cediendo el turno; caché de llaves de Baileys (menos viajes al Worker por mensaje) | `contenedor/nucleo.mjs` (`LOTE_ENTRANTES`, `alLlegarMensajes`, `makeCacheableSignalKeyStore`) |
| Descargar fotos y audios en fila | **Ya cubierto** (fila de entrantes, una a la vez) | Igual, ahora con prueba que lo exige | `contenedor/nucleo.mjs` (`colaEntrantes`), `test/nucleo.test.ts`, `test/carga.test.ts` |
| Limpieza automática de pre-keys (~1.000, con respaldo) | **A medias**: solo a mano (`/api/podar`), sin respaldo, y elegía «las más nuevas» por fecha | Automática (semanal con el canal sano si hay > 2.000; de emergencia tras 30 min de «solo pre-keys»), por **número**, con respaldo de 14 días y `POST /api/podar/deshacer`; nunca toca `creds` | `src/poda.ts`, `src/almacen.ts` (`podarPreKeys`, `wa_prekeys_podadas`), `src/router.ts` |
| Alarma «solo se escriben pre-keys» | **Faltaba** | 3 ráfagas en 15 min sin tráfico ni mensajes → aviso; avisa también cuando se recupera | `contenedor/lib/llaves.mjs`, `src/alarmas.ts`, `src/puente-do.ts` (`#anotarLlaves`) |
| Alarma «no entra ningún mensaje» en horario | **Faltaba** | 60 min sin mensajes de clientas, lunes a sábado 9:00–18:00 (Panamá), contados desde la apertura | `src/alarmas.ts`, `wrangler.jsonc` (`HORARIO_*`, `ALERTA_SIN_MENSAJES_MINUTOS`) |
| (Extra) Reconexiones en bucle | **Faltaba** | 4 arranques o 6 reconexiones en una hora → aviso con el código de salida y el pico de memoria | `src/alarmas.ts`, `src/puente-do.ts` (`onStart`, `onStop`) |
| Memoria y procesador en `/estado` | **Faltaba** (por eso no se supo si el 137 era memoria) | rss/heap y pico, % de CPU, freno por cgroup, atraso del bucle; la última lectura queda en el diario y sale en el log al morir | `contenedor/lib/metricas.mjs`, `contenedor/servidor.mjs`, `src/puente-do.ts` (`ultimas_metricas`, `onStop`) |
| Avisar por Telegram | **Ya cubierto** (el mismo bot de Juan, `TELEGRAM_BOT_TOKEN_JUAN`) | Se reutiliza; el chat vale también con el nombre de Juan (`ALERTA_TELEGRAM_CHAT_ID`). Ningún servicio ni secreto nuevo | `src/alertas.ts` (`chatDeAvisos`) |
| Responder a mano a quien escribió durante la caída | **Faltaba** (no había forma de saberlo) | Lo de ≤ 15 min se contesta solo; del resto llega un aviso con cuántas conversaciones | `contenedor/lib/propios.mjs` (`ATRASADO_VIGENTE_MS`), `src/alarmas.ts` (`avisoDeAtrasados`) |
| Prueba de carga antes de salir en vivo | **Faltaba** | Simulada: 6.000 atrasados + inicio de sesión lento + `/estado` colgado 45 min + bucle de pre-keys. **Pendiente** la de verdad, con WhatsApp real, en staging | `test/carga.test.ts` |
| Contenedor más grande (`basic`) | `lite` | **Sin cambiar: decide el dueño** (cuesta dinero) | apartado G |
| `scheduling_policy: "durable_object"` | `default` | **Sin cambiar**: la librería todavía no lo soporta | apartado G, comentario en `wrangler.jsonc` |
| Cola (Cloudflare Queues) entre el puente y Juan | — | **No hace falta hoy** (ya hay fila y respaldo durable); propuesta | apartado G |

Pendiente de medir en producción real: el costo de 24 horas del Durable Object con su alarma, y todo lo que
solo se ve con WhatsApp de verdad (la primera vinculación, el primer día de uso y una vuelta real de un corte largo:
cuánta memoria y CPU marca `/api/estado` en ese momento).

### Vincular por QR sin tropiezos (2026-12-02)

El dueño vinculó el número de prueba y solo funcionó al décimo intento. Lo que se encontró y cómo quedó:

| Qué pasaba | Cómo queda |
|---|---|
| Justo después de escanear, WhatsApp pide reconectar (cierre 515) y el puente reconectaba en 1 s **releyendo** las credenciales antes de que terminara de guardarlas: el vínculo fallaba o salía otro QR. | `conectar()` espera las escrituras pendientes (hasta 10 s) y, si lo guardado no está vinculado pero lo de memoria sí, usa lo de memoria y lo vuelve a guardar. Las credenciales se guardan en orden (una vieja nunca pisa a una nueva). |
| Se mostraba un QR de una conexión ya cerrada (hasta 25 s) y el primero se escondía a los 45 s aunque valía 60. | Cada QR vale lo que Baileys lo deja vivo y se olvida al cerrarse su conexión. La pantalla muestra la cuenta atrás. |
| Entre una tanda de códigos y otra la espera crecía hasta 60 s, y el puente abría tandas aunque nadie mirara. | **QR a pedido:** mientras la pantalla pide el QR (cada 2 s), al acabarse una tanda sale otra en 1 s, sin espera creciente y sin contarla como caída. Si nadie lo pide en 5 min, queda quieto en «esperando-qr» hasta el próximo «Mostrar el QR». Una tanda que dura menos de 30 s es una falla: espera creciente (nunca un bucle). |
| Pasados 10 min de intentos, la vigilancia veía «cerrada» entre tandas y pedía reconectar o destruía el contenedor… con el QR en pantalla. Un `/reconectar` en el momento justo abría una segunda conexión que cerraba la del QR. | El contenedor dice `vinculando` (sin sesión vinculada, o con un QR mostrado hace menos de 5 min) y la vigilancia lo trata como «esperando a una persona». `/reconectar` se ignora mientras un `conectar()` sigue leyendo la sesión. |
| La versión de WhatsApp Web se consultaba a GitHub en cada conexión y sin tope (también en la reconexión de después de escanear). | Una vez por proceso, con tope de 3 s; si no contesta, la que trae Baileys. |
| «Desvincular» borraba solo las credenciales: quedaban las llaves de la identidad vieja (y la poda, que conserva las pre-keys de número más alto, podía quedarse con ellas), y el QR nuevo solo salía tras «Reiniciar». | Borra la sesión entera (con copia, `/puente/sesion-nueva`, solo el escritor vigente) y abre una nueva: el QR sale en la misma pantalla. Lo mismo si el teléfono desvincula: al pedir el QR, sesión nueva. |
| Tras escanear, si el contenedor tardaba más de 4 s en contestar, la pantalla decía «arrancando» y daban ganas de volver a empezar. | Con sesión guardada dice «ocupado» («terminando de instalar la sesión; no lo reinicies»); antes de eso, «Vinculando…». |

**Respuestas más rápidas (mismo día).** La foto de perfil de quien escribe se pide **después** de contestar (le sumaba
hasta 8 s a la primera respuesta de cada conversación). «Escribiendo…» mientras Caleb piensa (`POST /api/presencia`).
Y dos decisiones del dueño (2026-12-02): la ráfaga espera **7 s** (antes 15; `BUFFER_SEGUNDOS` del Worker `juan`) y el
«escribiendo» de cada burbuja dura **como mucho 3 s** (antes 5; 30 ms por letra; la pausa de «leer» y la de entre
burbujas no cambiaron, `contenedor/lib/ritmo.mjs`).

**Para decidir `lite` o `basic` con datos:** Brian/MCP `estado_del_whatsapp` (Gerencia y administradores, solo
lectura) da la memoria (y su pico), el procesador y cuánto estuvo frenado por el tope, el atraso del bucle, las colas,
las reconexiones de la última hora, cómo terminó la última vez (p. ej. código 137) y cuántos QR generó. Sale de
`GET /api/estado` por el Worker `juan` (`GET /odoo/whatsapp-estado`), campo por campo: nunca el QR, claves, la sesión
ni el número.

**El teléfono apagado.** Con dispositivos vinculados (lo que usa el puente), WhatsApp dice que el vinculado sigue
funcionando sin el teléfono conectado, pero lo cierra si el teléfono principal no se usa en unos 14 días. Es lo que
publica WhatsApp; no se probó aquí. Si WhatsApp lo cierra, el puente queda «desvinculado», avisa por Telegram a los
10 min y Conexiones pide escanear un QR nuevo.

**El aviso «Finalizó la sincronización con WhatsApp en macOS» del teléfono, según el código, no sale del puente.** El puente se presenta
como «Baby Caleb Panama» con tipo de navegador Chrome (`NAVEGADOR_POR_DEFECTO`); Baileys solo se anuncia como Mac si se
le pide `["Mac OS", "Desktop", …]` con el historial completo, y aquí no es así. Una reconexión no vuelve a sincronizar
el historial (WhatsApp solo lo manda al vincular un dispositivo nuevo). Ese aviso es de una sesión de WhatsApp en una
Mac (la app de escritorio o WhatsApp Web en Safari): en *WhatsApp › Dispositivos vinculados* el puente aparece como
«Baby Caleb Panama»; si hay otro con «macOS» o «Mac», es ese.

## G. Decisiones de infraestructura (propuestas; nada de esto está aplicado)

Cifras de la documentación de Cloudflare (noviembre de 2026; revisarlas el día que se decida). Los mínimos incluidos en
el plan de $5 (25 GiB-hora de memoria, 375 vCPU-minuto, 200 GB-hora de disco al mes) **se comparten con el contenedor de
Odoo**, así que para el puente se cuenta el precio completo.

1. **Contenedor `basic` en vez de `lite`** (¼ de procesador y 1 GiB en vez de 1/16 y 256 MiB).
   - Costo aproximado encendido 24/7: `lite` ≈ $1.64 de memoria + $0.37 de disco ≈ **$2/mes**; `basic` ≈ $6.57 +
     $0.74 ≈ **$7.30/mes** (+ CPU solo por uso real: centavos con el tráfico de hoy). Diferencia: **≈ $5.30/mes**.
   - Recomendación: **quedarse en `lite` mientras los números lo permitan** (es lo que decidió el CRM de origen tras la
     caída: el PR #41 se cerró sin publicar) y decidir con datos: si `/api/estado` muestra `rssMaximoMB` por encima de
     ~200 MB, `cpu.porcentaje` pegado al ~6 % o `bucle.retrasoP99Ms` de varios segundos al volver de un corte, o llega el
     aviso de «bucle» con código 137, pasar a `basic`. Es una línea en `wrangler.jsonc` (los dos entornos) y un despliegue
     (y subir el tope del heap: apartado H, «Pasar a `basic`»).
2. **`scheduling_policy: "durable_object"`** (la forma nueva de pedir contenedores; `default` quedó obsoleta).
   - Costo: **$0**. Y como el puente **nunca se ha desplegado**, cambiarla antes del primer despliegue real no exige
     migrar nada (en una app ya creada la política es inmutable y habría que crear otra y mudar la sesión).
   - Por qué no se hizo ya: la política está **en beta**, exige declarar la imagen en `images` y pasarla (con el tamaño)
     a `ctx.container.start()`, y `@cloudflare/containers` 0.3.7 —la última publicada— no lo hace. Recomendación: hacer el
     cambio **antes del primer despliegue real**, cuando la librería lo soporte (o con un `start()` propio, probado en
     staging). Ayudaría además con el error «There is no container instance that can be provided to this Durable Object»
     que el CRM de origen vio entre reinicios con `max_instances = 1`.
3. **Una cola (Cloudflare Queues) entre el puente y Juan.**
   - Costo: con el volumen del CRM de origen (1.200–1.800 mensajes por semana, ~8.000 al mes × 3 operaciones) queda
     dentro del millón de operaciones incluido: **$0**.
   - Por qué no hace falta hoy: este puente ya tiene lo que la cola daría. Los mensajes van a Juan **de uno en uno**
     (fila en el contenedor) y, si Juan no está, quedan **guardados y cifrados hasta 48 h** y se reintentan en orden
     (`wa_pendientes`). Además, un mensaje de Queues admite 128 KB y aquí viajan fotos y documentos de hasta 12 MB: habría
     que subir los archivos a R2 y mandar solo la referencia, y cambiar el Worker `juan` para que consuma la cola. Es un
     cambio de infraestructura en dos Workers: si algún día el volumen lo pide, se propone aparte.
4. **La API oficial como canal principal** (sección 8): es la que de verdad quita este tipo de caída.

## H. Arranque, memoria y «conectado pero sordo» (2026-12-10)

**Lo que pasó en producción.** El puente quedó «conectado pero sordo»: el socket abierto, el contenedor diciendo
«conectada», la vigilancia viéndolo sano… y ningún mensaje de clientas se podía abrir. Antes hubo una salida con
código 137 y 23 reinicios forzados. Lo que se encontró en el código y cómo quedó (rutas dentro de `puente-wa/`):

| Qué pasaba | Cómo queda | Dónde |
|---|---|---|
| **Dos arranques a la vez.** El vigilante, una petición de Juan y la librería (`containerFetch` arranca solo si el contenedor no está) podían arrancar el contenedor en paralelo: dos épocas, y el que arrancó primero seguía escribiendo llaves con la época vieja. | Un solo arranque a la vez (`#arrancar`, «single-flight»): quien llega mientras otro arranca espera ese mismo arranque. También los de la librería: `startAndWaitForPorts` está sobrescrito y pasa por ahí. Cada arranque en frío sube la época. Un reinicio a propósito destruye primero el contenedor que haya (si no, subía la época sin reiniciar nada). | `src/puente-do.ts` (`#arrancar`, `#arrancarSolo`, `startAndWaitForPorts`), `test/puente-do.test.ts` («un solo arranque»), `test/ayuda/contenedor-falso.ts` (`imitarLibreria`) |
| **Ojo, comprobado en la librería:** `containerFetch` de `@cloudflare/containers` 0.3.7, si el arranque falla, **devuelve** una respuesta 500/503 en vez de lanzar. Un `try/catch` alrededor no ve ese fallo. | Por eso el arranque se hace antes y aparte (`#arrancar()`), y solo después se llama a `containerFetch`. | `src/puente-do.ts` (`#enviarConTopes`) |
| **Llaves que no se guardaron.** Si el Worker no aceptaba una escritura de llaves (red, 5xx), el contenedor seguía con las llaves nuevas en memoria y las viejas guardadas: la próxima vez que se leyera la sesión, no coincidían. | Cada escritura se reintenta (0, 1, 3 y 6 s; red, 5xx, 408 y 429). Un 409 (ya no es el escritor vigente) no se reintenta. Si un **lote de llaves** falla del todo, o llega un 409, el contenedor se reinicia solo con el código **75** y relee la sesión guardada **sin pedir QR**. Las credenciales y la sesión nueva no provocan esa salida (romperían el vínculo justo después de escanear). Al recibir SIGTERM espera hasta 8 s a que terminen las escrituras (10 s de tope duro). | `contenedor/lib/auth-remoto.mjs` (`ESPERAS_ESCRITURA_MS`, `EscritorObsoleto`), `contenedor/lib/salida.mjs`, `contenedor/nucleo.mjs` (`pedirSalida`, `cerrarConOrden`), `contenedor/servidor.mjs` (`cerrarYSalir`) |
| **Sordo sin que nadie lo vea.** Un mensaje que no se puede descifrar llega como «stub» de tipo 2 (CIPHERTEXT) o, si faltan las llaves, Baileys lo rechaza **sin entregarlo nunca**: solo queda un `logger.error(…, "failed to decrypt message")`. | El contenedor cuenta cada ilegible de un chat de una persona (no los propios, una vez por id), también los que solo se ven en el registro (un logger que intercepta ese mensaje), y se los avisa al Durable Object (`POST /puente/ilegibles`, solo de la época vigente). El detector (`src/sordera.ts`), **a cualquier hora**: con `SORDERA_ILEGIBLES` (5) o más ilegibles en `SORDERA_MINUTOS` (10) y **más ilegibles que legibles**, reinicia el contenedor **una vez** y avisa por Telegram; si después sigue sordo, avisa «**Hace falta vincular con QR de nuevo**» (cada `ALERTA_REAVISO_MINUTOS` mientras siga); tras 10 minutos sanos, se da por resuelto. Se compara con los mensajes que **llegaron abiertos** al Worker, no con los entregados a Juan: un Juan caído no parece un puente sordo. | `contenedor/lib/ilegibles.mjs`, `contenedor/nucleo.mjs` (`alIlegible`), `src/sordera.ts`, `src/router.ts`, `src/puente-do.ts` (`vigilar`, `anotarIlegibles`) |
| **Memoria: 137 sin aviso.** V8 calcula el tope del heap con la memoria **que ve la máquina** (la mitad). Si la máquina reporta más que el tope real del contenedor, el heap crece de más y el sistema lo mata con 137 a mitad de un envío. | (1) Tope fijo del heap: `NODE_OPTIONS=--max-old-space-size=128` (la mitad de 256 MiB, lo mismo que V8 calcularía si viera bien; 160 quedaría por encima). (2) Reinicio ordenado por memoria: si la memoria del proceso pasa del **85 %** del tope (≈ 217 MB en `lite`) en **dos vigilancias seguidas** (el vigilante interno mira cada 30 s), el contenedor espera un momento sin envíos ni entregas (2 min como mucho) y sale con el código **76**. (3) Las descargas de fotos, audios y documentos entrantes tienen tope de tamaño **mientras se bajan** (no después) y de tiempo (45 s). | `contenedor/Dockerfile`, `contenedor/nucleo.mjs` (`MEMORIA_UMBRAL_FRACCION`, `revisarMemoria`), `contenedor/lib/entrante.mjs` (`descargarConTope`), `test/despliegue.test.ts` |
| **Un mensaje que no entra tapaba a los demás.** Un pendiente que Juan rechazaba siempre se reintentaba primero, una y otra vez. | Tras **5** fallos (≈ 15 min con la espera creciente) se **aparta**, pero solo si en la misma pasada otro sí entró (con Juan caído no se aparta nada). Los apartados **no se reintentan solos** y se guardan 48 h; `/api/estado` dice cuántos hay (`pendientes_apartados`). **Reintentarlos a mano** (2026-12-10): `POST /api/apartados/reintentar` los devuelve a la fila, primero y en orden, con los intentos en cero (idempotente; los de más de 48 h no vuelven), y `GET /api/apartados` los lista sin el mensaje ni el número. Lo mismo desde Odoo (Conversaciones › Conexiones: aviso «quedaron apartados» y botón «Reintentar los mensajes apartados», solo si hay) y por Brian/MCP `reintentar_mensajes_apartados` (construcción, Gerencia y administradores); `estado_del_whatsapp` la nombra cuando hay apartados. Si el cliente escribió hace más de 2 h, Juan lo guarda sin contestarlo solo (`MENSAJE_VENCIDO_MS`); si vuelve a fallar 5 veces mientras otros entran, se aparta otra vez. | `src/puente-do.ts` (`PENDIENTE_INTENTOS_MAX`, `#drenarPendientes`, `reintentarApartados`), `src/almacen.ts` (`wa_apartados`, `listarApartados`, `devolverApartados`), `src/router.ts`; `juan/src/odoo-panel-conexiones.ts`; Odoo `panel_juan.py` (`mensajes_apartados`, `reintentar_apartados`), `herramientas_conversaciones.py` |
| **Envío dudoso.** Baileys guarda las llaves de un envío **después** de mandarlo: si ese guardado falla, el mensaje ya salió. Reintentarlo se lo repetiría a la clienta. | El contenedor contesta 502 con `dudoso: true` (y lo que salió antes); el Durable Object, si pierde al contenedor a mitad, también. Juan lo trata como `EnvioDudosoError`: **no lo reintenta**, anota lo que salió seguro y pasa la conversación a una persona. Cada envío lleva un nombre (`id_envio`): el mismo pedido otra vez (el reintento de Juan, o Odoo repitiendo con su `id_envio`) devuelve el primer resultado **sin reenviar**, durante 15 min. Juan arma el nombre con el `id_envio` de Odoo (o uno nuevo por envío) más cuánto ya salió. | `contenedor/lib/envio.mjs`, `contenedor/lib/contrato.mjs` (`ID_ENVIO_VALIDO`), `src/puente-do.ts` (`enviar`), `src/almacen.ts` (`wa_envios_hechos`), `juan/src/canales/whatsappQr.ts`, `juan/src/motor/conversacion.ts` (`emitir`) |

**Las salidas propias.** El Durable Object reconoce los códigos 75 y 76 en `onStop`: los dice con palabras en
`latido.ultimaSalida`, los cuenta aparte (`latido.salidasPropias`, `latido.ultimaSalidaPropia`) y la vigilancia vuelve a
levantar el contenedor en ≤ 30 s, con época nueva y la sesión guardada (sin QR).

**Dónde se ve.** `GET /api/estado` (`lectura`, `latido.salidasPropias`, `pendientes_apartados`; el detalle de los apartados en
`GET /api/apartados`; el contenedor da además
`mensajes.ilegibles`, `enviosDudosos` y `saliendo`), y de ahí, campo por campo, Juan (`saludDelPuente`,
`juan/src/odoo-panel-conexiones.ts`), Odoo (`estado_whatsapp`) y Brian/MCP `estado_del_whatsapp`, que pone primero el
aviso del QR cuando el detector lo pide. Solo cuentas, fechas y palabras fijas: nunca un número, un texto o una llave.

**Pasar a `basic`** (lo decide el dueño: cuesta ≈ $5.30/mes más, apartado G). Las cifras que lo justificarían, en
`estado_del_whatsapp`: varias salidas propias con código **76** (memoria alta) en pocos días, `memoria.rss_maximo_mb`
cerca de 217 MB, o salidas con código **137** aun con el tope del heap. El cambio: `instance_type` en
`puente-wa/wrangler.jsonc` (los dos entornos) **y** subir `--max-old-space-size` a la mitad de la memoria nueva (512 con
1 GiB) en `puente-wa/contenedor/Dockerfile`; la prueba de `test/despliegue.test.ts` que hoy exige 96–128 hay que
cambiarla en el mismo cambio. El umbral del 85 % se ajusta solo (se calcula sobre el tope que lee).

**Lo que no se pudo probar aquí** (solo con WhatsApp de verdad, en staging): que el detector vea los ilegibles reales
(los «stub» y el registro de Baileys se imitan en las pruebas), cuánto tarda la sesión en recuperarse tras una salida
75, y cuánta memoria marca un día real con el tope de 128 MB.

## I. Endurecimiento traído de D'CASA (2026-12-14)

Lo que el puente de D'CASA ya hacía y este no (auditoría de D'CASA del 2026-12-03, su #160 y su `b71b483b`). Lo propio de
Baby Caleb se quedó como estaba: el `id_envio` de Juan y los envíos «dudosos», el corte de 15 minutos para lo atrasado, el
«escribiendo…» más ágil, las herramientas de Brian y los topes de envío (no se copiaron los de volumen de D'CASA).

Qué hace el puente con cada cierre de WhatsApp (`contenedor.ultimoCierre`; `contenedor.bloqueo` y `bloqueo` en
`/api/estado` cuando está bloqueado):

| Cierre | Qué significa | Qué hace |
|---|---|---|
| 401 | El teléfono quitó el dispositivo. | Desvinculado, como antes: no reconecta solo. |
| 402 · 403 · 406 | WhatsApp restringió, no deja entrar o cerró la cuenta. | **Bloqueado**: ni un intento más, aviso inmediato; la sesión no se borra. Sale con «Reiniciar» o «Desvincular». `/reconectar` contesta 409. |
| 405 | Pide una versión más nueva del cliente. | Vuelve a consultar la versión y espera al menos 60 s. Si persiste, hay que actualizar Baileys. |
| 440 | Otra sesión tomó el número. | Espera 1, 2, 4, 8 y hasta 15 minutos (el doble cada vez); vuelve a 1 min tras 30 min conectado. Buscar el otro sitio donde está vinculado. |
| 515 | WhatsApp pide reiniciar (normal al vincular). | Reconecta en 1 s la primera vez; si se repite, espera creciente. |
| Los demás (408, 428, 500, 503…) | Caída de red o del servidor. | Espera creciente con ±20 % de azar: 3, 6, 12… 60 s; tras diez fallas seguidas, 5 min. La cuenta vuelve a cero solo si la conexión aguantó **60 s** abierta (antes, al abrir: una conexión que abría y caía enseguida reintentaba siempre rápido). |

Además:

- **Plazos** en lo que puede colgarse: cada envío de texto tiene 45 s y cada archivo 120 s (`PLAZOS_DE_ENVIO`); cerrar la
  sesión, 5 s; la foto de perfil, 8 s. Un envío que no termina a tiempo libera la fila, se marca **dudoso** (Juan no lo
  repite: pudo haber salido; D'CASA lo reintenta, aquí no a propósito) y la conexión se recicla.
- **Sin QR cuando nadie mira**: sin sesión vinculada y sin nadie pidiendo el código, el puente descansa en «esperando
  QR» en vez de generar códigos solo.
- **Primer contacto**: antes de escribirle a alguien que no nos ha escrito, el contenedor comprueba que ese número tenga
  WhatsApp (la respuesta se guarda 24 h). Si no lo tiene: 422 `sin_whatsapp` y no gasta el tope de personas nuevas; si
  WhatsApp no contesta a tiempo: 503 y no sale nada.
- **Un envío espera a que el contenedor arranque** (D'CASA #160): un solo reloj de 15 s
  (`ESPERA_ARRANQUE_ENVIO_S`) para «Cloudflare todavía no da instancia» (se reintenta cada 3 s) y para el 409
  «arrancando» (la sesión todavía abre). Cabe en los 25 s que Odoo le da a Juan. Una conexión «cerrada», «esperando-qr»,
  «desvinculada» o «bloqueada» no se espera: 409 al momento. Lo reservado del tope se devuelve si no salió nada.
- **Juan devuelve los ids reales** de lo que mandó por el QR (D'CASA `b71b483b`): Odoo cruza el mensaje con WhatsApp.
- **Redesplegar no pide QR**: la sesión vive cifrada en el SQLite del Durable Object (`WA_SESION_CLAVE`) y el contenedor
  la vuelve a leer al arrancar; nada de esto cambió el formato de la sesión.
