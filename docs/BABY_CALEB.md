# Esta copia es la de Baby Caleb

Este repositorio (`juanarrietabusiness-pixel/System-Baby-Cale`) nació el **2026-11-18** como espejo exacto de
`dcasapty/D_Casa_new_word` en el commit `d2ba8ca` (463 commits de historia, `main` idéntico). El original sigue como
remoto `upstream` para traer mejoras con `git merge` (`docs/REPLICAR.md` §8). Sobre ese espejo se hacen las adecuaciones
que pide el dueño, y este archivo es su registro: **lo que no está aquí no está decidido**.

La meta del dueño: que este sistema sea una **plantilla** que se pueda seguir copiando a otras empresas, cada una con sus
datos, su marca y los nombres de sus asistentes.

## Nombres en Cloudflare (cuenta de Juancito, subdominio `juanarrietabusiness.workers.dev`)

Prefijo elegido por el dueño: «sistemaBK», que Cloudflare solo acepta en minúsculas → **`sistemabk`**.

| Antes (D'CASA) | Ahora | Qué es |
|---|---|---|
| `dcasa` | `sistemabk` | Odoo + sitio (borde y contenedor). Producción en `https://sistemabk.juanarrietabusiness.workers.dev` |
| `dcasa-staging` | `sistemabk-staging` | Ídem, de prueba. `https://sistemabk-staging.juanarrietabusiness.workers.dev` |
| `dcasa-juan` / `-staging` | `sistemabk-chatbot` / `sistemabk-chatbot-staging` | El Worker del bot de clientes (hoy «Juan») |
| `dcasa-puente-wa` / `-staging` | `sistemabk-puente-wa` / `-staging` | Puente de WhatsApp por QR (opcional; D'CASA nunca lo desplegó) |
| `dcasa-respaldos` / `-staging` | `sistemabk-production` / `sistemabk-staging` | Buckets de R2 (hay que crearlos: wrangler no los crea) |
| `dcasa-odoo` | `sistemabk-odoo` | Repositorio de la imagen en el registro de Cloudflare |

Lo que dice «dcasa» y **se queda** (decisión del dueño, 2026-11-18, para poder traer mejoras de D'CASA): el prefijo
`dcasa_` de módulos y campos, las variables `DCASA_*`, el nombre interno de la base, los User-Agent y las sales de cifrado
del puente. Ya en uso en la cuenta y **no se tocan**: `babycaleb-web`, `babycaleb-sistema(-staging)`, `babycaleb-db`,
`babycaleb-privado`, `babycaleb-respaldos` (son del sistema actual de Baby Caleb).

## Decisiones del dueño

| Fecha | Tema | Decisión |
|---|---|---|
| 2026-11-18 | Forma de copiar | Espejo tal cual del repositorio y, sobre él, las adecuaciones que el dueño pida |
| 2026-11-18 | Repositorio | Público (los minutos de Actions de uno privado no alcanzan: cada CI + despliegue ronda 1 h 30 – 2 h) |
| 2026-11-18 | Entornos | Los mismos de D'CASA: pruebas, staging y producción. Staging solo para probar; producción con todos los secretos |
| 2026-11-18 | Dominio | `babycaleb.com` se mueve **un día aparte**, cuando producción esté revisada: `docs/DOMINIO.md` |
| 2026-11-18 | ITBMS | Se queda tal cual (7 %, como D'CASA). Baby Caleb hoy no cobra ITBMS: el dueño pone la tasa en cero desde Ajustes; el día que cobre, solo cambia la tasa. **Hecho así desde el 2026-11-24:** el interruptor `DCASA_COBRA_ITBMS=0` (`docker/negocio.env`, dentro de la imagen) deja sin impuesto de venta el catálogo, la web, Juan y las cotizaciones; comprobado en staging el 2026-11-25 |
| 2026-11-18 | Catálogo | Fuera todo lo de D'CASA. Entran los artículos del inventario del dueño del 2026-11-18 con su precio y su stock, más NAT-L a $45 con 0 en stock. Sin fotos: se suben a mano |
| 2026-11-18 | Conocimiento de los asistentes | En cero: nada de D'CASA, ni preguntas por responder. Cada negocio carga el suyo (a mano o por MCP). El mecanismo no se toca |
| 2026-11-18 | Marca del panel | Logo del panel, favicon y colores del panel se cambian desde Ajustes, por empresa. La web pública la programamos nosotros |
| 2026-11-18 | Web pública | Mismo diseño, sin nombre, logo, WhatsApp ni dirección de D'CASA |
| 2026-11-18 | Políticas (privacidad y términos) | **El mismo texto de D'CASA, palabra por palabra**, incluido el párrafo de Meta Muse Spark que entrena con las conversaciones, el apartado de Socios y la frase del respaldo de Anthropic. Solo cambia la empresa: donde dice D'CASA, su RUC, dirección y correo, van los de Baby Caleb (lo que falte, `PENDIENTE`) |
| 2026-11-18 | Inteligencia artificial | Los mismos proveedores y modelos que D'CASA: **toda la IA es Meta Muse Spark nivel `-contributor`** (sabiendo que entrena con las conversaciones). Brian: `BRIAN_PROVEEDOR=openai`, `BRIAN_BASE_URL=https://api.meta.ai/v1`, `BRIAN_MODELO=muse-spark-1.3-contributor`, la llave de Meta en `BRIAN_API_KEY` (el nombre se queda). Juan: `META_AI_API_KEY` en `sistemabk-chatbot` y en *Ajustes de Juan* proveedor `meta`, modelos `muse-spark-1.3-contributor` y precios al doble como D'CASA. Sin respaldo de Anthropic. El código está optimizado para esos costos: no se cambia |
| 2026-11-18 | Contacto de la web | Los de la web actual de Baby Caleb (`Baby-caleb/content.json`): WhatsApp +507 6757-5065, babycalebpanama@gmail.com, Instagram @babycalebpanama, Lunes a Sábado 9:00-18:00, «Venta 100% online con entrega a domicilio — Ciudad de Panamá», y el logo `logo-babycaleb.png` |
| 2026-11-18 | Datos de la empresa | Los pasa el dueño después. Mientras: «Baby Caleb», Panamá, y lo demás vacío |
| 2026-11-18 | Conocimiento por MCP | Se queda como está: solo desde la pantalla (hoy no hay herramienta de Brian/MCP para cargarlo). **Cambió el 2026-12-04** (ver abajo) |
| 2026-11-18 | Plantillas de mensajes | Las de Sofía, la respuesta rápida /socios y el asunto fijo de Camila dicen el nombre de la empresa en lugar de D'CASA, y sin ofrecer Socios ni cumpleaños |
| 2026-11-18 | Presentación de los asistentes | Siguen diciendo «D'CASA» (p. ej. «Hola, soy Juan de D'CASA.») hasta el trabajo de nombres configurables |
| 2026-11-18 | Ejemplos de staging | Fuera las conversaciones de ejemplo de D'CASA; no se inventan ejemplos de Baby Caleb |
| 2026-11-18 | Socios y vendedores | Todas las cifras de `puntos.json` en PENDIENTE (ninguna de D'CASA) y el programa de vendedores apagado. No dan puntos ni comisiones hasta que el dueño ponga las de Baby Caleb; las ventas funcionan igual. Socios no tiene interruptor propio |
| 2026-11-18 | Costos | El dueño dirá qué herramientas del sistema de D'CASA se quedan y cuáles se quitan, para bajar el consumo |
| 2026-11-18 | Nombres de los asistentes | Cada empresa debe poder nombrarlos como quiera (trabajo aparte, por hacer) |
| 2026-11-19 | Marca de todo el sistema | **El branding de la web de Baby Caleb, tal cual**, en la web pública, el panel, los documentos y los correos: crema, navy, naranja y verde salvia, Montserrat y botones en pastilla. Fuera el azul, el amarillo, Anton y Oswald, y toda foto o sección de muebles. El contrato es `docs/MARCA_BABY_CALEB.md` y reemplaza las reglas de marca de D'CASA de `CLAUDE.md`. Esto cambia la decisión del 2026-11-18 «Web pública: mismo diseño» |
| 2026-11-24 | Web pública | **Igual a babycaleb.com:** la cabecera (solo el nombre y los enlaces Productos, Beneficios, Historia, Tips, Cómo comprar y FAQ), la portada, el pie y las páginas `/beneficios`, `/historia`, `/tips`, `/como-comprar` y `/faq`. Se conservan y se irán mejorando la ficha del producto, el carrito y la cuenta. Socios y Contacto salen del menú y quedan en el pie. La banda de Socios sale de la portada hasta que el programa tenga cifras. Las tallas pasan a pastillas. Auditoría de accesibilidad: 0 problemas |
| 2026-11-24 | Fotos y publicación | «Sube las fotos de Baby Caleb y publica los productos»: las de su web (`content.json`, `public/img/`) entran con el catálogo (`dcasa_catalogo/data/fotos/`, la principal y la de cada talla con su segunda foto) y se publica lo que tiene foto: Nateen de cierre, Nateen Pants y Water wipes Nateen. Una foto puesta a mano no se pisa. Velvee, Dany Baby y Fular Moon (en su web, el logo o «Foto próximamente») siguen sin publicar hasta tener la suya |
| 2026-11-24 | Asistentes de Baby Caleb | Juan (mensajería) y Andrés (chat de la web) ya no son de mueblería: hablan de pañales, toallitas y fulares, de tallas (RN a XXL) y de lo que trae cada caja, siempre con las herramientas; el nombre de la empresa sale de *Ajustes de Juan* (`nombre_publico`), nunca escrito a mano; voz neutra («alguien de la tienda que conoce bien los productos»), lo demás igual. El lector de fotos y «Busca con una foto» reconocen pañales, toallitas y fulares con su talla. **Ajustes de Juan todavía dice «el equipo de D'CASA» y «Hola, soy Juan de D'CASA.»** (la decisión del 2026-11-18): se cambia ahí cuando el dueño diga. `docs/JUAN.md` describe la voz y la presentación de D'CASA: manda esto |
| 2026-11-24 | «Comprobante de pago» | El papel de Odoo no es la factura fiscal de la DGI, así que **no dice «Factura»**: pagado, «Comprobante de pago»; sin ningún pago, «Comprobante de compra»; con saldo, «Abono». También el nombre del PDF, el asunto y el cuerpo del correo, Mi cuenta, la nota de entrega y el aviso del correo en el pago (`_dcasa_titulo_documento`). Issue para D'CASA: dcasapty/D_Casa_new_word#137 |
| 2026-11-24 | Razón social | **Baby Caleb Panamá** (`res_company_data.xml`; las bases ya instaladas, por `dcasa_base` 19.0.1.12.0 si nadie lo cambió a mano). El RUC lo escribe el dueño en *Ajustes › Empresas*: el repositorio es público |
| 2026-11-24 | Sin tienda física | Venta 100 % en línea: el pago no ofrece «Pago en la tienda» y la entrega «Retiro en tienda» queda archivada (apagados, no borrados). Interruptor `DCASA_TIENDA_FISICA=0` en staging y producción (`docker/negocio.env`, dentro de la imagen → arranque → `website._dcasa_aplicar_sin_tienda_fisica`) |
| 2026-11-24 | Textos del comprobante | Garantía, cambios y términos armados **solo con lo que respondió el dueño** (cambios, defectos, pagos, delivery, factura fiscal), sin cifras nuevas; reemplazan los de D'CASA (muebles, colchones, flete). **Aprobados por el dueño el mismo día** («esto me gusta, digo que sí»); se cambian en *Ajustes › Empresas › Documentos* |
| 2026-11-24 | Pagos en línea | Tilopay, Yappy directo y la comisión del sitio, traídos de D'CASA (#130 y #131). **Nacen apagados y sin credenciales**; staging fijado en modo de prueba. Cómo se encienden: `docs/TILOPAY.md` y `docs/YAPPY.md` |
| 2026-11-24 | Promoción de Dany Baby | **2 cajas por $35.00 (4 por $70.00), sin fecha de fin; una caja suelta va a precio completo** («la promoción solamente son 2 cajas… si no, la tercera caja se cobra completa»): 3 = $55.00, 5 = $90.00. Programada como **Precio por par** del producto (solo Gerencia; DANY-AW600 a $35.00 por `catalogo.json` y, en staging, por la migración de `dcasa_catalogo` 19.0.2.4.0). Igual en la web y su pago, el chat de la tienda, la cotización y el PDF de Juan y las ventas del panel. No se suma a la campaña del sitio (gana la más barata) y el tope de la vendedora se mide sobre el precio de la promoción. Detalle: `docs/CATALOGO.md` › «La promoción por pares» |
| 2026-11-24 | Caja de producción | **Personalizada: 1 vCPU, 3 GiB y 8 GB de disco** (≈ $21 al mes, 24/7), en `edge/wrangler.jsonc`. `basic` (la de staging) le pareció demasiado lenta al dueño; D'CASA usa `standard-1` (½ vCPU, 4 GiB, ≈ $28-31). Si su jefe la ve lenta, se vuelve a `standard-1` con una línea y un despliegue. Recomendado además: la tienda rápida (`TIENDA_FEED_TOKEN` en los secretos de producción) |
| 2026-12-02 | El asistente se llama **Caleb** | Pedido del dueño: Juan (mensajería) y Andrés (chat de la web) le dicen a la clienta que se llaman **Caleb**, de Baby Caleb Panamá; antes hablaban sin nombre propio (2026-11-24). El nombre vive en *Ajustes de Juan › Nombre del asistente* (vacío = sin nombre propio) y llega al Worker por `nombre_asistente`; «Juan» y «Andrés» siguen siendo los nombres internos. Saludo de WhatsApp y de la web: «Buenas, un gusto atenderle. Soy Caleb, de Baby Caleb Panamá 👼🏻» (la web antes decía «Hola, soy Andrés. ¿Qué buscas hoy?», tuteando). **Brian** ya no dice «el asistente de D'CASA» ni habla con la voz de D'CASA: usa el nombre de la empresa y trata de usted (prompt, Telegram y MCP). **Camila** ya no dice «D'CASA Panamá» ni «el pana que sabe de casas» (sigue de tú: lo vigilan sus reglas) |
| 2026-12-02 | Espera antes de contestar (la ráfaga) | **7 s** (antes 15 s): lo que la clienta mande seguido en ese rato va en una sola respuesta, y a lo más se espera 3 veces eso (21 s) desde su primer mensaje. `BUFFER_SEGUNDOS` en `juan/wrangler.jsonc` (producción y staging) |
| 2026-12-02 | «Escribiendo…» del WhatsApp por QR | «Acortar un poco»: lo que tarda cada burbuja en «escribirse» pasa de **máximo 5 s a máximo 3 s** (30 ms por letra en vez de 35, así una burbuja corta tarda casi lo mismo). La pausa de «leer» antes de contestar y la de entre burbujas **no cambian** (`puente-wa/contenedor/lib/ritmo.mjs`) |
| 2026-12-02 | **Volver a pedir** | Datos del dueño: el 31 % de quienes compran vuelve a comprar, a los 24 días (mediana). Decisión: a los **20 días del pago**, el asistente le escribe al cliente que compró (venta confirmada y cobrada), **un mensaje por compra**, de usted, corto, con el nombre de lo que se llevó (sin precios) y la oferta de prepararle lo mismo. Solo en horario laboral y por WhatsApp (QR); nunca a quien pidió que no lo contacten, a quien ya volvió a comprar, a quien atiende una persona ni a quien escribió en las últimas 48 horas. Se enciende y cambia en *Ajustes de Juan › Volver a pedir* (encendido, 20 días) o con Brian/MCP (`ver_recompra`, `cambiar_recompra`). Empieza con las compras pagadas desde esta versión |
| 2026-12-02 | Cerrar la venta por el chat con Yappy | El 95 % de las clientas paga con Yappy y casi todas las ventas se cierran por WhatsApp, así que Caleb **cierra la venta**: confirma productos, talla, cantidad y a dónde se entrega → arma la cotización y suma el envío → dice el total tal cual lo da Odoo → manda el **enlace de pago de Yappy** (*Ajustes de Juan › Enlace de pago (Yappy comercial)*, solo `link.yappy.com.pa`; lo cambia solo Gerencia y queda en el historial) → pide la captura del comprobante. No ofrece todas las formas de pago: solo Yappy; con tarjeta u otra forma, la tienda en línea (el enlace del producto) o una vendedora. Sin enlace configurado, cobra una vendedora como antes |
| 2026-12-02 | Comprobante → correo → vendedora | Con la captura del pago, Caleb da las gracias, dice que el equipo valida el pago y coordina el despacho (**nunca lo confirma**, ni promete puntos de Socios), pide el correo solo si la ficha no tiene (para el comprobante de compra) y pasa la conversación a una vendedora con «Comprobante recibido: validar pago y despachar» |
| 2026-12-02 | El mismo día, con su condición | Caleb puede decir que **sale hoy** solo con la condición y la hora de la base de conocimiento (`horario-de-envios`: lo pagado antes de la 1:00 p. m. de lunes a viernes, 12:00 m. el sábado, sale ese día): «si el pago entra antes de …, sale hoy». Nunca que le llega hoy ni a qué hora llega; las horas no se escriben en el código |
| 2026-12-02 | Un recordatorio de pago | Si la clienta recibió el enlace de pago y no mandó el comprobante, Caleb le escribe **UNA vez** a los **75 minutos** (*Ajustes de Juan › Recordarle el pago una vez*: se apaga o se cambian los minutos, de 15 a 240; también por Brian/MCP, solo Gerencia) con el **mismo total y el mismo enlace**, de usted y sin presión. Una vez por cotización y solo en horario laboral: si toca fuera, no se manda ni se pasa para después. Nunca si la atiende una persona, si ya mandó el comprobante o un archivo, si se la pasó a una vendedora, con «No contactar», si cambió la cotización o fuera de la ventana de 24 h del canal. El seguimiento de las 5 h y el de los 5 días siguen sus reglas y no repiten el total ni el enlace |
| 2026-12-02 | «Se cotiza aparte» sigue con una vendedora | Los lugares cuyo envío «se cotiza aparte» siguen pasando a una vendedora, como hasta ahora |
| 2026-12-02 | Los mensajes del teléfono | El dueño apaga las respuestas automáticas de WhatsApp Business; igual, un mensaje del teléfono solo calla a Caleb si contesta al cliente entre 10 s y 30 min después de su último mensaje (ver la bitácora) |
| 2026-12-04 | Lo que Caleb sabe (respuestas del dueño a las 13 preguntas del CRM viejo) | **Tallas solo por peso** (si dan la edad, Caleb pregunta el peso) y las tallas **no son iguales entre marcas**. **Sí se entrega en puntos públicos** (estación del metro, trabajo), con el envío calculado igual, por lugar. **Transferencia: Caleb sí puede dar los datos** (tal cual estén en *Ajustes de Juan*; el campo está en camino). **Tarjeta en la tienda en línea: sí, encendida.** **Dónde se consiguen:** solo con Baby Caleb (único proveedor). Lo responde la dueña (Caleb lo pasa): cuándo llega un agotado, detalles del interior, detalles de las toallitas, video del fular, donaciones, proveedores y ferias, promociones que no estén en el conocimiento |
| 2026-12-04 | Orden de trabajo | **Primero el conocimiento** (herramientas por MCP y cargar lo aprobado); **después, el pedido del jefe completo en un solo despliegue**, probado de punta a punta antes (cada despliegue toma unas 3 h). Todo debe quedar simple para la esposa del dueño, que lleva el día a día |
| 2026-12-04 | Conocimiento por MCP | Por la regla del dueño de que **todo lo que se hace en el panel se pueda hacer también por MCP**, el Conocimiento del bot se lee y se mantiene con Brian/MCP, solo Gerencia (especificación del dueño del mismo día): `ver_conocimiento`; `ensenar_a_caleb` (tema, cómo lo preguntan y la respuesta: si el tema ya existe, activo o apagado, lo **actualiza** y lo enciende en vez de duplicarlo); `cambiar_conocimiento` (corregir título, contenido, etiquetas o apagar/encender) y `borrar_conocimiento`, que **solo apaga** la entrada (reversible; nunca se borra un registro). Las automáticas (Socios, tienda) no se escriben, solo se apagan o encienden; cada cambio deja una nota «por Brian» en el historial de la entrada y Caleb lo usa al instante, sin despliegue (`docs/BRIAN.md`) |
| 2026-12-04 | Transferencia: Caleb da los datos de la cuenta | «Transferencia: ¿Caleb puede dar los datos de la cuenta? → **Sí puede**». **Primero el enlace de Yappy**, como siempre (sin ofrecer todas las formas de pago). **Solo si la clienta no puede o no quiere pagar con Yappy, o pide transferencia**: los datos de *Ajustes de Juan › Datos para transferencia* (banco, tipo de cuenta, número y titular; vacíos de fábrica, los pone Gerencia; solo Gerencia los cambia y queda en el historial), tal cual y con el total de su cotización; o la tarjeta en la tienda en línea. Ningún otro número de cuenta sale (lo vigila la guardia del Worker). El pago lo valida siempre una persona; con la captura del comprobante, lo de siempre. Sin datos configurados, la transferencia la coordina una vendedora. La tarjeta en la web ya estaba encendida |
| 2026-12-07 | Agentes autónomos (Grok Bot, Muse, Claude) | Se copia de D'CASA **solo la capa de agentes de IA**, tal cual la tienen (no un sistema nuevo): pantalla *Agentes de IA* con sus claves, botón rojo para pausarlos a todos, lo que un agente nunca hace (confirmar un pago, dar un descuento sobre el tope, escribirle a quien no se debe, borrar o editar el historial), las herramientas de conversaciones por MCP y el control del gasto de IA. **Sin la Zona de Ataque** |
| 2026-12-07 | Del sistema viejo, solo el historial en la ficha | De la exportación del CRM viejo (2-dic) se trae a la ficha de cada clienta un resumen de lo que habló, preguntó y compró, para que Caleb y los agentes tengan contexto. Los datos de clientas no pasan por GitHub: se cargan por MCP desde fuera del repositorio. Precios, pagos y existencias de entonces no valen: el resumen va sin montos y lo dice |
| 2026-12-07 | Orden y ritmo | Agentes primero; después el historial y el pedido del jefe. **Pocos ayudantes a la vez**: con cuatro en paralelo se agotó el límite de uso de la semana y el trabajo quedó parado |
| 2026-12-07 | El dueño corrigió el conocimiento | «Formas de pago» (13): Yappy Comercial primero; se acepta transferencia con comprobante, pero **el número de cuenta no lo da el chat** (si lo piden, a una persona); el pago en la web se anuncia cuando esté encendido; **la cotización lleva solo los productos**: el delivery se da aparte con la calculadora y se paga junto con los productos al Yappy; confirmado el pago, se factura la misma cotización. «Delivery nunca se suma a la cotización» (24): si el lugar no está en la calculadora, se pasa a una persona **una sola vez** para saber el costo y se sigue cerrando. También corrigió «Envíos y delivery» (16) y «Tallas Nateen cierre» (4). **Choca con el código en producción** (Caleb ofrece sumar el envío a la cotización y la tarjeta en la web) y con la transferencia del 2026-12-04 (con el campo vacío, Caleb pasa a una persona, como pide la 13): se resuelve en el lote del jefe |
| 2026-12-08 | El envío va en la cotización y en la factura, pero no es venta | Respuesta a «¿cómo va el envío?»: **cotización y factura con productos + envío**; por dentro el envío no cuenta como venta: va a una cuenta de pasivo (envíos por pagar al motorizado) y el pago al motorizado se registra como pago a proveedor contra ella. **Anula** lo del 2026-12-07 «la cotización lleva solo productos» (entradas 13 y 24 del conocimiento, a reescribir). Lo contable: primero el plan y el visto bueno de la contadora |
| 2026-12-08 | Solo «Pago correcto» confirma la venta | Caleb deja cotizaciones; la venta se confirma cuando una persona valida el pago. **La salida de bodega siempre la valida una persona** (nunca sola). S00046 y S00050 (confirmadas sin pago): plan antes de tocarlas |
| 2026-12-08 | Tarjeta en la tienda en línea | «¿Caleb ya puede ofrecer pagar con tarjeta en la tienda en línea? → **Sí, ya**». Yappy Comercial sigue siendo la vía principal (entrada 13, a reescribir) |
| 2026-12-08 | Las reglas del negocio, al conocimiento | Lo del negocio que hoy está fijo en las instrucciones de Caleb (tienda, horario, financiamiento, flete, apartados, «se lo confirma una vendedora», sumar el envío) pasa al conocimiento o se quita si es de D'CASA; en el código queda solo lo de seguridad (usted, no inventar, no confirmar pagos, pasar a persona si la piden, lo de la clienta es dato) |
| 2026-12-08 | El envío y el motorizado | Al motorizado se le paga **lo mismo** que la clienta paga de envío (no queda ganancia ni gasto) y **por entrega**. Falta de la contadora: si el envío lleva ITBMS, si está bien como dinero cobrado para otro (pasivo) y el número de cuenta; mientras no lo diga, la cuenta queda configurable y vacía (sin ella, el envío sigue como hoy) |
| 2026-12-08 | S00050 y S00046 | S00050 (Juancito Ads) **fue una prueba**: se cancela (la cancela una persona en el panel; libera lo apartado). S00046 **sí pagó**: se factura desde la venta y se registra el pago (hoy, en el panel: *Crear factura › Confirmar › Registrar pago*; o con «Pago correcto» cuando esté) |
| 2026-12-08 | Conocimiento corregido tras la auditoría | El envío va **siempre** en la cotización (sin preguntar «¿desea que se lo sume?»; el código se cambia en el lote). Tabla de pesos de Nateen de cierre confirmada (RN 4–11 lb, S 6–13, M 8–19, XL 26–55, XXL +55; la L descontinuada). Apagadas la 22 (precio en el catálogo) y la 23 (apartado con abono: sigue apagado). Aprobado y aplicado en producción: Formas de pago con tarjeta en la web y sin efectivo; Factura con envío; «Delivery fuera de la calculadora» (la persona que responde agrega el envío; sin la cifra de 28 km); Ferguson (también Darién y Chepo) con los $2.50 del motorizado en la cotización; nueva «Cuándo se pasa a una persona» (comprobante, la piden, queja o problema, envío fuera de la calculadora una vez, transferencia sin datos cargados); en lo demás «el equipo lo confirma», se anota como pregunta sin respuesta y se sigue vendiendo; catálogo = la web |
| 2026-12-08 | Subir el lote sin esperar otro «sí» | «Tan pronto tengas todo esto listo, súbelo a staging. Si algo falla, corrígelo y vuelve y súbelo. La meta es llevar esto a producción. Tienes mi sí absoluto y rotundo para que, si todo está sano, lo subas a producción lo antes posible.» Vale para el lote del jefe con lo del 2026-12-08 (código). Los cambios de datos en producción que piden mostrar antes (Ajustes de Juan antes/después, borrar restos de D'CASA con ventas, lo contable) se siguen mostrando |
| 2026-12-08 | Los tres cuidados del conocimiento, también aquí | «Sí, pásalo también a Baby Caleb y súbelo», tras subirlos en D'CASA (`31f767f7`). Vale solo para ese cambio (código): no toca datos de producción |
| 2026-12-09 | Meta (píxel y ventas) como en D'CASA | «Empieza a trabajar para que Baby Caleb lo tenga y esté al día y que solo tenga que hacer lo mismo que en D'CASA… Llévalo a producción lo antes posible.» y «yo después en babycaleb le generaré el token, pero tiene que ya estar en producción todo listo». Vale para publicar la parte de Meta de la política de privacidad y subirla. Los interruptores los enciende el dueño; «Ventas de la tienda» se queda apagado (no hay tienda física) |
| 2026-12-14 | Casillas de los mensajes que Caleb manda solo | El 2026-12-11, tras el enlace del mapa que le llegó a una clienta al darle «Pago correcto»: «No queremos que se mande solo». El 2026-12-14: las casillas «por defecto deben estar activadas». En *Ajustes de Juan*, junto a «Recordarle el pago una vez»: **«Pedir la ubicación sola al confirmar»** (encendida; apagada, Caleb no le escribe y a la vendedora le queda el pendiente «📍 Pedirle la ubicación de entrega») y **«Mandar solo el comprobante de pago por WhatsApp»** (encendida; apagada, el mantenimiento no lo manda y «Pago correcto» sí; al volver a encenderla solo sale el de las facturas nuevas). Solo Gerencia; quedan en el historial. Por Brian/MCP: `ver_mensajes_automaticos` y `cambiar_mensajes_automaticos`. Plan: `docs/PLAN_INTERRUPTORES.md` |
| 2026-12-14 | La IA de Caleb: Muse Ember | «Muse Spark Contributor dejará de existir; en vez de Muse Spark usaremos Ember. Que se pueda seleccionar y setear. Habilita Ember como respaldo.» Meta retira los «contributor» el 16 de diciembre de 2026 (8 a. m. hora del Pacífico; [precios y límites](https://dev.meta.ai/docs/pricing-rate-limits)). Hecho: el de Meta pasa a ser **`muse-ember-1.1`** en los dos niveles (Worker y Odoo); en Odoo «Meta (Muse)», elegir de una lista la IA principal y el respaldo, y **el respaldo con sus propios modelos y precios** (antes Odoo no los mandaba). Un modelo ya guardado nunca se cambia solo; uno «contributor» ya no se puede elegir. Por Brian/MCP (solo Gerencia): `ver_ia_de_caleb` y `cambiar_ia_de_caleb` (sensible). Brian sigue aparte (`BRIAN_MODELO`): pasar a `muse-spark-1.3` antes del 16 de diciembre. Ver `docs/JUAN.md` §8 |
| 2026-12-17 | Plan de Caleb aprobado (todo automático hasta producción) | «Me gusta todo !!», «Que lo de los reels sea activable y desactivable. Empieza con todo!! si pasa todas las pruebas subes a producción», «Para Panamá Oeste se usan los dos (lo que decida el cliente)». Hecho: reglas de venta «Siempre a la vista» en el prompt (`/config.conocimiento_fijo`), guardia con memoria del catálogo (72 h) y peso (libras/kilos, 30 días), respuesta desde Odoo si el turno rehecho falla, seguimientos con catálogo, «[Vendedora]» que no se filtra; envíos por región (ciudad motorizado, interior Ferguson sin pasar a persona, Panamá Oeste las dos, Darién no; nunca «agencia» con la clienta); lector de imágenes amplio (opción A, `LECTURA_AMPLIA`); video del producto por WhatsApp (`dcasa_video`); fotos, tallas y video por MCP; reels «Míralo en video» en la portada, apagados de fábrica (Sitio web › Configuración › Reels de la portada; MCP `ver_reels`, `cambiar_reels`, `poner_reel`, `quitar_reel`). Kits de temporada: Combo nativo de Odoo, sin código. Sin Sonnet: el rápido sigue Haiku 4.5. Ver `docs/JUAN.md` |
| 2026-12-17 | Seguimientos: conversación entera, hora e inventario de hoy | Tras la ronda n.º 2 de esa mañana (conversaciones 158, 161, 179 y 180: «Buenas noches» a las 9:30 a. m., respuestas a preguntas de hacía días, la Pants L agotada, mensajes a medias), Juan: «sí, hágalos, arréglelos. Me parece bien lo que propones». Solo Caleb, más dos herramientas de MCP en Odoo: (a) el seguimiento ve la conversación entera con fechas; (b) el saludo lo pone el código según la hora; (c) si la revisión encuentra algo, no sale nada (descartado: esa persona ya no recibe más seguimientos de ese ciclo); (d) antes de escribir se le pregunta a Odoo lo que hay hoy de lo que se habló; (e) `ver_seguimientos` y `cambiar_seguimientos` (máximo 0 los apaga). Staging primero; a producción solo con su sí. Los seguimientos siguieron encendidos mientras tanto. |
| 2026-12-17 | Conversación 429: una sola talla, la de su peso | «Dale con las dos» (tras la revisión de la 429: 76.6 lb y Caleb ofreció XL o XXL). (1) Por Conocimiento, ya activo: con más de 55 lb se le pide confirmar el peso antes de cotizar (va en la regla 50 porque la 54 está llena: 1988 de 2000 letras). (2) En código, solo Caleb: cada talla nombrada se mira sola; «está en el rango», «¿cuál le interesa?» y «opciones» cuentan como oferta; si la clienta pidió otra talla, se le dice una vez y después se respeta. Staging verde; «Sí, súbelo» → **EN PRODUCCIÓN: Caleb `7f168470` (Desplegar Juan #14)**, sano (solo el aviso viejo del precio de Ember). Volver atrás: Desplegar Juan desde `e4c8a05d`. |
| 2026-12-17 | Combos de temporada (14 puntos) y despliegue junto con los seguimientos | «todavía no crees nada porque el inventario viene en camino»; «Me gusta el plan…»; «Sí, mándalo» (a los 14 puntos); «Sí, juntos» (combos y seguimientos van a producción en un mismo despliegue, con un solo sí). Combos = producto tipo combo de Odoo con grupos de opciones (una talla por grupo). Hecho: Caleb los ve con sus partes y tallas, los cotiza con la talla y manda el enlace/Yappy sin pasar a persona, dice «agotado» de verdad; web con etiqueta real, «Incluye», «Llévalo en combo» en la pieza, carrito que lo arma solo si sale más barato y avisa la pieza que falta, página `/combos` (y menú y franja en la portada solo si hay combos), combos dentro de `/promociones`; Brian `ver_combos`, `crear_combo`, `editar_combo`, `ver_campana`, `cambiar_campana`, `poner_en_campana`; `archivar_producto` no archiva la parte de un combo a la venta; Guía «Crear un combo de temporada». El interruptor «Publicado» vale igual para combos. Fuera: el producto de 1,040 toallitas hasta que diga si el paquete se vende suelto. No se crean combos reales en producción: los arma él cuando llegue el inventario. |
| 2026-12-17 | Crear o editar un combo desde Brian pide confirmación | «crear o editar un combo desde Brian debe pedir confirmación en Telegram, igual que los cambios de precio (no aplicarse directo)». Hecho: `crear_combo` y `editar_combo` pasan a sensibles; la tarjeta dice el nombre, el precio, si sale en la web y cada parte con sus opciones (al editar, «Precio: $a → $b», «Quitarlo de la web», «Partes nuevas…»); por MCP llega el aviso de Telegram con sus botones. Lo que está mal sale como error en el acto, sin tarjeta, y se revisa otra vez al confirmar. Va en el mismo despliegue de combos y seguimientos. |
| 2026-12-17 | Caleb no ofrece una talla agotada (web, Caleb y vendedoras) | «Haz las dos». Casos: la RN de cierre y la Pants L, en 0, ofrecidas en las conversaciones 428, 439, 442, 443, 444 y 448 (Caleb contestaba con la tabla de pesos del conocimiento sin consultar el inventario en ese turno). Hecho: herramienta `tallas_de_hoy` (todas las tallas con su etiqueta, también por MCP de Caleb); Caleb la pide antes de cada respuesta (60 s de caché), con una nota de las agotadas y la nota del peso que dice cuál le serviría pero se agotó; la guardia frena una talla agotada nombrada como opción aunque no diga «tenemos» («recién nacido» no cuenta: es la edad); `cotizar` no arma una talla agotada de un producto con tallas y dice cuáles sí hay. Las respuestas sugeridas a las vendedoras y el chat de la tienda en línea también la tienen. La web ya no deja pedir lo agotado (`allow_out_of_stock_order` apagado desde el 2026-11-24). La cotización que arma una vendedora a mano no se bloquea (decide ella). Mismo despliegue. |
| 2026-12-23 | Traer lo nuevo de D'CASA | «Todas las herramientas que se han estado trabajando desde D'CASA», en producción lo antes posible; lo que sea herramientas, infraestructura, arquitectura, diseño y programación no espera su visto bueno. Incluye la **Zona de Ataque** (cambia el «sin la Zona de Ataque» del 2026-12-07). Las cifras, los datos y lo que se le escribe a las clientas los sigue decidiendo el dueño. Va por entregas: ver la bitácora del 2026-12-24 en `LEEME_PRIMERO.md` |
| 2026-12-24 | Enlace de pago | El botón de Conversaciones saca el enlace de la página del pedido (con Yappy directo o Tilopay encendidos) o, mientras no haya pasarela, el enlace fijo de Yappy con el total exacto. Vence a las 8 horas y no cobra lo que ya no alcanza: de fábrica como en D'CASA; se cambia en *Ajustes de Juan* |
| 2026-12-24 | Una cotización por pedido y cobro con su enlace propio | «Sí, pídelo así» al plan y «Una vez haga todas las pruebas que lo suba inmediatamente a producción». Casos: S00065 (S) y S00066 (RN), y S00170 y S00171, dos cotizaciones de una misma compra; comprobantes por un monto distinto porque el enlace fijo de Yappy no lleva el monto. Queda: (1) Caleb corrige **la misma** cotización (mismo número y mismo enlace) si cambia talla, producto o envío; una foto sola ya no cuenta como pago. (2) Repite producto, talla, envío y total y **espera el sí** antes de dar con qué pagar; lo exige Odoo. (3) Da el **enlace propio** de la cotización (Yappy o tarjeta) con el total exacto; sin envío no hay enlace; vale 8 horas y se renueva el mismo. (4) Pagada no se cambia ni se vuelve a cobrar: el cambio lo hace una persona; otra compra es otra cotización. (5) Al equipo se le avisa si la clienta ya tiene una abierta (Ventas, Conversaciones y Brian). (6) «Quitar de la lista» en «Pagos por validar», y lo resuelto sale solo. (7) Aviso «pagado, por despachar» a quien atiende. Se apaga con *Ajustes de Juan › El asistente da el enlace propio* (vuelve el enlace fijo y la captura). La tarjeta pide un correo en la ficha: sin él, Caleb solo menciona Yappy |
| 2026-12-24 | Choferes | La pantalla de los choferes y el tablero de entregas, sin la Zona. Hasta registrar el primer chofer nada cambia; desde ese día la nota de entrega impresa lleva también el cuadro «Dónde entregar» con la dirección completa. El correo «su pedido va en camino» viene **apagado** (mensaje a clientas: lo enciende el dueño) y el pago sigue siendo el automático al motorizado; la cuenta por chofer de D'CASA no se trajo |
| 2026-12-24 | Zona de Ataque | Versión propia, no la de D'CASA: la lista de ventas a medias en CRM. Nada se le manda solo a la clienta y, mientras a Caleb le toca escribirle, ella no entra. Sin envío masivo, sin segundo número y sin comisiones |
| 2026-12-24 | Comprar en la web sin cuenta | Quien ya escribió por WhatsApp y compra sin cuenta ya no se topa con «Ese celular ya está registrado»: sigue comprando. No ve nada de la ficha; el equipo confirma con «Es la misma persona». Encendido de fábrica, se apaga en Ajustes › Sitio web |
| 2027-01-02 | El correo para la factura es solo para la factura | «Usarlo solo para la factura. No suscribirla ni decirle que le llegarán novedades, salvo que ella lo pida.» **Cambia la regla de D'CASA del 2026-11-06** (allá guardar el correo activa las novedades): aquí `guardar_correo` guarda el correo y no la suscribe; las novedades solo se activan si el asistente lo pide (`quiere_novedades`) **y** ella lo escribió en el chat (`pide_novedades`). Lo que marca una persona del equipo en la ficha sigue igual. Código en la rama de trabajo, sin publicar |
| 2027-01-02 | Caleb trata de usted, siempre | Ajuste `trato_de_usted` (de fábrica encendido): el código pasa a usted lo que el modelo escriba de tú antes de que salga. No toca lo que escribe una persona del equipo |
| 2027-01-02 | Transferencia, urgencias y número del chat | Caleb no ofrece transferencia por su cuenta (solo si la tienda tiene sus datos puestos o ella la pide), no dice «promoción especial hoy» ni «por tiempo limitado» sin una fecha que venga del sistema, y nunca dice que el pago va al número del chat. Son candados del código, no instrucciones |
| 2027-01-02 | La frase de Ferguson | Aprobada por el dueño tal como la da la herramienta del envío |
| 2027-01-02 | «¿Persona o robot?» | Si lo preguntan en serio, Caleb dice la verdad (asistente virtual) y sigue atendiendo; esa pregunta sola no pasa el chat a una vendedora. «Quiero una persona» sí pasa, como siempre |
| 2027-01-02 | Pago por adelantado, también en el código | La regla ya era del dueño (no hay pago contra entrega). Ahora el código frena cualquier frase que diga que se paga al recibir («paga cuando reciba su pedido»); negarlo («sin cobrarle nada en la puerta») pasa |

## Estado

- **Staging instalado el 2026-11-19** (CI/CD #8, commit `9be5e55`): `https://sistemabk-staging.juanarrietabusiness.workers.dev`,
  sano (`/__edge/health`: borde, Odoo y contenedor ok, base al día, humo ok). El chatbot
  `sistemabk-chatbot-staging` también está arriba, todavía sin sus claves (`JUAN_ODOO_TOKEN`, `JUAN_WORKER_TOKEN`, la IA:
  ver `docs/PASO_A_PASO_CLAVES.md`). Entrar: `/web/login`, usuario `admin`, la `ODOO_ADMIN_PASSWORD` de staging; pide
  enrolar el doble factor.
- **Staging al día el 2026-11-24** (CI/CD 45421430520, commit `09aca67`, con el bot Juan): la web igual a
  babycaleb.com, las fotos de su web en el catálogo y los productos con foto publicados. Auditoría en vivo con axe-core a
  390, 768 y 1440 px: 0 problemas. Quedan para la siguiente subida los arreglos de la ficha en el celular (`cc867fe`) y
  la guía sin muebles (`f42bfef`). Staging sigue 24/7: el dueño no quiere que duerma (2026-11-24).
- **Staging al día el 2026-11-25** (CI/CD 45538969686, commit `814ce5e`, con el bot Juan; 7.559 pruebas de Odoo y todas
  las demás en verde). Entró todo lo de la rama: comprobante de pago, razón social, textos del comprobante, pagos en
  línea apagados, la caja de producción, el WhatsApp QR blindado (sin desplegar su puente) y la promoción de Dany Baby.
  **Comprobado comprando en la web de staging desde un navegador de celular:** el pañal de $50 sale a $50.00 sin
  «+ ITBMS» en la ficha, el carrito ni el pago; la entrega es solo «Entrega a domicilio: te cotizamos por WhatsApp»;
  el pago, solo Yappy y transferencia (sin «Pago en la tienda»); Dany Baby: 1 caja $20.00, 2 cajas $35.00 y 3 cajas
  $55.00, con el aviso «Promoción 2 cajas por $35» en la ficha. El 2026-11-24 nada de eso se veía en staging aunque las
  pruebas pasaban: Cloudflare arrancó la imagen nueva con las variables del arranque anterior. Desde `bc086bc` la
  identidad del negocio va dentro de la imagen (`docker/negocio.env`) y el CI la comprueba en la base
  (`docs/CONTEXTO_AGENTICO.md`, «Incidente 2026-11-25»).
- **Staging con la ubicación exacta (2026-11-26)**: CI/CD #31 (`ada3fe9`): todas las pruebas en verde (Odoo, Juan,
  borde, puente, integración, simulacro de restauración e imagen) y staging sano con esa versión. **Comprado desde un
  navegador de teléfono (390 px)**: el bloque «¿Dónde le entregamos?» con «Mi ubicación» (GPS), la casa guardada en la
  dirección («Casa 12, portón verde»), la entrega «por cotizar», el pago por transferencia y «¡Gracias por tu compra!»
  (S00059), sin errores en la consola. La compra encontró dos fallos que las pruebas no veían (con un punto «Fuera de
  nuestra lista» «Confirmar» se quedaba quieto, y tras escribir la calle había que tocarlo dos veces): arreglados en
  `4524798`/`ebfa000` con sus pruebas (ubicación: 135, 0 fallos) y vueltos a subir a staging (CI/CD #32, sano con
  `ebfa000`): dos compras más desde el teléfono con **un solo «Confirmar»**, y sin barriada «Confirmar» lleva a
  «Barriada o calle» con el foco. Detalle menor visto: «Código postal» lleva un «*» aunque Panamá no lo pide (la
  compra pasa sin él). **Staging no tiene la
  tabla de lugares ni las claves de Google**: todo punto sale «Fuera de nuestra lista» y el envío «se lo confirmamos».
- **Producción instalada el 2026-11-26** (Desplegar #1, 04:38 UTC, desde `main`, con la imagen ya probada en staging:
  `ebfa000`, `sha256:f0b57c20…`; sin respaldo previo porque el Worker no existía): **sana a las 04:46 UTC** en
  `https://sistemabk.juanarrietabusiness.workers.dev` (versión `ebfa0005e724`, base al día, humo ok). La portada y la
  tienda responden con la marca Baby Caleb (5 productos, sin errores, vistos desde un teléfono). Base **nueva y
  vacía** (sin nada de staging). `babycaleb.com` sigue en la web actual hasta el día del dominio (`docs/DOMINIO.md`).
  El dueño puso las 10 claves y 4 variables del entorno `production` de GitHub y las dos claves de Google en el
  Worker `sistemabk` (después de que el contenedor arrancara: Odoo las lee con el próximo despliegue de imagen nueva;
  igual en staging). CI/CD #33 desde `main` ya había pasado todas las pruebas con ese código.
- **El mapa de Google, en staging y producción (2026-11-26)**: el dueño creó el proyecto «Baby Caleb» en Google Cloud
  (Maps JavaScript y Geocoding, dos claves con sus límites, presupuesto de $5 al mes con avisos al 50/90/100 %) y pegó
  `GOOGLE_MAPS_CLAVE_NAVEGADOR` y `GOOGLE_MAPS_CLAVE_SERVIDOR` en `sistemabk-staging` y `sistemabk`. Imagen nueva
  `8b80a9a` (CI/CD #35, todas las pruebas en verde) a staging y luego a producción (Desplegar #2 desde `main`, con
  respaldo previo): **el mapa carga en los dos** (comprobado desde un teléfono, sin errores; en producción sin crear
  pedidos: solo un carrito anónimo de prueba). Las cuotas diarias de Google quedaron «ilimitadas»: el freno es nuestro
  tope de 800 consultas de Geocoding por día; el dueño puede ponerles un número en Google Cloud.
- **La tabla de envíos de Baby Caleb (2026-11-26)**: el dueño no quiso precio por zona («No, definitivamente no»):
  quiere **el mismo sistema de D'CASA** (precio por km), medido desde el pin de salida de Baby Caleb, con **mínimo de
  $3** (cifra suya). El pin lo confirmó su agente de Chrome en Google Maps; no está en el repositorio (es público): va
  en el archivo y en *Envíos › Tarifa › Punto de salida*. Medido con el método de `docs/ENVIOS.md` («Medir el archivo
  para otro punto de salida»): 403 corregimientos con Google (clave temporal de Routes API como secreto de red del
  entorno de la sesión), los otros 10 817 lugares con OSRM ajustado. Salen **dos versiones** del archivo
  (`envios-babycaleb.html`, fuera del repositorio, entregado al dueño): **en moto** (ruta sin corredores; es la que se
  parece más a sus precios por zona de hoy) y **en carro** (por los corredores, como D'CASA). **El dueño eligió la de
  moto: sus motorizados van sin corredor** (2026-11-26). La tarifa del archivo es
  una **propuesta en revisión**: el mínimo es del dueño; los dos puntos de la recta, el redondeo y la distancia máxima
  los propuse para parecerse a sus tarifas por zona del sistema (`ver_zonas`), y Gerencia los cambia o aprueba en
  Odoo. **Se cotiza hasta 300 km, como D'CASA** (lo pidió el dueño el 2026-11-26: los mismos 11 299 lugares y el mismo
  límite; 11 161 quedan con precio). Panamá Oeste y el interior (por Ferguson) hoy se cotizan a mano: con la recta de
  la ciudad, lejos sale caro (Penonomé ≈ $29, Chitré ≈ $45); se ajusta en Odoo antes de aprobar.
  **En producción desde el 2026-11-26** (Desplegar con la imagen `ca3c8a8` probada en staging): el dueño cargó
  `envios-babycaleb.html` y aprobó la tarifa (su agente de Chrome, con el pin comprobado). Comprobado desde un teléfono,
  sin crear pedidos: el buscador del checkout encuentra Bella Vista, Tocumen, Arraiján y Penonomé, y el GPS en Albrook
  Mall (4,8 km) da «Envío $4». El código para el punto de salida: `4f8a3e3`, `65db073`, `ca3c8a8`.

- **babycaleb.com en el sistema nuevo (2026-11-27, 04:20 UTC; con el «sí» del dueño: «es la exigencia de mi jefe»;
  el equipo atiende los pedidos de la web en Odoo desde esa noche).** Desplegar #4 a producción con la imagen `3440faa`
  (CI/CD #37: todas las pruebas en verde; el simulacro de restauración se repitió una vez por un 403 de
  `packages.microsoft.com` en el runner). Comprobado: `babycaleb.com` responde el sistema nuevo, `/shop` abre, `www` →
  301 a la raíz, `panel.` y `ruta.` siguen en `babycaleb-sistema`. La web vieja soltó el dominio (Baby-caleb `56ded25`
  en su `main`, despliegue en verde) y sigue en `babycaleb-web.juanarrietabusiness.workers.dev`. Detalle y cómo volver
  atrás: `docs/DOMINIO.md`. **Falta:** encender Tilopay y Yappy (el dueño pega sus claves en `sistemabk` y hace falta
  un despliegue con imagen nueva para que Odoo las lea), el correo (Resend con `babycaleb.com`), `URL_SITIO` de Juan y
  Search Console.

- **Pagos encendidos y Tilopay a prueba de prefijo (2026-11-30 / 12-01).** El dueño pegó las claves de Tilopay y Yappy
  en `sistemabk` y encendió los proveedores; Desplegar #5 (imagen nueva) para que Odoo las leyera (`YAPPY_DOMINIO` =
  `https://babycaleb.com/`, igual que en Yappy Comercial). Tilopay probado de verdad: S00015 confirmada y pagada.
  En D'CASA un pago igual se quedó en «Estamos confirmando tu pago»: su cuenta de Tilopay le pone un prefijo a la orden
  («PFC…-»). Arreglo para las dos copias (pedido del dueño): la orden se reconoce con ese prefijo y, si `consult` no la
  encuentra, se busca en los movimientos de la cuenta (guardados un minuto, una sola descarga a la vez). Revisión
  adversarial independiente: nada grave; lo que encontró se corrigió. **En producción el 2026-12-01** (Desplegar #6,
  imagen `40c89af` de CI/CD #49, con la claridad del formulario de dirección y «Ruta sin corredores» traídas de D'CASA).
  Salud `40c89af4b01a`, base al día, humo ok. **Falta:** en Odoo › Yappy directo, «Probar conexión» → «Activado» y una
  compra pequeña; el correo del comprobante (Resend con `babycaleb.com`, `docs/CORREO.md`); que el dueño borre la clave
  temporal de Google «Baby Caleb - medir rutas (temporal)» y el secreto de red de `routes.googleapis.com`.

- **El «¡Vaya!» después de cobrar y un solo correo (2026-12-01, tarde).** En D'CASA, dos pruebas cobradas mostraron
  «¡Vaya! RPC_ERROR»: la tarea que cierra el pago (se despierta al confirmarlo) y la página «Estado del pago» lo cerraban
  a la vez. Ahora lo cierra uno solo (`FOR UPDATE NOWAIT` en `_post_process`) y el otro espera su turno (incidente 8 de
  `CONTEXTO_AGENTICO.md`). Con «Factura automática» encendida, Odoo ya no manda el comprobante por su cuenta cuando hay
  clave de Resend: sale solo el de «al pagar» (antes llegarían dos). Juan de producción apunta a `https://babycaleb.com`.
  **Conectar correo, Telegram, la IA de Meta y WhatsApp QR, en orden:** [CONECTAR_CANALES.md](CONECTAR_CANALES.md).

- **Conexiones del 2026-12-01 (tarde).** En producción (Desplegar #8, `a4918d6`): el arreglo del pago y un solo
  correo con el comprobante; «Factura automática» encendida por el dueño (`sale.automatic_invoice` = `True`, no
  existía). **Correo encendido:** Resend en una cuenta propia de Baby Caleb (no en la de la agencia), `babycaleb.com`
  verificado, remitente `ventas@babycaleb.com`, respuestas a `clientes@babycaleb.com` (Email Routing al Gmail de Baby
  Caleb, que también responde «como» `clientes@` por `smtp.resend.com`). Juan (`sistemabk-chatbot`, `URL_SITIO` =
  `https://babycaleb.com`) y el puente de WhatsApp (`sistemabk-puente-wa`) creados en producción, todavía sin sus
  claves. Brian por Telegram: bot en la cuenta de la jefa, con su chat en `BRIAN_TELEGRAM_CHATS` y
  `DCASA_ALERTA_TELEGRAM_CHAT`; este despliegue es solo para que Odoo lea esas claves (una imagen nueva: con la misma,
  Cloudflare puede no reiniciar el contenedor). Guía en orden: [CONECTAR_CANALES.md](CONECTAR_CANALES.md).
- **Juan sin sus ajustes de Odoo (2026-12-01, noche).** Brian ya contesta por Telegram (el chat de la jefa, vinculado) y
  el correo del comprobante salió bien en D'CASA (el que «no llegaba» era de un usuario administrador: a los del equipo
  Odoo les avisa dentro de Odoo, no al correo). Juan seguía con los ajustes **de fábrica** (Claude, Telegram encendido)
  aunque en Odoo ya estaban Meta `muse-spark-1.3-contributor`, sin respaldo y Telegram apagado: su `/config` a Odoo era
  rechazado porque `JUAN_ODOO_TOKEN` no era igual en `sistemabk` y en `sistemabk-chatbot` (Odoo la mostraba «cargada»).
  Pegar en el Worker el valor «de siempre» no bastó (Odoo tiene el que leyó en su último arranque y en Cloudflare no se
  puede leer): el dueño puso una llave nueva en los dos y este despliegue es solo para que Odoo la lea. Señal rápida:
  `GET https://sistemabk-chatbot.juanarrietabusiness.workers.dev/salud` → `ia.proveedor` = `meta` cuando ya la leyó.
- **Costos de Cloudflare (2026-12-02).** El dueño vio un pico de $12,50 en «Durable Objects Compute Duration»: no es un
  gasto diario. El plan trae 400.000 GB-s al mes y lo que pasa de ahí se cobra **redondeado al millón** ($12,50 por bloque),
  así que el día que la cuenta cruzó el umbral apareció el bloque entero. Cada contenedor encendido 24/7 mantiene
  despierto su Durable Object (~11.000 GB-s al día): con Odoo de producción y el puente de WhatsApp (los dos necesarios)
  se cruza cada mes, así que **$12,50 al mes es fijo** (cubre hasta 1,4 millones). Medido en el panel (7 días): el puente
  de la agencia (`juancitoads-bot-wa`) y staging ~75.000 GB-s cada uno, producción ~65.000. Decisiones del dueño:
  **staging se duerme tras 1 h sin visitas** (`ODOO_DORMIR_TRAS` = `1h`; ahorra ≈ 1 GiB 24/7); el puente de la agencia
  se apaga **cuando el WhatsApp de Baby Caleb esté andando**; `dcasa-staging` (sobrante del 2026-11-24, contenedor
  apagado) se deja. La caja de producción **no puede bajar** de 3 GiB sin perder la vCPU entera: con la política
  `default` la caja personalizada exige ≥ 1 vCPU y ≥ 3 GiB por vCPU; lo único más barato es `basic` (¼ vCPU, 1 GiB),
  que al dueño le pareció lenta.
- **A producción juntos (2026-12-02).** (1) **Productos «Por variante»**: interruptor en la lista de Productos que
  despliega cada talla o color con su código, precio y existencias (cero en naranja, negativo en rojo), guardado por
  persona, bien en el celular; Brian/MCP `ver_existencias_por_variante` (solo lectura). El dueño dio su visto bueno a
  las capturas. (2) Arreglos de la pasarela de envíos (sumar el envío con la casa marcada, la promoción prometida se
  respeta) y la línea «La entrega la hace un proveedor externo.» solo en el pago. (3) Menús de Odoo que la tienda no
  usa (Conversaciones de Discuss, Calendario, Rastreador de enlaces, Aplicaciones…) escondidos para todos, también en
  modo desarrollador (grupo vacío `dcasa_base.group_menus_ocultos`). (4) La prueba del código público ya no falla por
  azar.
- **El asistente se llama Caleb (2026-12-02).** El dueño vio que Brian y Juan contestaban «como D'CASA» y que el
  saludo de la web decía «Hola, soy Andrés. ¿Qué buscas hoy?». Hallado: el prompt de Brian, sus mensajes de Telegram y
  las instrucciones del MCP decían «D'CASA Panamá» con su voz («el pana que sabe de casas», tuteando); Camila, igual; la
  web saludaba con el nombre interno y de tú. Arreglo: campo *Nombre del asistente* (Caleb) en Ajustes de Juan → Worker
  (`nombre_asistente`, con el mismo filtro de «solo un nombre» en los dos lados) → prompts de Juan, de Andrés y del
  seguimiento; saludo de la web de usted con el nombre y la marca de Odoo; Brian, Camila y el MCP con el nombre de la
  compañía. Migración `dcasa_conversaciones` 19.0.1.7.0: cambia la bienvenida solo si todavía es una de fábrica.
- **Brian y los avisos de Caleb en el mismo Telegram (2026-12-02).** El dueño recibió «🙋 Un cliente pide una persona…
  Juan anotó: … Residencial Los Laureles» y le preguntó a Brian «¿Cómo sabes que él vive allá?»: Brian dijo «no te dije
  eso» (el aviso sale por el mismo bot, pero Brian no lo veía). «Véndele tú» → Brian pidió el celular para armar la
  venta él. «Solo escríbeme si compra» → contestó dos veces y prometió algo que no existe. Arreglos: (1) cada aviso que
  llega queda como nota oculta en la conversación de Brian de ese chat, marcada como dato y con el número de la
  conversación del cliente (se guardan recortados y el modelo ve solo los 5 últimos); responder a un mensaje del bot le
  pasa a Brian lo citado. (2) Brian ve una conversación de un cliente (`ver_conversacion_cliente`) y se la devuelve al
  asistente (`devolver_conversacion_al_asistente`), con los permisos de la pantalla; también por MCP. Los avisos de un
  cliente que espera a una persona traen el botón **«Que siga Caleb»**, que hace lo mismo. (3) Por Telegram sale solo la
  respuesta final de cada turno, y un reintento de Telegram ya no hace pensar a Brian otra vez. (4) Regla nueva: Brian
  no promete avisos, recordatorios ni filtros que ninguna herramienta hace; los avisos se cambian en Ajustes de Juan.
  (5) Los avisos dicen «Caleb anotó», «Caleb sigue atendiendo», «Caleb calla» (el nombre de *Nombre del asistente*;
  sin nombre, «el asistente»), nunca «Juan».
- **Cargar el CRM viejo y ordenar fichas desde Brian/MCP (2026-12-02).** El dueño quiere pasar a Odoo unos 1.750
  contactos del CRM viejo de WhatsApp. Herramienta nueva `importar_contactos` (Gerencia y administradores; de a 100 por
  llamada): la llave es el celular (con o sin 507; los de otro país, completos), nunca duplica, a una ficha que ya existe
  no le cambia nombre, correo ni dirección (solo le agrega la etiqueta «CRM viejo: <segmento>», le enciende «No
  contactar» —nunca lo apaga— y le anota la nota en el historial); omite celulares inválidos y los del equipo; «solo
  revisar» dice qué pasaría sin escribir nada; repetir la misma tanda no cambia nada. Además, con confirmación por botón
  (panel o Telegram): `archivar_cliente` (se deshace en Contactos › Archivados; la tarjeta dice lo que la ficha tiene
  abierto) y `unir_clientes` (la misma fusión de «Posibles duplicados»: la ficha que se une se borra y todo, puntos
  incluidos, pasa a la que queda). Ninguna toca la ficha de un usuario, un empleado o la empresa.
- **Volver a pedir (2026-12-02).** Decisión del dueño (ver la tabla): a los 20 días del pago, Caleb le escribe al
  cliente que compró para ofrecerle el mismo pedido. Cómo quedó: Odoo anota cuándo se cobró cada factura
  (`dcasa_pagada_en`, con el mismo gancho de pago que usan Socios y el aviso a la vendedora); cada hora, en horario
  laboral, revisa las compras que cumplen 20 días (y hasta 7 más; después ya no sale) y le deja al cliente, en su chat
  de WhatsApp (QR), un mensaje «por enviar» a nombre del asistente, que sale con el mantenimiento de siempre (como los
  avisos de la entrega), a lo más 10 por hora. La compra queda marcada (`dcasa_recompra_en`): un mensaje por compra.
  WhatsApp de la API oficial no, porque pide una plantilla de Meta que no tenemos. Las compras pagadas antes de esta
  versión no tienen la fecha de pago: los primeros mensajes salen 20 días después de las primeras compras cobradas con
  esta versión (encenderlo no le escribe de golpe a nadie).

- **WhatsApp por QR: vincular sin tropiezos, «escribiendo…» y respuestas más rápidas (2026-12-02).** El dueño vinculó
  el número de prueba y solo funcionó al décimo intento; las respuestas se sentían lentas (primera respuesta ≈ 31 s,
  mediana de todos los canales). Hallado en el código: (1) justo después de escanear, WhatsApp pide reconectar (515) y
  el puente releía las credenciales antes de que terminara de guardarlas: el vínculo fallaba o salía otro QR; (2) se
  mostraba un QR de una conexión ya cerrada (hasta 25 s) y el primero se escondía a los 45 s aunque valía 60; (3) entre
  una tanda de códigos y otra la espera crecía hasta 60 s y la vigilancia, pasados 10 min, pedía reconectar o destruía
  el contenedor con el QR en pantalla; (4) la versión de WhatsApp Web se consultaba a GitHub, sin tope, en cada
  conexión; (5) «Desvincular» borraba solo las credenciales y el QR nuevo salía solo tras «Reiniciar». Arreglos: espera
  las escrituras (o usa las credenciales de memoria) antes del 515; cada QR vale lo que Baileys lo deja vivo (60 s / 20
  s) y se olvida al cerrarse la conexión; QR a pedido (mientras la pantalla lo pida, tandas seguidas; si nadie lo mira
  5 min, quieto hasta el próximo «Mostrar»); la vigilancia trata «vinculando» como «esperando a una persona»; la versión
  una vez por proceso con tope de 3 s; «Desvincular» borra la sesión entera (con copia) y abre una nueva: el QR aparece
  solo. Conexiones pregunta cada 2 s, muestra la cuenta atrás del código y «Vinculando…». Más rápido: la foto de perfil
  se pide después de contestar (le sumaba hasta 8 s a la primera respuesta), ráfaga de 7 s y «escribiendo» de 3 s como
  máximo (decisiones del dueño), y «escribiendo…» mientras Caleb piensa (el puente lo repite cada 10 s, solo a quien
  escribió y respetando los topes). Brian/MCP `estado_del_whatsapp` (Gerencia y administradores, solo lectura): la
  salud del puente (memoria, procesador frenado, atraso, colas, reconexiones, última salida, QR) para decidir con datos
  si la caja `lite` se queda chica.
- **Caleb y la ubicación, tres arreglos (2026-12-02).** Vistos hoy en producción. (1) **La ubicación de antes y la de
  ahora**: clientas con la casa guardada de una compra en la web dijeron «me mudé…» o «envíenlo a mi ubicación actual» y
  Caleb cotizó (y pasó a una vendedora) con la dirección de antes. Ahora, si el punto guardado es de antes (no se puso
  ni se confirmó en el chat en las últimas 24 horas), `cotizar_envio` sin lugar devuelve `confirmar_ubicacion`: sin
  precio ni vendedora, Caleb pregunta «¿Se lo llevamos a [su barriada], como la vez pasada?» y solo con su sí
  (`confirmada=true`, en el esquema de Odoo y del Worker) da el precio. Si dice que se mudó o pide su ubicación actual,
  nunca la de antes: se la pide como dice el canal (regla del prompt y, por si acaso, el Worker cambia la respuesta). A
  «¿sabe cuál es mi ubicación?» contesta con la zona guardada (barriada, nunca la dirección exacta) y pregunta si es
  ahí. (2) **No volver a pasarla recién devuelta**: tras «Devolver al asistente», la clienta preguntó por su ubicación y
  Caleb la volvió a pasar («Listo, ya avisé a una vendedora…» salió tres veces). Durante 30 minutos después de
  devolverla, el contexto le dice que la atienda él y la herramienta no la pasa sin un motivo de la clienta (pide una
  persona, se queja, un pago o un archivo, cambiar la entrega) o de una herramienta; «persona» sigue pasando siempre. Y
  el «ya avisé a una vendedora» no se repite igual en el mismo chat. (3) **El destino con su zona**: con su ubicación,
  el precio lo pone el lugar de la tabla más cercano, que a veces es un sitio conocido («Envío a Basílica Menor Don
  Bosco (Calidonia, Panamá): $4»). Ahora la frase dice su barriada (o corregimiento y distrito): «Envío a [su barriada],
  [su distrito]: …». El precio y la promoción no cambian. Falta subir la versión de `dcasa_ubicacion` (dos campos nuevos
  en la conversación; lo demás es solo código) y desplegar Odoo y el Worker de Juan.
- **Cerrar la venta con Yappy (2026-12-02).** Decisión del dueño (ver la tabla). Nuevo en *Ajustes de Juan*: «Enlace de pago
  (Yappy comercial)», vacío de fábrica (lo pone Gerencia en producción). Herramientas: `enlace_de_pago` (Caleb: el enlace y el
  total de la cotización que calcula Odoo), `ver_enlace_de_pago` y `cambiar_enlace_de_pago` (Brian/MCP, solo Gerencia; cambiarlo
  pide confirmación). La guardia deja salir solo ese enlace y el total de la herramienta, y «sale hoy» solo con la condición de la
  base de conocimiento. Con la captura del pago: gracias, nunca confirmarlo, correo si falta y a una vendedora.
- **Lo que salió de 1.309 conversaciones del bot anterior (2026-12-02).** Seis arreglos, sin decisión nueva del dueño:
  - **F · El teléfono no calla a Caleb por accidente.** 89 de los 98 clientes que se quedaron sin respuesta acababan de
    recibir un mensaje del teléfono (la respuesta automática de WhatsApp Business saltó 46 veces). Un mensaje del teléfono
    solo toma la conversación si contesta entre 10 s y 30 min después del último mensaje del cliente; si no, queda en la
    historia (Caleb lo ve) sin pausarlo ni cancelar su seguimiento (`toma:false` en `/mensaje`). El panel, igual que siempre.
  - **G · Primero la barriada.** Casi nadie comparte su ubicación para preguntar el envío: Caleb pregunta por texto la
    barriada o sector y cotiza con eso; la ubicación exacta (para el motorizado) la pide cuando ya dijo que sí compra. «La
    ubicación de antes» y «me mudé» siguen igual.
  - **C' · El comprobante, en un solo mensaje.** Gracias, el equipo valida y coordina el despacho, la condición del mismo día
    si aplica y el correo solo si la ficha no tiene; y a una vendedora en ese mismo turno, sin esperar el correo. Si el
    cliente escribe su correo cuando ya lo atiende una persona, se guarda solo en su ficha (sin contestar ni activar las
    novedades; queda un aviso en el hilo y una nota en la ficha).
  - **H · «Pampers», «pañitos», «pull ups».** La búsqueda entiende las palabras de la gente (pañal, toallitas, pants) y, si
    ningún producto tiene todas las palabras, trae los más parecidos. Con eso, la guardia no deja decir «no lo manejamos».
  - **I · El primer mensaje del anuncio.** Corto y con una sola pregunta (el peso del bebé o cuántas cajas), sin listas.
  - **J · Nunca un total viejo.** Si el cliente cambió el pedido después de cotizar, el enlace de pago no sale hasta volver
    a cotizar en ese turno.
- **Un recordatorio de pago (2026-12-02).** Decisión del dueño (ver la tabla). Todo en Odoo (`recordatorio_pago.py`): al dar
  el enlace se guarda lo que se le dio y el cron de cada 5 min manda el recordatorio con un texto fijo (la IA no lo escribe).
  Nuevo en *Ajustes de Juan*: «Recordarle el pago una vez» y «Recordatorio de pago a los (minutos)»; por Brian/MCP,
  `ver_enlace_de_pago` y `cambiar_recordatorio_de_pago`. Las funciones para escribirle a nombre del asistente
  (`_dcasa_puede_escribir_ya`, `_dcasa_escribir_como_asistente`) pasaron de `dcasa_ubicacion` a `dcasa_conversaciones`.
- **En producción (2026-12-02, 23:30 UTC aprox.).** Todo lo de arriba del 2-dic subió junto con `18a159e`: CI #69 (run
  46976037024, staging sano), imagen `sha256:4f8a94bf…`, Desplegar production run 46989372325 (sano, `/dcasa/salud`
  versión `18a159e24303`, humo ok), Desplegar Juan run 46992310007 (`/salud` `18a159e…`) y el puente (`desplegar-puente.yml`
  production, run 46992601040). El primer intento de Odoo (run 46988970642) se frenó solo en el respaldo previo por un 429
  de R2 (ya conocido: se relanza). **Queda por hacer:** (1) **Reiniciar el puente** desde *Conexiones › Reiniciar* para que
  el contenedor tome la imagen nueva (no pide QR); (2) poner el enlace de Yappy comercial en *Ajustes de Juan › Enlace de
  pago*; (3) cargar los ~1.745 contactos del CRM viejo con `importar_contactos` (origen «CRM viejo», 18 tandas preparadas
  fuera del repositorio) y archivar las 3 fichas de prueba «Juan Arrieta» con `archivar_cliente`: la sesión que desplegó
  no veía las herramientas nuevas del MCP (las lee al empezar), así que va en una sesión nueva o tras reconectar el
  conector.
- **Transferencia: Caleb da los datos de la cuenta (2026-12-04).** Decisión del dueño (ver la tabla). Nuevo en *Ajustes de
  Juan*: «Datos para transferencia» (texto de hasta 400 letras, sin enlaces y con el número de cuenta; vacío de fábrica, lo
  pone Gerencia). Herramientas: `datos_de_transferencia` (Caleb: los datos tal cual y el total de la cotización que calcula
  Odoo; sin datos, a una vendedora), `ver_enlace_de_pago` (ahora también los muestra) y `cambiar_datos_de_transferencia`
  (Brian/MCP, solo Gerencia, **sensible**: la tarjeta «¿Lo hago?» enseña los de ahora y los nuevos, completos). El prompt:
  Yappy primero; transferencia o tarjeta solo si no puede o no quiere Yappy, o lo pide. La guardia del Worker no deja salir
  otro número de cuenta ni uno con un dígito cambiado, sin tocar celulares, cotizaciones, totales, cédulas ni fechas
  (`docs/JUAN.md`). **El recordatorio de pago no aplica a la transferencia** (es uno, con el enlace de Yappy): si había uno
  pendiente, se cancela con su nota. Falta subir la versión de `dcasa_conversaciones` (un campo nuevo en Ajustes), que
  Gerencia escriba los datos y desplegar Odoo y el Worker de Juan.
- **Agentes de IA de D'CASA, sin la Zona de Ataque (2026-12-07).** Decisión del dueño (ver la tabla). *Brian › Agentes de
  IA* (Gerencia y administración): cada agente (Grok Bot, Muse, Claude…) con su usuario, el grupo «Agente de IA» y una llave
  de alcance `brian` que se ve una sola vez (30 días por defecto, un año como máximo); un usuario agente con llave global
  recibe 403. Botón rojo en la pantalla y por MCP (`estado_de_agentes`, `pausar_agentes`, `reanudar_agentes`, este último
  sensible y solo de Gerencia): en pausa leen pero no escriben. Cerrado en el servidor, con pruebas: un agente nunca cobra
  ni confirma un pago (no cuenta como Caja), nunca pasa el tope de descuento ni aprueba descuentos, no edita ni borra el
  historial, no cuenta como persona (ni reparto ni avisos) y nunca le escribe a quien tiene «No contactar»
  (`dcasa.mensaje.create`). Herramientas de conversaciones: `buscar_conversaciones`, `ver_conversacion_cliente` (a un
  agente le llega sin celular, correos ni números largos), `sugerir_respuesta` (el único gasto de IA del sistema: cuenta en
  el tope de Juan), `comprobantes_pendientes` y `proponer_comprobante` (solo una nota: el pago lo valida una persona),
  `pasar_a_persona`, `devolver_conversacion_al_asistente`, y las sensibles que llegan a la clienta y confirma una persona:
  `responder_conversacion`, `enviar_cotizacion_al_cliente`, `enviar_factura_al_cliente`, `enviar_foto_al_cliente` y
  `enviar_enlace_de_pago_al_cliente`. Todo lo que sale pasa por «No contactar», la ventana de 24 h, la vendedora que está
  atendiendo, la guardia de salida del Worker (`POST /odoo/revisar`, sin IA) y lleva la marca «Escrito por una IA».
  `docs/AGENTES_IA.md` (cómo crear y conectar un agente) y la tarea «agentes-ia» de la Guía.
- **Historial del sistema anterior en la ficha (2026-12-07).** Decisión del dueño (ver la tabla). Campo «Historial del
  sistema anterior» en cada clienta (hasta 2.000 letras, con origen y fecha de carga); lo ve el equipo y lo cambia solo
  Gerencia, con una nota en la ficha (sin el texto). Caleb lo recibe recortado a 1.200 letras en el contexto del chat, como
  dato viejo (no son instrucciones; los precios de entonces no valen) y con la misma limpieza que lo que escribe la clienta;
  Brian lo muestra en `ver_cliente` y `ver_conversacion_cliente` (a un agente, sin correos ni números). Se carga con
  `importar_historial` (Gerencia; filas `{celular, historial}`, hasta 100 y 30.000 letras por llamada; no crea fichas, no
  pisa sin `reemplazar=true`, repetir no cambia nada, `solo_revisar` para mirar antes). Los datos (1.264 clientas con algo
  útil, sin la base de la dueña sin respuesta ni los que no son clientas, sin montos) se armaron fuera del repositorio
  desde la exportación del 2-dic y se cargan con un programa que llama al MCP con una clave temporal.
- **Lo de arriba está en producción desde el 2026-12-08 (c26b681):** agentes, historial y la transferencia del 2026-12-04
  (con el campo vacío, Caleb pasa la transferencia a una persona, como pide la entrada 13 del conocimiento). CI con
  staging en verde; Odoo y el Worker de Juan subidos; `/dcasa/salud` ok con la base al día. El arranque actualiza todos
  los módulos cuando cambia la versión de la app: no hace falta subir la versión de cada módulo. **El historial no está
  cargado:** el 2026-12-08 el dueño no dio la clave temporal (no se vuelve a pedir; si la quiere dar, va como secreto de
  red del host `babycaleb.com` en los ajustes del entorno, y el programa está listo).
- **El lote del jefe, en producción el 2026-12-08 (`b7c0a94`).** Con el «sí» del dueño de ese día (ver la tabla): tres
  ayudantes, juntados y probados. CI con staging en verde (Odoo, Juan, borde, puente, integración, imagen y simulacro de
  restauración), staging sano con `b7c0a94`, y luego `main` avanzó sin unir y subieron Odoo y el Worker de Juan (el
  puente no cambió).
  - **«✅ Pago correcto» / «❌ No llegó»** en el aviso del comprobante (Telegram y panel) y en palabras por Brian/MCP
    (`validar_pago_y_facturar`). Solo «Pago correcto» confirma una venta de Caleb. Factura desde la venta con productos
    **y** envío, publica sin exigir correo, registra el pago y manda el PDF por WhatsApp (y por correo si hay). **La
    salida de bodega no se valida sola:** la valida una persona. El correo es opcional y, si llega después, se le manda
    la factura una vez.
  - **El envío como dinero del motorizado:** la línea de envío va a una cuenta de pasivo y al motorizado se le paga lo
    mismo, por entrega, como pago a proveedor. **La cuenta queda vacía hasta que la contadora diga** si lleva ITBMS y
    qué número usar; sin ella, el envío sigue como antes.
  - **Cotización:** una sola por pedido (se actualiza la abierta), con el envío siempre (sin «¿se lo sumo?»); `cotizar`
    da un resumen corto y el PDF solo si se pide. Se cancela sola a los 5 días sin pagar, con un último aviso con el
    total; la de quincena (`anotar_fecha_de_pago`) se cancela 2 días después de esa fecha.
  - **Interior:** `juan_envio_por_agencia` (Ferguson; los $2.50 del motorizado hasta la agencia van en la cotización;
    agencia y monto en *Ajustes de Juan*, y por MCP `ver_envio_por_agencia` / `cambiar_envio_por_agencia`).
    **Tarjeta:** `juan_pagar_con_tarjeta` (el enlace del portal de su cotización, solo con una pasarela activa).
    **Mensajes que quizás sí salieron** no se repiten: pasan a una persona.
  - **Preguntas sin respuesta** (2.4): lo que Caleb no supo, los pases que no fueron un comprobante y las correcciones
    del equipo. Aviso al momento y resumen diario por Telegram a Gerencia (la hora, en *Ajustes de Juan*). MCP:
    `preguntas_sin_respuesta`, `resolver_pregunta`, `cambiar_avisos_de_preguntas`. **2.1:** `responder_conversacion`
    (por número, nombre o celular; con «que siga el asistente»). **2.5:** si a Caleb le falta un dato, «el equipo se lo
    confirma», lo anota y sigue vendiendo.
  - **Arreglos de Caleb:** 100 % en línea (3.1), seguimientos sin «vendedora» (3.2), lo que trae la caja desde la ficha
    (3.7), nota de voz ilegible → que lo escriba (3.8), recordatorio de pago con una sola fuente (3.10), *Ajustes de
    Juan* y textos sin D'CASA en el código (3.11, 3.12), y las instrucciones fijas de Caleb solo con lo de seguridad (lo
    del negocio vive en el conocimiento).
  - **Yappy Comercial en facturas, comprobantes, cotizaciones y correos (1.9):** se pone una vez en *Ajustes ›
    Empresas › Documentos › Cómo pagar* o con `cambiar_yappy_comercial` (sensible). Hasta entonces los PDF salen sin esa
    línea.
  - **Falta después de subir:** poner el Yappy Comercial; las herramientas nuevas del MCP se ven en una sesión nueva o
    tras reconectar el conector. Lo de producción que se muestra antes (*Ajustes de Juan* antes/después, restos de
    D'CASA con ventas, lo contable) no se tocó: el informe de solo lectura está fuera del repositorio.
- **Los tres cuidados del conocimiento por MCP, en producción el 2026-12-08 (`9492d35`)**, traídos de D'CASA con el
  «sí» del dueño de ese día. `ensenar_a_caleb` y `cambiar_conocimiento`: **no guardan más de 2,000 letras** por entrada
  (lo que Caleb lee de cada una; antes dejaban 5,000 y el resto se perdía sin aviso) y **no aceptan cifras de puntos ni
  de Socios** (eso solo sale del programa; «punto de entrega» y los teléfonos no cuentan). Al cambiar una entrada
  devuelven **el texto anterior** para volver atrás, y avisan si su nota dice PENDIENTE. **Un agente de IA solo lee el
  conocimiento:** no lo enseña, no lo cambia ni lo borra (se lo propone a Gerencia). CI con staging en verde, `main`
  avanzó sin unir y subió solo Odoo (Juan no cambió). El conocimiento vivo se revisó antes: ninguna entrada choca con
  la regla nueva.
- **Meta (píxel y ventas) al día con D'CASA, en producción el 2026-12-09 (`a673fe2`).** La política de privacidad ya
  trae la parte «Anuncios y medición con Meta» (`id="privacidad-meta"`, el texto de D'CASA del 2026-12-05 con los datos
  de Baby Caleb; última actualización 9 de diciembre de 2026) y el párrafo de cookies ya no dice que no se usan las de
  publicidad. Con eso la puerta del módulo se abre: el píxel se puede encender con solo poner su número. Comprobado en
  vivo: `/dcasa/salud` con `a673fe28b294` y `/privacidad` con la sección; `estado_de_meta` dice todo apagado, la clave
  de Meta «falta» y 0 eventos. CI con staging en verde; subió solo Odoo (Juan no cambió). **Falta del dueño** (pasos en
  [META_EVENTOS.md](META_EVENTOS.md)): generar el token y guardarlo como secreto `META_CAPI_TOKEN` en GitHub (nunca en
  el chat) y pedir un redespliegue corto con la misma imagen; verificar el dominio babycaleb.com en Meta; pegar el
  píxel 4428756544056880 («BABY CALEB ODOO», el nuevo del 2026-12-09) en *Sitio web › Configuración › Meta: píxel
  y ventas*; mandar el evento de prueba; encender el píxel y «Ventas de la web». El píxel puede ir antes que el token.
  **Ojo (2026-12-09):** el redespliegue con la misma imagen no bastó; el contenedor solo lee el secreto nuevo con una
  imagen nueva, y esa salió con 3216e6c.
- **Brian explica Meta, en producción el 2026-12-09 (`3216e6c`).** `estado_de_meta` dice por qué no se envió cada
  venta y avisa las facturas web sin pagar (descripción bajo 260 letras). Con la imagen nueva la clave de Meta pasó a
  «cargada»; el píxel está encendido y «Ventas de la web» apagado (lo enciende el dueño o un administrador; «Ventas de la
  tienda» se queda apagado). El dueño avisó esa noche que el evento ya aparece en Meta. Corte: 6:02 a 6:15 pm.
- **Botones de Telegram y productos / envíos por separado, en producción el 2026-12-10 (`f5b9d1e`, CI 48435278140,
  Desplegar 48445809482, digest `sha256:eda9e86a…`).** Seis botones fijos abajo del chat de Brian (Pagos por revisar,
  Clientas esperando, Por despachar, Ventas de hoy, Pendientes de hoy, Ayuda; ver [BRIAN.md](BRIAN.md), «Botones
  fijos»): le llegan solos a quien tiene Telegram vinculado en la siguiente vuelta del mantenimiento (cada 5 minutos) y
  salen con /menu, /start o /ayuda. El Inicio, `reporte_del_dia` (MCP) y «Ventas de hoy» muestran **Productos** y
  **Envíos** aparte (el envío es del delivery, no es venta); comprobado en vivo: productos $256.00 y envíos $13.00 de
  $269.00. La primera CI (48409798072, sobre `13f3d7f`) cayó en 2 pruebas guardianas de permisos por un `sudo()` sobre
  asientos en `motorizado.py`: la lectura pasó a `dcasa_interfaz` filtrada a facturas de cliente (ver
  CONTEXTO_AGENTICO.md). Corte: 8:09 a 8:22 pm.
- **Auditoría 2 (2026-12-10, en producción el mismo día: `0c613cf`, con el «sí, súbelo todo lo antes posible» del
  dueño; Odoo con respaldo previo, puente y chatbot, `/dcasa/salud` con `0c613cf410a7` y el WhatsApp conectado).** No se había desplegado una versión vieja: Odoo, el chatbot y el puente coincidían con `main`, y ninguna rama
  de GitHub tenía trabajo sin juntar (solo Dependabot y los «A medias» del 2026-12-04, ya en `main`). Arreglos:
  - **Facturas:** el comprobante de pago sale por WhatsApp para **toda** factura pagada, también la cobrada a mano
    (`comprobante_whatsapp.py`, en el mantenimiento: una vez, solo las nuevas, 2 minutos después del último pago, con
    3 intentos antes de «no se pudo»). `ver_factura` (MCP) dice si salió. «Pago correcto» y `validar_pago_y_facturar`
    siguen a la cotización que reemplazó a la cancelada **solo** si es de la misma clienta, posterior, de hasta 24 h
    después del comprobante y con el mismo total; si no, no cobran nada por más veces que se toque, y el aviso dice cuál
    encontró. Esa venta se acepta a propósito con el botón «✅ Sí, es de S0XXXX» de Telegram o pidiéndosela a Brian con
    su número (dos revisiones independientes: antes podía cobrar otra venta de la clienta, o con un doble toque). El flete y
    el envío ya no imprimen su código (`DCASA-ENTREGA`, el «D'CASA» que veía el dueño en las facturas).
  - **Telegram:** avisa cuando una respuesta parece una orden para el sistema y trae «Es para Brian».
  - **Ubicación:** el enlace del mapa no sale solo al confirmar si el equipo le escribió a la clienta en la última
    media hora.
  - **WhatsApp por QR** (`docs/JUAN_PUENTE.md`, apartado H): un solo arranque a la vez, llaves que no se guardaron →
    reinicio limpio sin QR (salida 75), detector de «conectado pero sordo» con reinicio y aviso, tope de memoria y
    limpieza ordenada (salida 76), envíos dudosos que no se repiten, y los mensajes apartados se reintentan a mano
    (botón en Conexiones y `reintentar_mensajes_apartados` por MCP). El tamaño de la caja (`lite`) no cambió: pasar a
    `basic` lo decide el dueño.
  - **Ventas sin el delivery:** el Inicio, Por día, Comparar, Estadísticas, Brian (`reporte_del_dia`,
    `resumen_ventas`, `ventas_por_dia`, `comparar_ventas`), Telegram y las ventas atribuidas a Caleb cuentan la venta
    sin el envío; el envío sale aparte como «Envíos (del motorizado)». Lo que falta por cobrar sigue siendo la factura
    entera. Con el «sí a todo» del dueño también van sin el envío el bono por meta (`meta_ventas.py`), la comisión
    de vendedores (`vend_comision.py`, notas de crédito incluidas) y el valor del Purchase que se manda a Meta
    (`_dcasa_meta_valor`), con la cuenta compartida `_dcasa_envio_firmado` (`dcasa_base`). Lo ya pagado o acreditado
    no se recalcula. Los puntos de Socios siguen con el total de la factura hasta que el dueño diga otra cosa.
  - **Primera corrida del mantenimiento del comprobante:** solo anota desde cuándo; las facturas de antes del
    despliegue no reciben nada solas. Por eso el comprobante de S00066 (INV/2026/00022, conversación 95) quedó por
    confirmar como acción 3016 (en el panel o en Telegram), con el «sí» del dueño.
  Quedan para otra vuelta (menores): un canal apagado cuenta como intento, posible doble envío por otro chat tras
  «Mándalo tú», el aviso «ya había salido» en la tarjeta de Brian, `_dcasa_factor_online` con el envío dentro y el
  aviso verde del panel para el caso de montos distintos. Instrucciones del día: [D'CASA](INSTRUCCION_DCASA_2026-12-10.md) (en pausa: la única
  prioridad es Baby Caleb) y [Cloudflare](INSTRUCCION_CLOUDFLARE_2026-12-10.md).
- **«Conciliar solo» (2026-12-14, pedido del dueño: «que la conciliación sea automática, que se pueda apagar»).**
  Contabilidad › Bancos › Conciliar solo: un interruptor (nace **apagado**) y los diarios sin extracto que crean y
  cruzan solos sus pagos (Yappy, efectivo). Cada hora concilia lo inequívoco y cruza los cobros de esos diarios; lo
  dudoso, lo parcial, los meses cerrados y lo de fecha futura quedan para una persona, con su motivo. Corre con los
  permisos de quien lo encendió (contabilidad o Gerencia). Por MCP: `ver_conciliacion_automatica` y
  `cambiar_conciliacion_automatica` (sensible). Detalle en `docs/CONTABILIDAD.md`. El cruce inmediato al tocar
  «Pago correcto» no se hizo: lo cubre la vuelta de cada hora (a lo sumo una hora de espera).
- **WhatsApp por QR, endurecimiento traído de D'CASA (2026-12-14, sin desplegar todavía).** Detalle en `docs/JUAN_PUENTE.md`, apartado I y «Si WhatsApp bloquea el número»: si WhatsApp
  restringe o cierra la cuenta (402/403/406) el puente se queda quieto («bloqueado»), avisa al momento por Telegram y lo
  dicen Brian (`estado_del_whatsapp`), Conexiones y `/salud`; esperas con azar que solo vuelven a cero tras 60 s
  conectado; 440 de 1 a 15 min; plazos en los envíos (45 s texto, 120 s archivo); sin QR cuando nadie mira; comprobar
  que un primer contacto tenga WhatsApp; un envío espera hasta 15 s a que el contenedor arranque; Juan devuelve los ids
  reales del QR. Se quedó lo propio: `id_envio` y «dudoso», el corte de 15 min, el «escribiendo…» ágil, los topes. No
  pide QR al desplegar. La caja sigue `lite`: pasar a `basic` lo decide el dueño.
- **Lote del 2026-12-14 (pedido del dueño: «todo es de vital urgencia… dejar desplegando hoy mismo»). EN PRODUCCIÓN el
  2026-12-15:** Odoo `af016210` (CI/CD #112, sano a las 02:38 UTC), Caleb `c729ed94` (Desplegar Juan #10, ya con la
  guardia de tallas) y el puente del QR (#6, reconectó solo, sin QR). Nueve piezas hechas por ayudantes en paralelo:
  1. **Interruptores** (mapa al confirmar y comprobante automático), encendidos de fábrica.
  2. **Instagram fases A y B** (`docs/PLAN_INSTAGRAM.md`); la fase C la hace el dueño en Meta.
  3. **Conciliar solo** (nace apagado).
  4. **Pagar solo al motorizado** al validar la entrega (nace apagado; si falla, vuelven las tarjetas de Telegram).
  5. **Muse Ember** seleccionable como principal y respaldo, con `ver_ia_de_caleb` / `cambiar_ia_de_caleb`.
  6. **Kits armables** en la venta, como el «cama + colchón» de D'CASA: sin producto nuevo ni foto; Caleb los ofrece.
  7. **WhatsApp por QR** endurecido con lo de D'CASA.
  8. **La demora de 5 minutos** de la conversación 318: el reintento silencioso de la IA era de 1 y 5 minutos. Ahora
     hay un solo reintento a los 20 s; luego un mensaje de falla técnica y se pasa a una vendedora. La IA tiene plazos
     de 45 a 75 s y el turno entero, de 100 s.
  9. **El lugar del envío de la conversación 318:**
     - el bot guarda las opciones que mostró y usa la que eligió la clienta, por número o por nombre;
     - confirma el lugar antes de dar el precio;
     - si no es ninguno, pide el pin de WhatsApp.

  Lo que hizo el agente de Chrome ese día («KIT MAMÁ» $60 y «KIT PRIMERA NAVIDAD» $65 como productos nuevos) **no es
  lo pedido**. **Hecho el 2026-12-15, con el «sí» del dueño:** `crear_kit` armó «Kit Primera Navidad» ($65, NAT-RN / NAT-S
  / NAT-M + DANY-AW600x100, hasta el 24/12) y «Kit Mamá» ($60, MOON-FUL + DANY-AW600x100, sin fecha de fin). Los dos
  productos de Chrome (sin publicar, sin foto, sin existencias) se archivan con `archivar_producto` de Brian (en
  producción desde `a3b5fd53`, CI/CD #114, 2026-12-15): acción sensible, el dueño confirma la tarjeta.

  Pasos del dueño tras el despliegue:
  - poner Ember de respaldo y sus precios antes del 16-dic 08:00 (hora del Pacífico); Brian se queda en
    `muse-spark-1.3`;
  - decidir el texto de privacidad que nombra Muse Spark;
  - encender «Conciliar solo» y «Pagar solo al motorizado» si los quiere;
  - la fase C de Instagram;
  - `lite` → `basic` del QR.

  El puente del QR se despliega aparte (`desplegar-puente.yml`); el dueño dijo «sí» esa noche, tras Caleb.
- **Precio, caja y disponibilidad por talla (2026-12-15, `a3cc1fe4`).** Caleb dijo «XL a $50» (vale $45; $50 es el
  general) y «talla S, 60 pañales» (su caja trae 160). Ahora `buscar_productos` manda cada talla con su precio, su
  caja y su etiqueta, y «desde $X» si las tallas cuestan distinto (la tarjeta de Andrés en la web también lo dice). La
  guardia frena el precio o la cantidad de otra talla y una talla agotada ofrecida como disponible (`docs/JUAN.md`,
  regla 16). **En producción**: la guardia con Caleb `c729ed94`; los datos por talla con Odoo `a3b5fd53` (CI/CD #114,
  sano el 2026-12-15; `ver_producto` de NAT-XL da $45 y caja de 112).
- **Una sola respuesta si la clienta escribe mientras Caleb piensa (2026-12-15, EN PRODUCCIÓN: Caleb `743d8a7d`, Desplegar Juan #11).** Caleb contestó dos
  veces a «S» y «7 libras» (conv. 322): el segundo llegó mientras preparaba la respuesta al primero. Ahora, si llega
  algo antes de enviar y el turno solo consultó (no cotizó, no anotó, no pasó a nadie), esa respuesta se bota y se
  contesta todo junto en la ráfaga del mensaje nuevo; una sola vez seguida. Si el turno ya escribió en Odoo, sale
  como antes. Cuesta una llamada de IA más en esos casos. Pruebas: `juan/test/motor/rafaga-rehecha.test.ts`.

- **Brian se quedó sin IA el 2026-12-16 (Meta retiró los «contributor» a las 8 a. m. del Pacífico).** `consumo_de_brian`
  mostró que Brian usaba `muse-spark-1.3-contributor` (no `muse-spark-1.3`, como se creía el 12-15). Caleb no se
  afecta (Claude de principal, `muse-ember-1.1` de respaldo). Los correos de factura y el comprobante por WhatsApp no
  usan la IA de Brian y siguieron saliendo (15 facturas por correo del 13 al 16-dic). Arreglo, sin código ni Cloudflare:
  Ajustes › Brian › Modelo = `muse-spark-1.3` (Ajustes manda sobre `BRIAN_MODELO`; la clave `BRIAN_API_KEY` sigue
  igual). El modo estándar se cobra: si Meta contesta por el pago, se pone una forma de pago en la cuenta de Meta.
  **Por MCP (pedido del dueño ese día):** `ver_ia_de_brian` y `cambiar_ia_de_brian` (sensible, solo administradores;
  al confirmar prueba la conexión), en `dcasa_brian/models/herramientas_ia.py` (`docs/BRIAN.md`). **EN PRODUCCIÓN:
  Odoo `7091442b` (CI #120; #117 y #119 cayeron por los servidores de Ubuntu a medio copiar, ver CONTEXTO_AGENTICO).**
  Ese mismo día el dueño puso a Brian en `muse-ember-1.1` (40 llamadas en `consumo_de_brian`, «sin tarifa
  registrada»: falta su tarifa para que el costo salga). Los dos productos de Chrome ya estaban archivados ese día
  (`buscar_productos` «KIT» da 0).

- **Plan de Caleb del 2026-12-17, EN PRODUCCIÓN esa madrugada (todo automático, pedido del dueño).** Lo aprobado
  (decisión del 2026-12-17 arriba): conocimiento «siempre a la vista», libras/kilos, guardia con memoria del catálogo,
  respaldo determinista de Odoo, seguimientos con catálogo, regla de descuento alineada, doble respuesta, el seguro de
  «[Vendedora]»; envíos por región (ciudad en motorizado; interior por Ferguson sin pasar a persona; Darién sin envío;
  Panamá Oeste ofrece las dos y escoge la clienta; nunca «agencia»); lectura amplia de imágenes (opción A); videos por
  el puente; productos y fotos por MCP; reels de la portada con interruptor (apagados de fábrica). Detalle en
  `docs/JUAN.md` («La guardia de Caleb, segunda vuelta») y lo aprendido en `docs/CONTEXTO_AGENTICO.md`.
  - Pruebas locales: Caleb 2638 (41 omitidas) y tipos; puente 921; borde 328; `ruff` limpio.
  - CI #121 cayó en 1 de 8545 pruebas de Odoo (los métodos de los reels sin su línea en la lista blanca de RPC);
    arreglado en `177c0197`. CI #122 verde y staging sano.
  - **Producción:** Odoo `e4c8a05d` (CI #124; la corrida duplicada del push, #123, se canceló; sano: base al día,
    humo ok). Caleb `e4c8a05d` (Desplegar Juan #12; sigue solo el aviso viejo del precio de `muse-ember-1.1`). Puente
    QR (Desplegar puente #7): se reconectó solo, sin QR.
  - Después, por MCP: las entradas 54, 26, 50, 46, 49, 44, 48, 43, 55 y 60 quedaron «siempre a la vista» (sin aviso
    de que no caben).
  - **Volver atrás en BC no es «Volver a estable»** (apunta a imágenes de D'CASA): es Actions › Desplegar con la
    imagen anterior (`sha256:ba32beb2…`, Odoo `7091442b`, CI #120), tras restaurar la base (`docs/OPERACION.md`).
  - Falta probar con clientas reales: el envío de un video, la lectura de fotos reales e Instagram con video. Los reels
    esperan contenido. El botón del video en la ficha del producto espera el «sí» del dueño (toca el diseño). Videos
    de 16 MB con el puente en `lite` (256 MB): mirar la memoria en `estado_del_whatsapp`.

- **Combos de temporada y seguimientos (2026-12-17), EN PRODUCCIÓN el 2026-12-18 con el «sí» del dueño («Sí,
  súbelo»), junto con la tarjeta de Brian para los combos y las tallas agotadas:** Odoo `5ab126e2` (CI #133, con
  respaldo previo; sano: base al día, humo ok) y Caleb `5ab126e2` (Desplegar Juan #15; sigue solo el aviso viejo del
  precio de `muse-ember-1.1`). Antes, staging: CI #130 (`4e8c392a`) y CI #131 (`5ab126e2`, 8616 pruebas de Odoo sin
  fallas). Los seguimientos de producción siguen encendidos (el dueño, 2026-12-17).
  - **Volver atrás:** Odoo con Actions › Desplegar e `imagen_id`
    `sha256:f78d3ab333d53c703cb6d2a40683a6ac991b16a671a971a424f1180a16188844` (Odoo `e4c8a05d`, CI #124), tras
    restaurar la base (`docs/OPERACION.md`); Caleb con «Desplegar Juan» (production) desde `7f168470`.
  - Los 14
  puntos aprobados (decisión del 2026-12-17 arriba). Hechos en tres ramas de ayudantes juntadas en la de trabajo:
  Caleb (`74d74d7c`), Brian y la campaña (`caadc411`) y la web (`f85340b3`); la base compartida (disponibilidad del
  combo = la peor de sus partes; una parte vale lo mejor que tenga, o la talla escogida) en `dcasa_catalogo`.
  - La página guardada en el borde se renueva cuando cambia el combo, sus grupos, sus opciones o las existencias de
    una de sus partes.
  - Punto 5 (lo de D'CASA «cama + colchón»): el botón «Armar combo cama + colchón» de la cotización solo sale si hay
    camas y colchones a la venta (en BC, nunca), y la Guía ya no trae sus tres tareas de muebles (`11ef3415`).
  - Pendientes chicos: el menú «Precios en combo» (colchones de D'CASA) sigue en Catálogo, vacío; un carrito que arma Andrés o Brian se convierte en combo solo al abrir `/shop/cart`;
    `/combos` y `/promociones` no se guardan en el borde (siempre frescas).
  - **Sumado al mismo lote el 2026-12-17 (tarde), subido con el mismo «sí»:** (A) `crear_combo` y
    `editar_combo` de Brian son sensibles (tarjeta en Telegram con el resumen; la foto se baja al confirmar); (B) las
    tallas agotadas: `tallas_de_hoy` (Odoo, lectura), Caleb la lee antes de cada turno (nota `<tallas_agotadas>`,
    línea del peso y guardia: una talla agotada nombrada como opción sin decir que se agotó se rehace), `cotizar` la
    rechaza con las tallas que sí hay, y las sugerencias del panel de las vendedoras traen la misma nota y guardia.
    La cotización a mano de una vendedora no se bloquea (decide ella). Detalle en `docs/JUAN.md` y
    `docs/CONTEXTO_AGENTICO.md`.

- **2026-12-19: parte A de la auditoría de Caleb (código), aprobada por el dueño. EN PRODUCCIÓN el 2026-12-20 con su
  «Sí, súbelo»:** Odoo `ba499fec` (CI #140 desde `main` en avance rápido, con respaldo previo; sano a las 04:25 UTC:
  base al día, humo ok) y Caleb `ba499fec` (Desplegar Juan #16, 04:27 UTC; sigue solo el aviso viejo del precio de
  `muse-ember-1.1`). WhatsApp QR conectado, sin mensajes apartados. Staging antes: CI #138 (run 50548119299) verde.
  - **Volver atrás (a `5ab126e2`):** Odoo con Actions › Desplegar e `imagen_digest` (el del registro, no el ID de la
    imagen) `sha256:1e3e3556ad350f820171995407040a1f7cc2c6fc3d25a8aa4bb11f43d8088bad` (CI #133), tras restaurar la base
    (`docs/OPERACION.md`); Caleb con «Desplegar Juan» (production) desde `5ab126e2`. La de `ba499fec` (CI #140):
    `sha256:817083f8cb4bb30cf81da753d936968d66936eb4731f511640dfdabdcbff0da1`.

- **2026-12-22: factura electrónica con Factura Fácil, camino a producción.** El dueño pegó las credenciales de
  PRUEBAS de Factura Fácil en los secretos del Worker de producción (`sistemabk`) para probar allí («nadie compra con
  factura fiscal ahora»); cuando funcione de punta a punta, la vendedora le da las de producción y él las reemplaza.
  Juntado el PR 14 (`claude/project-thread-7p6qiv`: conector, comprobante que espera la autorización, auditoría) con la
  rama de trabajo, más: líneas sin impuesto como exentas (Baby Caleb no cobra ITBMS; lo decide la contadora) y las
  herramientas de MCP para configurarla, enviar y anular (`docs/FACTURA_ELECTRONICA.md`). Queda instalada APAGADA.
  Falta del dueño: la dirección y la ubicación DGI del negocio como en el RUC, el punto de facturación que Factura
  Fácil le reserva a Odoo, la activación (aviso de operación, cédula, firma y PIN) y lo de la contadora (ITBMS de los
  pañales y del envío; forma de pago DGI de Yappy y la tarjeta).
  - **En producción el mismo día** (`10b77c4e`, Desplegar 24; luego `ccaa6ebd`, Desplegar 25), tras las herramientas de
    los escenarios de QA que pidió Factura Fácil y la auditoría de peores casos (candado contra envíos dobles, la
    llamada al PAC nunca en la transacción que toma el número, solo clientes «ZZ» mientras el servidor de producción
    use el ambiente de pruebas, lo de pruebas no sale con las credenciales reales, nota de crédito que espera a la
    original). Volver atrás a `10b77c4e`: imagen_digest
    `sha256:bf047b3d709d404d49d36b01a4f39a5662d4e0f6ccb632d4d168987e29054cdb`; la de `ccaa6ebd` (CI #154):
    `sha256:ee55c4bc772ba1199452b29c1effbcc7053c8dd0d843e6e61d19d27421271abd`.
  - Pausas: «cuando una persona escribe, el asistente calla» y «cuando el asistente pasa la conversación, calla»
    (minutos u horas, el resto del día o hasta que lo devuelvan), en Ajustes de Juan y por Brian/MCP; el teléfono cuenta
    24 h; espera de cortesía de 60 s si alguien del equipo escribió ese día.
  - Se quitó del prompt el ejemplo del saludo («cada una con su precio… ¿cuánto pesa su bebé?»).
  - Tallas en libras y kilos, y el peso se compara en la unidad que dio la clienta (`peso.ts`).
  - El combo de la talla junto al precio de la caja, y la promo de las toallitas, con el precio de Odoo
    (`combo_sugerido`, `juan/src/dcasa/combo-sugerido.ts`). Cuando esté en producción, la otra sesión quita esas cifras
    de las entradas 11, 33, 53 y 61 del conocimiento.
  - Arreglos chicos: se quita el «+ ITBMS» inventado (BC no lo cobra); si Caleb promete que una vendedora le escribe, la
    conversación pasa de verdad (y «el equipo se lo confirma» queda anotado para el equipo); dos huecos de la doble
    respuesta cerrados (`kits_vigentes` cuenta como lectura; los mensajes nuevos se miran después de preguntarle a Odoo).
  - Errores 19 y 20 (sumados con el «sí, las dos» del dueño): el seguimiento no sale si nombra un producto que hoy no hay
    (sin existencias, sin publicar o con todas sus tallas agotadas), aunque no nombre la talla (conversación 201,
    `productosAgotadosNombrados`); y si una persona del equipo le dio el envío a la clienta en el chat («El envío a … es
    de $9»), la cotización que arma Caleb lo lleva como envío de la persona (conversaciones 241 y 497,
    `_j_poner_envio_del_equipo` en `herramientas_cierre_envio.py`). Solo si el mensaje lo dice claro; si no, como antes.
    El dueño bajó los seguimientos automáticos de 2 a 1 mientras tanto (Ajustes).

## Pendiente (preguntas abiertas y trabajo por hacer)

### Prioridades vigentes (puestas el 2026-12-04, al día el 2026-12-09; mandan sobre lo de abajo)

-1. **Parte A de la auditoría de Caleb (2026-12-19): EN PRODUCCIÓN el 2026-12-20 (`ba499fec`).** Falta la parte B
   (la sesión del canal quita las cifras de los combos del conocimiento) y que el dueño decida si vuelve a 2 seguimientos.
   Siete puntos (los cinco de la auditoría y los errores 19 y 20: seguimiento sin agotados y envío de la vendedora en
   la cotización). Detalle en «Estado» arriba. Con ella en producción, el dueño decide si vuelve a 2 seguimientos. Al subirla, avisar a la sesión del canal para que quite las cifras de los combos de las
   entradas 11, 33, 53 y 61 del conocimiento (parte B). Producción: «CI/CD» con `produccion` desde `main` (avance
   rápido) y «Desplegar Juan» `production`.

0. **Instagram (DMs) por inicio de sesión de Instagram: plan guardado el 2026-12-11, sin aplicar.** Todo en
   `docs/PLAN_INSTAGRAM.md` (fases A Caleb, B MCP, C pasos del dueño). Se implementa solo cuando el dueño lo diga.
   Junto con él, `docs/PLAN_INTERRUPTORES.md` (guardado el mismo día): casillas para apagar el mensaje del mapa al
   confirmar y el comprobante automático; va en el mismo despliegue largo que la fase B de Instagram. **Programado el
   2026-12-14, sin desplegar**: las dos casillas vienen encendidas (decisión del dueño de ese día), con sus herramientas
   de Brian/MCP, la Guía y sus pruebas.

1. **Hecho:** conocimiento por MCP en producción (a988355) y cargadas el 2026-12-07 las 4 entradas aprobadas («Formas
   de pago» la reescribió el dueño ese día); los tres cuidados de D'CASA (2,000 letras, sin cifras de Socios, los agentes
   solo leen) en producción el 2026-12-08 (`9492d35`).
2. **Hecho (en producción el 2026-12-08):** agentes de IA de D'CASA, solo la capa de agentes (ver «Estado»).
3. **Historial del sistema viejo en la ficha (en producción el 2026-12-08; falta cargar las 32 tandas, sin clave por
   ahora):**
   campo en la ficha, Caleb lo ve como dato, `ver_cliente` lo
   muestra y la herramienta `importar_historial` (Gerencia) lo carga. Armado fuera del repositorio: 1,264 clientas con algo
   útil (sin la base de la dueña sin respuesta ni los que no son clientas).
4. **Hecho (en producción el 2026-12-08, `b7c0a94`): el pedido del jefe (2026-12-04) con lo decidido el 2026-12-08**
   (ver «Estado»). Queda de ese pedido:
   - **1.10 Limpieza de duplicados** (S00018, S00020, S00024, S00026 + borrador #15, S00022/S00025): **primero se muestra
     el plan** y no se toca nada contable sin el «sí».
   - **De la contadora:** si el envío lleva ITBMS, si va bien como dinero cobrado para otro (pasivo) y el número de
     cuenta; con eso se ponen los ajustes del envío y del pago al motorizado.
   - **S00050** (prueba) se cancela y **S00046** se factura con su pago: los hace una persona en el panel o con «Pago
     correcto».
   - **3.11 y 3.12 en producción:** el informe (solo lectura) dice que el recordatorio está a 15 minutos (el 2026-12-02
     se dijo 75), que los diarios Tafi y Crediviva siguen en $0, que hay 8 categorías de muebles vacías y el producto
     `[DCASA-FLETE]`, y que el conocimiento está limpio. **Nada se cambia sin el «sí» del dueño** (lo contable, con la
     contadora).
   - **Preguntas abiertas para el dueño (2026-12-08):** recordatorio 15 o 75 minutos; si el pago con tarjeta en el portal
     confirma solo la venta o pasa por el equipo; el monto de la agencia vive en dos lugares (conocimiento y *Ajustes de
     Juan*); ¿también Uno Express? (hoy solo Ferguson); el mensaje que quizás salió pasa a una persona; la cotización sin
     envío ni lugar se cancela sin último aviso; `cambiar_fecha_de_pago` sin confirmación; transferencia sin lugar: datos
     sin total; aviso al momento de las preguntas encendido de fábrica; el producto sin publicar sigue pasando a una
     persona; las fallas técnicas entran a la lista; la auditoría de `buscar_conversaciones` guarda el nombre buscado;
     un saludo puede quedar anotado como pregunta; el contacto con nombre de mueblería; plantillas de Sofía y frases de
     la calculadora a «usted»; si se usa el chat de la web (allí sigue «¿se lo sumo?»). (El 7 % de ITBMS de
     `crear_producto` ya no va: sigue el interruptor del negocio desde el 2026-12-17, rama `ayudante/productos-videos`.)
   - **Píxel de Meta:** la parte de la política está publicada desde el 2026-12-09 (`a673fe2`); lo que falta lo hace el
     dueño (token como secreto y redespliegue, dominio, número del píxel, evento de prueba, interruptores; ver
     «Estado»). Los otros puntos de programación de [META_EVENTOS.md](META_EVENTOS.md) esperan su «sí».
   - **Comprobar en producción** que la dirección del sitio (`web.base.url`) sea https: si no, el enlace de la tarjeta
     no sale (el Worker no deja salir uno http).
   - **Lote B:** los **botones de Telegram** y **productos y envíos por separado** están **en producción desde el
     2026-12-10 01:22 UTC (`f5b9d1e`)** (ver «Estado»). Faltan las notas de voz del equipo y los gastos. **Lote C** (el
     seguimiento que propone Sofía, automático y con interruptor): por programar, con su MCP.
5. **Lo que falta del lado del dueño:** reiniciar el puente (*Conexiones › Reiniciar*, sin QR), pegar el enlace de
   Yappy en *Ajustes de Juan › Enlace de pago*, escribir los *Datos para transferencia* (el campo ya existe), poner el
   Yappy Comercial de los documentos y apagar las respuestas automáticas de WhatsApp Business.

6. **La IA de Caleb con Muse Ember (2026-12-14, en la rama, SIN desplegar):** antes del **16 de diciembre de 2026 a las
   8 a. m. hora del Pacífico** (Meta apaga los «contributor») hay que desplegar Odoo y Juan. Después, el dueño: revisar
   en *Ajustes de Juan* que el respaldo diga «Meta: Muse Ember 1.1 en los dos» (Odoo lo llena solo al actualizar si el
   respaldo era Meta), cargar el precio de Ember en los precios del respaldo (de la página oficial, nunca de memoria) y
   cambiar cualquier modelo «contributor» que quede (Juan o `BRIAN_MODELO` / *Ajustes › Brian*, a `muse-spark-1.3`). La
   política de privacidad todavía nombra a Muse Spark y al modelo que entrena con las conversaciones: cambiar ese texto
   necesita el «sí» del dueño.

### Lo demás pendiente

- **Recordatorio para quien paga por transferencia (pregunta para el dueño, 2026-12-04):** hoy no se le manda (el
  recordatorio decidido el 2026-12-02 es uno, con el enlace de Yappy, y una transferencia tarda más). Si el dueño quiere uno
  para la transferencia, hay que decidir el texto y a los cuántos minutos.

- **Factura electrónica de la DGI (averiguado el 2026-11-24, con fuentes):**
  - El **Facturador Gratuito no se puede conectar**: la DGI dice que «no permite integración con otros sistemas»
    (https://dgi.mef.gob.pa/_7FacturaElectronica/f-Gratuito). Para emitir desde Odoo hace falta un **PAC**.
  - Desde el 2026-01-01 el Gratuito solo vale hasta **B/.36,000 al año y 100 documentos al mes** (Resolución 201-6299).
    Si Baby Caleb pasa de eso, el PAC es obligatorio: lo confirma la contadora.
  - PAC con API y que mandan el correo a la clienta: **Hypernova Labs** (módulo para Odoo 19, Community, $95),
    **efacturapty / Ideati** (API pública; $40, $60 o $119 al año por 50, 100 o 200 facturas al mes) y **Factura
    Fácil** (API pública con pruebas). Lista oficial de los 18 PAC: https://dgi.mef.gob.pa/_7FacturaElectronica/Proveedorespac
  - `addons/dcasa_fe_pa` (de D'CASA, no instalado) ya arma el XML y el CUFE y tiene la cola, la contingencia y la
    anulación, pero **no tiene conector con ningún PAC real**, no firma, `xsd/` está vacía, arrastra combos de D'CASA y
    no retiene el correo hasta la autorización (la clienta recibiría la factura sin CUFE ni QR). Elegido el PAC: o su
    conector, o un conector para `dcasa_fe_pa`.
  - Lo del dueño: la firma electrónica del Registro Público (B/.50), el contrato y las credenciales del PAC (como
    secretos), la Declaración Jurada rectificativa en e-Tax 2.0 y la confirmación de la afiliación. Mientras tanto,
    sigue con el Gratuito (en el cambio se usan los dos hasta 90 días, Resolución 201-9775).

- **Marca Baby Caleb (2026-11-19), lo que decide el dueño:**
  - **Textos de garantía, cambios y términos del comprobante:** desde el 2026-11-24 son los de Baby Caleb, armados con
    sus respuestas y aprobados por él. Se cambian en *Ajustes › Empresas › Documentos*.
  - **La banda de Socios de la portada** dice «Suma puntos y gana invitando». Desde el 2026-11-24 **no sale** mientras
    las cifras de `puntos.json` estén en PENDIENTE (`website._dcasa_socios_con_cifras`); vuelve sola cuando las haya.
  - **Lo técnico que todavía dice «D'CASA»:** los nombres de los módulos en *Aplicaciones* y los de las plantillas. No
    se ven en la tienda ni en las pantallas de trabajo.
- **Decisiones de diseño tomadas el 2026-11-19 al llevar la marca** (las revisa el dueño en staging):
  - Con productos elegidos para el carrusel de la portada, las fotos van dentro del marco redondeado del hero, sin velo.
  - Socios va en una tarjeta crema con la foto de las cajas Nateen, para no juntar tres bandas verdes.
  - Los antetítulos van sin número («03 /»), porque el orden de las secciones es otro.
  - Los testimonios van de dos en dos.
  - En la ficha del producto, WhatsApp sigue siendo el botón principal y «Agregar al carrito» va de contorno.
  - En los PDF el papel queda blanco, porque se imprimen.
- **Fotos del dueño (2026-11-24):** Velvee (P, M y G), Dany Baby y Fular Moon ya tienen las suyas en el catálogo. Las
  subió a «up media» de la rama `main` (la de D'CASA): el robot de D'CASA movió las de Velvee P y G a `descartado/` y las
  de Velvee M quedaron en la raíz. No se perdió ninguna; se tomaron de ahí. **Para la próxima:** subirlas igual; se
  recogen de `main`.
- **Lo que dicen las fotos y conviene confirmar:** cada paquete de Velvee trae 50 (P), 44 (M) y 42 (G) pañales, y la
  lista del dueño dice 150, 132 y 126: ¿se vende el bulto de 3 paquetes? Si es así, la ficha debería decirlo. La caja
  de Dany Baby dice «6 PCS» de 100: confirma la lista (6 paquetes de 100) y no la web (12 de 50).
- **Water wipes Nateen:** el dueño confirmó (2026-11-24) que se sigue vendiendo, aunque la web vieja lo marque «descatalogado»: queda publicado.
- Datos de la empresa: RUC y DV (los escribe el dueño en *Ajustes › Empresas*), web y lema de los documentos. La razón
  social ya es «Baby Caleb Panamá» y no hay dirección (vende en línea).
- **Promoción de Dany Baby (programada el 2026-11-24, en staging desde el 2026-11-25):** lo que queda para el dueño: (1) una venta ya **confirmada** a la que le cambian la cantidad no se acomoda sola (3 cajas quedan a $20.00 cada una): se revisa a mano o se cambia antes de confirmar; (2) si quiere que la promoción **sí** se sume a una campaña del sitio, hoy no se suma (gana la más barata); (3) el texto de la ficha dice «Promoción: 2 cajas por $35.00. Va por pares: una caja suelta va a su precio normal.»: si quiere otras palabras, se cambian en el código (no hay cifras en él).
- **Cifras de Socios y del programa de vendedores de Baby Caleb**: `addons/dcasa_socios/data/puntos.json` (versión 6)
  está todo en `null` y el catálogo de premios vacío (hecho el 2026-11-18). Qué cifra enciende qué parte:
  `docs/SOCIOS.md` › «Cambiar las reglas». Mientras tanto no se acredita ni se canjea nada y las ventas van igual.
- Textos con la marca «Socios D'CASA» / «D'CASA» que siguen en la web del programa (títulos de `/socios`, la banda de
  Socios de la portada —sin cifras, pero con «Suma puntos y gana invitando»—, el producto «Premio del programa Socios
  D'CASA», los tipos de vendedor, la bienvenida por correo que dice «tus puntos»): se cambian con el trabajo de la web
  pública o de nombres configurables.
- **Ubicación exacta de la entrega (hecha el 2026-11-25, `dcasa_ubicacion`, detalle en `docs/UBICACION.md`; el plan
  para llevarla a D'CASA, `docs/UBICACION_PARA_DCASA.md`).** Con las ideas A–E del dueño (pedir el punto al comprar,
  «🚚 Sale hoy», «Avisar que llegué», quién recibe y otro teléfono, foto de la fachada) y dos auditorías independientes
  (seguridad y privacidad, dinero y datos, la clienta en el navegador) con sus arreglos. La línea de la política de
  privacidad ya está (el dueño dio su «sí»). Lo que queda del dueño:
  - **Las dos claves de Google** (lo más urgente: sin ellas no hay mapa para afinar el pin; el GPS del teléfono, la
    búsqueda de barriadas y la dirección escrita sí funcionan): Maps JavaScript, restringida a los dominios del sitio,
    como `GOOGLE_MAPS_CLAVE_NAVEGADOR`, y Geocoding, solo para el servidor, como `GOOGLE_MAPS_CLAVE_SERVIDOR`. Se pegan
    en Cloudflare › `sistemabk` (y `sistemabk-staging`) › Settings › Variables and Secrets, nunca en el chat. En Google
    Cloud, una cuota diaria y una alerta de presupuesto.
  - **La tabla de lugares y la tarifa de envíos** (Envíos › Tarifa › «Cargar lugares y tarifa desde el archivo», y
    «Aprobar la tarifa»; `docs/ENVIOS.md`): sin ella, el mapa no sabe la barriada ni el precio y todo envío sale «se lo
    confirmamos». No está en el repositorio (es público): la sube Gerencia.
  - **Una plantilla aprobada de Meta** (opcional) para que el asistente pueda escribir por WhatsApp oficial pasadas las
    24 horas; hoy, fuera de la ventana, la vendedora lo manda por WhatsApp con un toque.
  - **Lo que dice la web de los pañales «100 % fibras de bambú»** y los textos de las certificaciones («según el
    fabricante») para el conocimiento de Juan: se cargan cuando el dueño los confirme.
- **RECORDARLE AL DUEÑO, EL DÍA DEL DOMINIO, TODO LO DEL CORREO** (lo pidió el 2026-11-25): Resend con `babycaleb.com`
  verificado (registros DNS en Cloudflare; ya hay un `_dmarc`: no agregar otro), la clave de solo envío como secreto
  `RESEND_API_KEY` del Worker `sistemabk`, Email Routing de `clientes@babycaleb.com` a su Gmail, Gmail «Enviar como»
  `clientes@` (servidor `smtp.resend.com`, puerto 465, usuario `resend`, otra clave de Resend) y, en Odoo › Ajustes ›
  Correo a clientes, «Enviar correo de prueba» y encender «Enviar correos a clientes». El correo es el mismo de D'CASA
  (sale de `ventas@babycaleb.com`, las respuestas llegan a `clientes@babycaleb.com`); pasos en `docs/CORREO.md` §2-§6.
  Pendiente su respuesta: ¿el comprobante se emite solo al pagar en línea (Yappy/tarjeta)?
- **RECORDARLE AL DUEÑO, PASO A PASO, EL DÍA DEL DOMINIO** (lo pidió el 2026-11-18): quitar `babycaleb.com` y
  `www.babycaleb.com/*` de `Baby-caleb/wrangler.jsonc`, porque esa web se despliega sola en cada push a su `main` y se
  volvería a llevar el dominio. Pasos en `docs/DOMINIO.md` (Fase B, paso 2); candado en
  `edge/test/dominio-babycaleb.test.ts`.
- **Cobros en línea del sistema nuevo:** el código ya está (apagado). **El dueño decidió (2026-11-24) usar las mismas
  cuentas de Tilopay y Yappy que cobran hoy en `babycaleb.com`.** Con eso:
  - **Se encienden el día del dominio**, cuando `babycaleb.com` ya apunte a `sistemabk`; hasta entonces cobra la web
    vieja. El botón de Yappy está registrado para `babycaleb.com` (`YAPPY_DOMINIO` letra por letra): desde la dirección
    `workers.dev` Yappy no lo aceptaría.
  - **Nunca poner la cuenta de Tilopay en «Modo Prueba»** mientras la web vieja venda: el interruptor es de toda la
    cuenta (TILOPAY.md, b'). Por eso staging (fijado en `prueba`) no se prueba con esta cuenta: la prueba es un cobro
    real chico en producción, el día del dominio.
  - **La clave secreta de Yappy se muestra una sola vez.** Si el dueño no la tiene guardada, generar otra rompe el
    cobro de la web vieja hasta cambiarla allá también: mejor hacerlo el día del dominio.
  - **El aviso (webhook) de Tilopay no existe para estos pagos** (Soporte de Tilopay, 2026-11-24: para `processPayment`
    «todavía no está disponible»; solo para cobros recurrentes). No se registra nada: el pago se confirma cuando la
    clienta vuelve de Tilopay y, si cierra la ventana, la tarea programada lo pregunta sola (lo reciente, cada 8
    minutos). La pantalla «Gestión de URLs» del panel de Tilopay no es para esto (TILOPAY.md, d3').
  - Las claves se pegan en Cloudflare › `sistemabk` › Settings › Variables and Secrets (nombres en TILOPAY.md y
    YAPPY.md), nunca en el chat ni en GitHub.
- **WhatsApp por QR (`puente-wa`), blindado el 2026-11-24 tras la caída del CRM** (detalle en `docs/JUAN_PUENTE.md`,
  §F y §G): vigilante paciente, limpieza automática de pre-keys con respaldo, avisos por Telegram y memoria y CPU en
  `/api/estado`. Sigue **sin desplegar**. **El dueño confirmó las tres (2026-11-24, «sí a las tres, déjalo así»):**
  (1) contestar solo los mensajes atrasados de 15 minutos o menos y avisar del resto; (2) el aviso «no entran
  mensajes» tras 60 minutos, de lunes a sábado de 9:00 a 18:00; (3) seguir en la caja `lite` (≈ $2 al mes) y pasar a
  `basic` (≈ $7,30) solo si el estado lo pide. La recomendación: la API oficial de Meta como canal principal y el QR de
  respaldo.
- **Envíos: cinco detalles menores que dejó la revisión del 2026-12-02** (el arreglo de envíos se subió igual: no
  cobra de más, de menos ni dos veces). Para un próximo arreglo, cada uno con su prueba:
  1. Un punto sin precio deja en $0 «por cotizar» una línea de envío que ya tenía precio, y la promesa se pierde sin
     nota (`addons/dcasa_ubicacion/models/delivery.py`, cerca de la línea 252).
  2. La promesa guardada gana a una promoción mejor que aparezca hoy (el mismo archivo, cerca de la línea 208).
  3. En la tienda web (`/shop/checkout`, `/shop/payment` y el recálculo del carrito,
     `addons/dcasa_ubicacion/controllers/checkout.py`) la promesa todavía se pierde; el arreglo cubrió el panel.
  4. `_dcasa_ubic_lugar_al_dia` cambia el lugar mientras calcula el precio y deja zona, barriada y distrito viejos.
     Si se archiva un lugar, ahora toma el lugar activo más cercano dentro de 3 km.
  5. El tiempo máximo de Google `(1.5, 2.5)` es por conexión y por lectura, no del total; la búsqueda del nombre (DNS)
     no tiene límite.
  Pruebas que faltan: promesa vencida, promesa contra promoción mejor, punto sin precio sobre una línea con precio, el
  camino de la tienda web y la escritura dentro de una lectura.
- **La política de privacidad todavía nombra a «Juan» y a «Andrés»** (`website_dcasa/views/legal_templates.xml`,
  `dcasa_brian_tienda/views/templates.xml`), que para la clienta ahora son «Caleb». Es texto legal que aprueban el dueño
  (y el abogado): se cambia cuando lo diga. Lo mismo el trato de Camila (de tú) y los textos fijos del chat de la web
  que no son el saludo (botones y avisos, varios de tú).
- **Duración de cada foto del carrusel de la portada:** 3 s de fábrica (vino de un pedido de la dueña de D'CASA); se
  cambia desde el panel.
- Qué herramientas se quitan para bajar costos (el dueño no quiere el sistema dormido, 2026-11-19). La lista para
  marcar está en [HERRAMIENTAS_BABY_CALEB.md](HERRAMIENTAS_BABY_CALEB.md). El dueño ya dijo que quitará las llamadas y
  videollamadas y las notificaciones de fábrica: son parte de `mail`, así que se esconden, no se desinstalan. Lo que más pesa es la
  memoria **reservada** de la caja: se paga se use o no. La CPU se paga solo por uso. Quitar herramientas baja la cuenta
  sobre todo si permite una caja más chica. Cajas posibles para producción, 24/7, con los precios de Cloudflare del
  2026-11-19 (cálculo nuestro, sin contar la CPU):
  - `basic` (¼ vCPU, 1 GiB) ≈ $7,3. D'CASA la encontró justa y lenta. Staging ya corre ahí con todo, así que se puede medir.
  - Personalizada (1 vCPU, 3 GiB) ≈ $21,2. Es la mínima que permite la política `default`: ≥ 1 vCPU y ≥ 3 GiB por vCPU.
    Es más rápida que `standard-1`.
  - `standard-1` (½ vCPU, 4 GiB) ≈ $27,8. Es la de D'CASA.

  El mejor momento para quitar herramientas es antes de instalar producción: en una base nueva simplemente no se
  instalan (`ODOO_MODULES` en `docker/entrypoint.sh`, cuidando las dependencias y las pruebas).
- Nombres configurables de los asistentes (Juan, Brian, Sofía, Camila, Andrés).
- `CLAUDE.md`, `docs/LEEME_PRIMERO.md` (bitácora), `docs/PRIORIDADES.md`, `docs/historico/` y `docs/gerencia/` siguen siendo
  los de D'CASA: se reescriben para Baby Caleb cuando el dueño lo pida (`docs/REPLICAR.md` §4.3).
- El botón «Volver a una versión estable» ya tiene la primera versión propia, la Estable 1 (`docs/VERSIONES_ESTABLES.md`).
  Falta ensayarla en staging.
