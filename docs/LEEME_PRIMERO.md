# Léeme primero (para quien retome el trabajo)

Este archivo existe para que, cuando una sesión de trabajo se reinicie y el contexto se pierda, quien siga (una persona o
Claude) entienda **en cinco minutos** cómo se trabaja aquí, qué está hecho y qué sigue, sin empezar de cero ni preguntarle
a la dueña lo que ya se contestó. `CLAUDE.md` apunta aquí.

> **Regla de oro de este archivo:** al terminar cada sesión se agrega una entrada arriba de la
> [Bitácora](#bitácora-de-sesiones) (qué entró, qué quedó en staging, qué sigue) y se actualiza
> [PRIORIDADES.md](PRIORIDADES.md). Si no se anota, la próxima sesión no lo sabe.

## 1. Con quién se trabaja y cómo hablarle

- La dueña **no es técnica**. Se le habla en español sencillo y corto, de tú, sin jerga ni siglas sin explicar; se usa
  a cada persona se le trata como la persona misma diga; si no lo dijo, en neutro («la persona», «quien»), sin adivinar por el
  nombre. Primero el resultado, después el detalle.
- Lo que pide un **jefe** (el dueño de la empresa) llega a través de ella: se trata como pedido de la dueña, y se le
  responde a ella con lo que pueda reenviarle.
- **Corrección (2026-10-26):** el responsable del negocio es **hombre**; en este repositorio «la dueña» es solo el nombre
  de siempre para quien trabaja con Claude. En todo lo que se imprime o se firma (actas, cartas, papeles para los jefes)
  nunca «dueña» ni «dueño»: un cargo neutral y profesional («Gerencia general», «CEO», o «Aprobado por» con una línea de
  Cargo para que cada uno escriba el suyo). Al hablarle, en neutro si no lo dijo.
- **Nunca se pide un secreto por el chat** (claves, tokens, contraseñas). Se le dice *dónde* ponerlo (secreto de
  Cloudflare o de GitHub) y se confirma que quedó cargado sin ver su valor.
- **Los datos de personas** (nombres, correos, celulares, cédulas, facturas de clientes) viven solo en Odoo: ni en el
  repositorio, ni en documentos, ni en pruebas. Tampoco se guarda en GitHub un PDF de una entrega o factura real.
- **Seguridad y menos fallas antes que velocidad** (dicho por la dueña el 2026-10-16): no importa esperar las pruebas; importa no tener fallas ni huecos. Nunca recortar pruebas para ir más rápido.
- **Criterio contable:** cuando una cifra puede mostrarse de varias formas (con o sin ITBMS, etc.), se decide por mejor práctica contable y se explica en la etiqueta; la preferencia de la persona no manda sobre eso. Regla vigente: ventas, costo y ganancia sin ITBMS; el dinero que se mueve (por cobrar, cobrado, caja) con ITBMS.
- **Contactos:** la limpieza de duplicados es de **clientes y proveedores**; las fichas de usuarios y empleados del sistema se respetan.
- Si una respuesta le va a servir a otra persona (el jefe, la contadora), se entrega como documento en Claude Docs, no
  solo en el chat.

## 2. Autorizaciones (lo que se puede y no se puede hacer solo)

| Acción | ¿Hace falta su «sí»? |
|---|---|
| Programar, probar y subir a la rama de trabajo | No (autorizado de forma permanente) |
| Desplegar a **staging** | **Antes, capturas a la dueña y su visto bueno** (regla del 2026-10-17: capturas → su filtro → pruebas → staging → producción). Capturas con datos de prueba, en computadora y celular, revisadas antes de mandarlas |
| Crear el PR hacia `main` | Solo cuando lo pide o ya dijo «pásalo a producción» |
| Unir a `main` y desplegar a **producción** | Permiso general desde el 2026-10-17 («súbelo en cuanto vayas terminando») para lo que pasó pruebas y revisión. **Desde el 2026-11-13 sin esperar su visto bueno a las capturas** («no esperes mi aprobación para pasar a producción. Apruébalo y punto»): se le muestran igual, pero no se espera. La revisión adversarial no se salta |
| **Cambios de diseño** (cómo se ve el sitio, el pago o el panel: colores, tamaños, tipografía, botones, márgenes, pantallas nuevas o rediseñadas) | **Sí, y viéndolos antes (2026-11-20).** Gerencia dijo: «antes de cualquier cosa o cambio en el diseño me gustaría verlo antes». Se muestran capturas **antes/después** (computadora y celular, con datos de prueba) y **no se sube a producción hasta su «sí» a lo que vio**. Esto **tiene prioridad** sobre «no esperes mi aprobación» (2026-11-13), que sigue valiendo para lo que no cambia cómo se ve (lógica, permisos, rendimiento) |
| Borrar datos, ramas, respaldos, secretos | Sí, y mirando primero qué se borra |
| Cifras de dinero, puntos, comisiones, impuestos | Nunca se inventan (ver `CLAUDE.md`: `puntos.json`, reglas de marca) |

## 3. Cómo se llega a producción (receta)

La receta completa, la que se usó en los despliegues 31 a 47, está en un solo lugar:
**[DESPLIEGUE.md › La receta de producción](DESPLIEGUE.md#la-receta-de-producción)**. En corto:

1. Cambio en la rama de trabajo con su prueba; en local, `scripts/test.sh <módulos>` (PostgreSQL local; si se cayó:
   `pg_ctlcluster 16 main start` y esperar la recuperación), `ruff check addons` y, si tocó un Worker, `npm test && npm run
   typecheck` en su carpeta.
2. **CI/CD** a mano en la rama con `desplegar_en = staging`: todas las pruebas y, si pasan, staging (unos **45 minutos**:
   ~25 de pruebas de Odoo y ~20 del despliegue a staging, CI #260 del 2026-11-05).
3. Con staging sano y el «sí» de la dueña: PR con `[skip ci]` en el título, *squash* con `expectedHeadSha` = el commit
   probado, y comprobar que el árbol de `main` es el del commit probado.
4. **Desplegar** desde `main` a `production` con el `imagen_digest` y el `app_version` probados: **`app_version` es el
   SHA de 40 de la rama que construyó el CI, nunca el del *squash*** (se repitió en Desplegar 55), y
   `respaldo_previo = true`: unos **15 minutos**, contando los 600 s de vigilancia del final (`esperar_salud.sh`).
5. Mirar `/dcasa/salud`, avisarle a la dueña qué cambió para ella (sin tecnicismos), cancelar el CI que abrió el PR y
   traer `main` a la rama con `git merge -s ours origin/main`. **Desplegar Juan** solo si cambió `juan/`.

## 4. Trampas ya conocidas (no volver a tropezar)

- **«Sano» no es «Odoo contesta» (incidente 1 del 2026-10-16, en CONTEXTO_AGENTICO).** El arranque decidía actualizar la base solo
  por la variable `APP_VERSION`, que puede llegar atrasada, y el despliegue daba por sano cualquier 200: producción
  quedó con el código nuevo sobre la base vieja (o con la imagen vieja) y el Inicio y otras pantallas fallaron. Ahora
  la imagen sabe su commit y la huella de su código, actualiza la base si no coinciden y el despliegue exige
  `version` y `base_al_dia` (ver `docs/DESPLIEGUE.md`). Después de cada despliegue igual se abre el Inicio.
- **`app_version` tiene que tener imagen en el registro.** El despliegue usa la etiqueta `dcasa-odoo:<app_version>`,
  que solo existe para los commits que construyó el CI (el de la rama, no el del *squash* en `main`). Con otro SHA
  falla con `IMAGE_REGISTRY_DOESNT_CONTAIN_IMAGE`, y aun así el Worker nuevo ya quedó activo (Cloudflare activa el
  Worker antes que la imagen).
- **Nunca inventar un SHA** (ni "completar" uno corto): se lee del PR o del run. Ya falló un merge por eso.
- `rerun_failed_jobs` da 403 mientras el run sigue en curso: esperar a que termine. Una prueba que falló en CI no se
  "pausa": se espera o se cancela el run y se corrige.
- Los botones de la cabecera de una lista llaman al método con la lista de ids (vacía si no hay selección): un método
  `@api.model` fallaría. Hay un test guardián en `dcasa_base/tests/test_superficie_rpc.py`.
- PyPDF2 reescribe los textos de un PDF fusionado con escapes octales; las pruebas de PDF usan `textos()` que los
  decodifica (`dcasa_invoice/tests/test_paquete.py`).
- Las variables del Worker (`VARIABLES_DEL_CONTENEDOR`) llegan al contenedor al arrancar: un cambio en el panel de
  Cloudflare se aplica al reiniciar o en el siguiente despliegue. Los IDs (p. ej. `BRIAN_TELEGRAM_CHATS`) son variables
  normales, no secretos.
- Las pruebas de Odoo tardan ~25 minutos en CI y el ciclo completo con staging ~45; un fallo cuesta un ciclo entero.
  Antes de subir, correr en local los módulos que se tocaron.
- El CLI `gh` existe en esta máquina y sirve para **leer** (runs, tiempos de cada job, issues). Lo que **escribe** en
  GitHub (PR, unir, lanzar flujos, comentar) va por las herramientas `mcp__github__*`.
- Cada función nueva de la plataforma debe poder usarla Brian (`docs/BRIAN.md`); el PR lo pregunta.
- **El `<body>` del panel es una rejilla (barra lateral + contenido).** Lo que Odoo o una librería cuelgan del
  `<body>` para medir cae en la columna de la barra (68 px) y mide mal: así se cortaban las fechas de todas las listas
  (2026-11-11). `barra_lateral.scss` hace que lo que no es de la rejilla ocupe el ancho entero; no quitar esa regla.
- **Dos campos calculados con el MISMO método se protegen juntos al guardar (2026-12-14).** Si se guarda uno, Odoo
  tampoco recalcula el otro: guardar «proveedor + un modelo» dejaba el otro modelo vacío o del proveedor viejo. Un campo
  guardado y editable que se calcula de otro (p. ej. los modelos de la IA en *Ajustes de Juan*) lleva su propio método.
  Y antes de un `UPDATE` a mano en una prueba, `flush_recordset()`: `invalidate_recordset()` escribe lo pendiente encima.
- **Meta y el razonamiento (2026-12-14):** Muse Ember sin `reasoning_effort` razona al máximo y el razonamiento cuenta
  dentro de `max_completion_tokens`; con un tope chico la respuesta llega vacía. El Worker de Juan siempre manda el
  esfuerzo y un piso de salida (`juan/src/motor/proveedores.ts`); Brian todavía no lo manda: no pasarlo a Ember sin eso.

## 5. Dónde está cada cosa

| Quiero saber… | Voy a… |
|---|---|
| Qué falló antes, por qué y cómo se arregló (incidentes, despliegues, CI, trampas) | [CONTEXTO_AGENTICO.md](CONTEXTO_AGENTICO.md) |
| A qué versión segura volver si algo se rompe, y cómo | [VERSIONES_ESTABLES.md](VERSIONES_ESTABLES.md) |
| Qué se pidió y en qué orden se hace | [PRIORIDADES.md](PRIORIDADES.md) |
| Cómo está todo hoy y qué le toca decidir o hacer a la dueña | [PRIORIDADES.md](PRIORIDADES.md) (estado del día y «Lo que falta de la dueña») |
| Trabajo de desarrollo abierto | Los issues del repositorio (`mcp__github__list_issues`) |
| Cómo se despliega y se vuelve atrás | [DESPLIEGUE.md](DESPLIEGUE.md) (la receta) y [OPERACION.md](OPERACION.md) |
| Juan: cómo funciona, la bandeja y los canales | [JUAN.md](JUAN.md) · [JUAN_ODOO.md](JUAN_ODOO.md) · [JUAN_CANALES.md](JUAN_CANALES.md) |
| Qué ve cada rol | [PERMISOS.md](PERMISOS.md) |
| Cómo hablar con Brian y qué puede hacer | [BRIAN.md](BRIAN.md) |
| Todo lo demás | [README.md](README.md) (índice de `docs/`) |

## Bitácora de sesiones

> Más reciente arriba. Cada entrada: fecha, qué quedó en producción (con el commit), qué quedó solo en staging, qué
> sigue. Se guardan las diez más recientes; las viejas se resumen en una línea abajo y su texto completo pasa a
> [historico/BITACORA_ANTERIOR.md](historico/BITACORA_ANTERIOR.md).

### 2027-01-02 (mediodía): el enlace de la cotización: recuadro del envío, recordatorio y aviso. SIN publicar

- **Qué pidió el dueño:** tres arreglos del enlace en la rama, sin publicar, y después staging; publicar solo con su sí,
  ese día después de las 6 p. m., con respaldo. El enlace fijo de Yappy NO se vacía todavía (queda de respaldo).
- **El recuadro del envío** (`dcasa_compra`): cuando la clienta dice en la página a dónde va y el envío ya no es el que
  se le dijo, ve «Envío antes», «Envío ahora» y «Total nuevo». Si **sube**, no paga hasta tocar «Acepto el total de $…»
  (lo exige el servidor: `aceptar` entra en `_dcasa_compra_faltan`, así que ni la página, ni la del pedido, ni un pago
  que nazca por fuera pasan). Si **baja**, solo se le avisa. Si no cambia, no sale nada. El envío «que se le dijo» es el
  que tenía el pedido cuando el asistente le dio el total con su enlace (`_dcasa_compra_decir_envio`); si el enlace lo
  mandó una persona, el que tenía justo antes de que ella cambiara su entrega. El equipo ve en el chat «La clienta
  aceptó el total nuevo…».
- **El recordatorio de pago**: con el enlace único sale igual aunque el total haya cambiado, con el total de hoy. Con el
  enlace fijo de Yappy sigue sin salir (ahí la clienta escribe el monto a mano).
- **El aviso** «Si su casa queda más lejos o más cerca, el envío se ajusta ahí mismo y usted ve el total final antes de
  pagar» va dentro de la frase que arma Odoo con el enlace, solo si el envío puede cambiar: no por agencia, ni con el
  precio que puso una persona, ni con la casa ya confirmada. Caleb (`juan/`) lo deja una sola vez si el modelo además lo
  dice con sus palabras.
- **De paso:** con una casa sin tarifa (fuera de la calculadora) la página ya no enseña como suyo el envío de otro lugar:
  dice «Envío: Por confirmar» y «Total sin el envío».
- **Comprobado con pruebas gratis** (`test_recuadro_envio.py` y el navegador de verdad): fuera de la tabla, sin tarifa o
  en un lugar vetado no se puede pagar; con el pago empezado o hecho, ni la página ni el mapa cambian la ubicación ni el
  total. Las capturas del celular quedaron en el repositorio privado.
- **Las notas de la tienda** no se tocaron en vivo: su texto final está en el repositorio privado y se ponen al publicar
  (además: apagar la n.º 38 y cambiar solo el final de la n.º 24).
- **Qué sigue:** staging con el CI/CD de la rama; con el sí del dueño, producción (Odoo y Caleb juntos) y las notas.

### 2027-01-02 (madrugada siguiente): ronda 3 de Caleb: tallas, precio, Yappy, correo y trato. 42 y 43 de 49. SIN publicar

- **Qué pidió el dueño:** una ronda corta, con tope de $4, en este orden: tallas (nada de «es ideal» sin el peso ni de
  comparar con otra marca sin dato), precio (contestar solo lo preguntado; combo contra suelto), Yappy (que el código
  impida decir que el pago va al número del chat), el correo de la factura solo para la factura, y no ofrecer
  transferencia, no decir «promoción especial hoy» y tratar de usted. Al final, dos vueltas completas. Gasto **$3.22**.
  Nada publicado y nada tocado en vivo.
- **Notas** (detalle en [EXAMEN_CALEB.md](EXAMEN_CALEB.md)): **42 y 43 de 49**, contra 36 y 38 de la ronda 2, 30 de 48 y
  22 de 48 de partida. Reglas de la tienda: 6 de 6 en las dos. Chats del equipo: 4 de 4 en las dos, sin texto interno.
- **Qué quedó en la rama** (`claude/funny-tesla-yfvilw`): notas del turno para la talla y para la pregunta, candados
  nuevos en `juan/src/dcasa/candados.ts` (transferencia, urgencia sin fecha, pago al número del chat, pago al recibir,
  otra marca, trato de usted), «¿persona o robot?» sin pasar a vendedora, y en Odoo el correo que ya no suscribe
  (`addons/dcasa_camila/models/juan_permiso.py`, con la Guía al día).
- **Después de las dos vueltas** se arreglaron siete cosas que ellas mostraron y se midieron solo en sus casos (tabla en
  EXAMEN_CALEB.md): la doble presentación, «la XL le sirve» sin peso, Santiago sin los $2.50, «paga cuando reciba»,
  «son 1,120 en total» y dos seguimientos que se descartaban. **No se corrieron otras dos vueltas con esos arreglos.**
- **Vuelta con el código final (pedida después): 43 de 49**, $0.68; gasto de la ronda $3.90. El código no se tocó
  después. Falló un seguimiento bueno que la revisión descartó por «para su bebé» (causa probada, arreglo propuesto y sin
  hacer), «no sé si comprar ya», un «gracias» tras la entrega, las 18 lb, «no llega a 45 lb» y un doble saludo.
- **Después, con el sí del dueño:** el seguimiento arreglado sin gastar (la talla de su pedido cuenta como pedida; tres
  pruebas y el borrador del examen repetido en ensayo). Y una corrección: la nota «Cuánto dura una caja» contradecía una
  nota que la tienda ya tiene («de 20 a 25 días»); la propuesta corregida cambia esa nota y no está medida.
- **Sigue fallando:** confirmar la M con las 18 lb en un chat del equipo (2 de 4), quedarse esperando tras un «S» (1 de
  4), un dato pegado con dos preguntas en «talla 7» (1 de 2) y frases del modelo económico que no suenan a la tienda.
- **Para publicar hace falta el «sí» del dueño**, y además: poner en vivo las notas de la tienda propuestas (objeciones y
  «Cuánto dura una caja»; están en el repositorio privado) y desplegar Odoo por el cambio del correo.
- **El mismo día, más tarde (sin publicar y sin cambiar código):** el dueño aprobó las notas de pago por adelantado y
  muestras, y pidió cambios en descuentos, formas de pago, cuánto dura una caja y factura: el texto final quedó en el
  repositorio privado. Se comprobó gratis el enlace de la cotización con un envío que pasa de $5 a $7: el total queda
  bien y el botón cobra el nuevo, pero la página no enseña el envío de antes ni pide aceptar; el recordatorio de pago no
  manda el total viejo, pero tampoco sale con el nuevo; el enlace fijo de Yappy solo lo da Odoo cuando el pedido no tiene
  cobro en línea. Lo que falta (medio día de Odoo) espera la decisión del dueño.
- **Lo aprendido** quedó en [CONTEXTO_AGENTICO.md](CONTEXTO_AGENTICO.md) («Ronda 3 de Caleb»).

### 2027-01-02 (noche): ronda 2 de Caleb: usar lo que la clienta ya dijo. 36 y 38 de 49. SIN publicar

- **Qué pidió el dueño:** que Caleb use lo que la clienta ya dijo, corregir «No sé de quién es este número», la razón
  verdadera del pago por adelantado (con su respuesta base), el antes y el después de las notas de objeciones, por qué
  bajaron los chats del equipo y dos vueltas completas. Tope $5; gasto $4.45. Nada publicado y nada tocado en vivo.
- **Notas** (detalle en [EXAMEN_CALEB.md](EXAMEN_CALEB.md)): 36 y 38 de 49 (35 y 37 de 48 con la cuenta de antes), contra
  22 de 48 de partida y 30 de 48 de la vuelta 2. Reglas de la tienda: 6 de 6 en las dos. Diez casos nuevos que no se
  usaron para arreglar: de 4 de 20 a 17 de 20.
- **Qué quedó en la rama:** la nota de la tienda junto al mensaje cuando la clienta escribe una etiqueta de dos o más
  palabras; chats del equipo sin saludo ni reabrir lo acordado; cuentas correctas que la guardia cortaba; «pago el día
  tal»; la talla que el producto no tiene; seguimientos que contestan la pregunta abierta; el tope de salida del modelo
  que razona (salía cortado) y la corrección que daba 400.
- **Depende del dueño:** las notas propuestas (pago por adelantado, muestras, descuentos, etiquetas de «Formas de pago»)
  están SOLO en la copia del examen. Su texto de antes y de después está en el repositorio privado
  (`propuestas/notas-de-objeciones-antes-y-despues.md`). Sin ponerlas en vivo, las objeciones no mejoran.
- **Ojo:** después de las dos vueltas se corrigió un fallo que ellas mostraron (Caleb le contestaba a la nota del
  sistema en dos chats del equipo: «Entendido. Estoy listo para continuar…»). Se midió solo en esos casos; no alcanzó
  el tope para repetir las vueltas completas con ese arreglo.
- **Pruebas:** Worker 3124 aprobadas y tipos limpios; Odoo, conocimiento y Guía, sin fallas; `ruff` limpio.
- **Qué sigue:** el sí del dueño para las notas y para publicar (producción, después de las 6:00 p. m.). Pendiente:
  tallas (frases que pega el código), precio (lista todo el catálogo), el aviso de «novedades» al guardar el correo
  (decisión del dueño) y decidir Haiku o Sonnet.

### 2027-01-02 (más tarde): la vuelta completa después de los cuatro cambios: 30 de 48. SIN publicar

- **Nota:** 30 de 48 (62 %) contra 22 de 48 (46 %) de partida. Detalle en [EXAMEN_CALEB.md](EXAMEN_CALEB.md). Costo $0.76;
  la etapa cerró en $5.01 (tope $5).
- **El dueño vio la nota antes de decidir publicar:** no se publica todavía.
- **Repositorio privado del examen:** ya tiene los archivos (copia sin datos de clientas, detalle y todas las salidas
  con su corrección). Su nombre termina en punto; por eso no aparecía.
- **Qué sigue** (orden del dueño): primero, que Caleb use lo que la clienta ya le dijo. Empieza por corregir que
  «No sé de quién es este número» se toma por duda de compra (efecto del cambio 2).

### 2027-01-02: los cuatro cambios de Caleb, medidos con el examen. En `claude/funny-tesla-yfvilw`, SIN publicar

- **Qué pidió el dueño:** cuatro cambios en su orden, uno a la vez, midiendo después de cada uno; si no mejora o daña
  otra cosa, se descarta. Tope de $5 de IA. Nada se publica sin su sí escrito.
- **Qué quedó** (detalle y tablas en [EXAMEN_CALEB.md](EXAMEN_CALEB.md)): 1) total y enlace en el mismo mensaje cuando
  ya dio producto, talla y lugar y quiere comprar (`fa079b4b`); 2) ante «le aviso» o «lo consulto», un paso concreto sin
  presión (`fd30b9ec`); 3) solo dos arreglos de cómo el código lee el peso (`2c1cd55c`): lo demás del cambio 3 se
  descartó porque dañaba los casos de reglas; 4) el seguimiento llega con el pedido de la clienta y nunca antes del día
  en que dijo que paga (`06b013a9`).
- **Medido:** seis casos del examen pasaron de fallar a aprobar las dos corridas. En 14 casos nuevos, nunca usados para
  arreglar: de 12 de 28 corridas aprobadas a 16 de 28. Ninguna regla de la tienda rota. Gasto: $4.25.
- **Pruebas:** Worker 3073 aprobadas. Odoo, `dcasa_conversaciones` y `dcasa_enlace_pago` enteros: 2321 pruebas; diez
  fallaron solo porque esa corrida no instaló Yappy ni Bodega, y repetidas con `dcasa_pago_yappy` y `dcasa_barras`
  pasan (26 de 26).
- **Qué sigue** (con el sí del dueño): la vuelta completa de los 49 para la nota nueva; después, lo que sigue fallando
  (no contesta con lo que ya sabe, frases pegadas en las tallas, la corrección de Sonnet que da 400) y decidir Haiku o
  Sonnet. El repositorio privado del examen sigue sin verse desde la sesión: las salidas están solo en la carpeta local.

### 2027-01-01: el examen de Caleb (49 casos), SIN tocar a Caleb y SIN publicar nada

- **Por qué:** el dueño pidió hallar por qué Caleb repite los mismos errores. La conclusión (dic. 2026): no es un
  error suelto, es la forma de trabajar: cada falla se tapaba con otra regla u otra revisión de código mirando un solo
  chat, y nada medía si el arreglo dañaba lo demás.
- **Qué quedó:** un examen fijo para medir antes y después de cada cambio: [EXAMEN_CALEB.md](EXAMEN_CALEB.md).
  49 casos (42 de chats reales, sin datos de clientas; 7 reglas de la tienda), con Odoo local, fecha fija y los
  seguimientos decididos por Odoo como en producción. Código en `juan/examen/`, guion `scripts/examen_caleb.sh`.
- **Estado:** el ensayo (IA de mentira) recorre los 49 casos sin errores. La nota de partida con la IA real espera la
  clave de la IA en el entorno. **No se cambió nada de Caleb** (`juan/src`) ni de Odoo, ni nada en vivo.
- **Orden acordado con el dueño para después** (un cambio a la vez, con nota antes y después; si no mejora, se quita):
  camino corto al pago, guardar el paso de la venta, seguimientos, quitar lo que corta y pega frases, instrucciones
  nuevas y modelo. Lo de precios, totales, enlaces, inventario, Darién, talla L de cierre y descuentos se queda siempre.
  Nada se publica sin su sí escrito.
- **Nota de partida (misma fecha, más tarde):** una vuelta igual que en vivo, corregida a mano: **22 de 48 (46 %)**,
  $0.68. Detalle, por modelo y lo que se vio, en [EXAMEN_CALEB.md](EXAMEN_CALEB.md) («Nota de partida»). Todo el
  gasto de IA del día: $1.21. Sigue esperando el sí del dueño para el primer cambio. **Nada de Caleb cambió.**

### 2026-12-31, 8:35 p. m.: el reinicio de Odoo NO salió a la primera

- La corrida 53056918587 cayó en «Tests de Odoo» (1 prueba de 9838, en sus dos tamaños) y no desplegó nada: la tienda siguió sana.
- Causa: `test_mermas_en_computadora_y_celular` usaba un usuario con hora de Panamá y el navegador de pruebas va en UTC.
  El último día del mes, después de las 7:00 p. m., el filtro «Este mes» esconde la merma recién hecha. Solo pasa en la
  prueba: en la tienda, navegador y usuario van en hora de Panamá. Arreglo: el usuario de la prueba va en UTC.
- Se vuelve a lanzar el mismo reinicio desde main, sin cambios en la tienda.

### 2026-12-31, 6:56 p. m.: SIN MÁS DESPLIEGUES por ahora (pedido de Juan)

- Después del reinicio de Odoo de esta noche (CI 53056918587) no se publica nada en Baby Caleb hasta que Juan lo diga: lleva ese trabajo aparte.

### 2026-12-31 (tarde): Yappy vencido y mensajes a medias. EN PRODUCCIÓN (PR #46), 6:50 p. m.

- **Desplegar Juan 53057774149** (main `773c9677`). Solo Caleb. **Vuelta atrás:** Desplegar Juan desde `be139443`.
- **Reinicio de Odoo por las claves de Factura Fácil:** CI 53056918587 desde `be139443`, mismo código de Odoo, pedido por Juan.
- **Mensajes a medias (chat 769):** un seguimiento salió cortado («…de la promo de toallitas Nateen»). Nadie miraba si la IA había terminado.
  Ahora un seguimiento a medias se pide otra vez y, si sigue igual, no sale; una respuesta que el proveedor corta por su tope llega hasta la
  última frase entera. No se comprobó por qué paró la IA: el registro de esa llamada no lo guarda.
- Cuando el pago con Yappy no se aprueba a tiempo, Odoo da el mismo enlace de la compra y el Worker lo cambiaba por «sin enlace». Ahora pasa.
  Juan lo pidió en un paquete aparte. Solo toca `juan/`: se publica con Desplegar Juan.

### 2026-12-31: enlaces de pago, el total con el envío y el aviso con sábados y feriados. EN PRODUCCIÓN (PR #45), 3:01 p. m.

- **Desplegar 53027611112** (2:44 a 2:59 p. m., con respaldo): `app_version` `f7756005dff810fa966de28fb3a40d9b1758cad3`, `imagen_digest`
  `sha256:525ceef08d9de5cd4b5e162006cda36fd0baa72f6567485f9c4b8b814f21210f`. Después, Desplegar Juan 53029518816 (main `be139443`). CI 53007235558
  y 53027298103 en verde.
- **Vuelta atrás:** `ceb1f6efbe31ce7c9a90e4b2a7ac013c9cb99f89` con `sha256:31a48a8cc04d8fa929242733178f1e67c9a412774d6b931fe154bdb54832e65f`;
  Caleb, desde `108a758a`.

- **Caleb** no da como «total» un monto sin el envío (chat 46) y «12:00 m. d.» ya no corta la frase. Causa y arreglo en `CONTEXTO_AGENTICO.md`.
- **El aviso antes de pagar** respeta sábados, domingos y los «Días sin envíos» de Ajustes de Juan. De fábrica solo trae el 01/01/2027: el
  dueño anota los demás.
- **Enlaces:** Caleb solo manda los que le dio el sistema en ese turno o los oficiales, y con el «sí» al resumen el código pide y pone el de
  pago (chats 755 y 770). Sin su sí, no hay cobro: con duda, Caleb le pregunta. Cinco revisiones aparte (`CONTEXTO_AGENTICO.md`). Pedido por Juan el 31 de diciembre para salir en este mismo paquete.
- Juan pidió el 31 de diciembre publicar sin esperar a las 6:00 p. m.; vale para estos dos paquetes, no cambia la regla.
- **Queda abierto:** «cambié de celular, me mandas el link» no recibe el enlace (antes tampoco).

### 2026-12-30 (noche): enlace único, vetos y arreglos de la revisión. Unido (PR #44) y lanzado a producción el 2026-12-31, 12:11 p. m.

- Dos revisiones aparte buscaron cómo romper lo nuevo; cada falla tiene su prueba. Detalle en `CONTEXTO_AGENTICO.md` y `ENLACE_DE_COMPRA.md`.
- **Portal (`dcasa_contactos`):** la compra web sin cuenta de otra persona ya no se ve en `/my`. Ese hueco está en vivo: publicarlo pronto.
- **Cobros:** no se cobra el envío de otro lugar; un anticipo pagado frena el enlace; quien no aprueba Yappy a tiempo reintenta a los 7 minutos.
- **Google:** el correo sin comprobar no abre una ficha con PIN. Sigue apagado hasta que esto esté en producción.
- Permiso para producción: propuesta 37 de Chatman. Sin probar: un pago real y un teléfono de verdad.

### 2026-12-30: todo lo del día EN PRODUCCIÓN (PR #43) y lo que sigue

- **Desplegar 52859123911** (6:08 a 6:22 p. m., con respaldo): `app_version` `2a630152e539e9eee47c8b5583f112a21ec56585`, `imagen_digest`
  `sha256:6c199689b0cb12f5b8c801205607d02ee0e23cc5754563a575ff90231ddc1738`. Después, Desplegar Juan 52861355937. CI 52826906005 en verde.
- Van las cuatro entradas del 2026-12-30 que siguen. El puente de WhatsApp no se tocó (solo cambiaron piezas para programar).
- **Vuelta atrás:** `87309b4c3e4b46820b3ae832a85166bd29b5414f` con `sha256:4321cf4e3cb3716ca5044706d9480bdc476716823830953cb1fe687e9b4d8f50`.
- **Google NO se enciende todavía:** lo que halló la revisión se arregla en la entrada de arriba.
- **Sin desplegar:** el enlace único (`dcasa_compra`) y los lugares vetados (`dcasa_envios`), en la rama de trabajo.
- Falta verlo con una compra de verdad por WhatsApp.

### 2026-12-30: la casa en el mapa antes del enlace de pago (`dcasa_ubicacion`, `juan/`). EN PRODUCCIÓN

- Pedido de Juan. Con el resumen confirmado sale primero el enlace del mapa y después el de pago; lo exige Odoo. Sin
  la casa en el mapa Caleb no cobra; si ella no puede marcarla, la ayuda una persona (ver UBICACION.md). Falta verlo con una compra de verdad por WhatsApp.
- Regla nueva en CLAUDE.md: el sí de Juan en Chatman es el sí aquí, y producción empieza a las 6:00 p. m.

### 2026-12-30: Caleb no repite la pregunta del lugar ni pierde la venta (conversación 487), enlace de pago y buscador. EN PRODUCCIÓN

- **Cierre:** `cotizar` se reintenta una vez sin duplicar; si falla otra vez, la conversación pasa a una vendedora con lo que pidió.
- **Aviso al equipo:** Odoo rechaza preguntas de menos de 3 letras («si»); ahora va con lo que Caleb había preguntado.
- **Lugar:** manda lo que ella escribió; se entiende «corregimiento, barriada»; con el distrito solo se pide la barriada (o se dice que va
  por la agencia); si todos cuestan lo mismo, se da el precio. Nunca se dice «no llegamos» sin `no_enviamos`.
- **Ráfagas:** si la clienta sigue escribiendo, la respuesta se rehace hasta dos veces.
- **Voz y correo:** contesta la nota ya pasada a texto (724) y dice que el correo es para la factura (364).
- **Enlace de pago:** con la factura pagada en parte no cobra el total. **Buscador:** fuera «Busca con una foto». **/u:** a pantalla completa.
- Dependabot #1, #4, #8, #13, #15, #16 y #17 van juntos (el #12, no).

### 2026-12-30: entrar a Mi cuenta con Google (`dcasa_google`). EN PRODUCCIÓN y APAGADO

- Se trajo el módulo de los negocios hermanos y se adaptó: sin tienda física (el código del equipo va por WhatsApp al celular de la
  ficha), sin prometer puntos mientras `puntos.json` siga en PENDIENTE, con la marca de Baby Caleb y su propio marco de correo.
- Fuera del módulo: el gancho `_dcasa_reclamar_exige_codigo` en `dcasa_socios`, la clase `acceso` en `dcasa_correo`, los estilos en
  `dcasa_mi_cuenta`, el borde (freno, sin caché, sin repetir), `ODOO_MODULES` y la Guía.
- Pasos para encenderlo: [MI_CUENTA_GOOGLE.md](MI_CUENTA_GOOGLE.md).

### 2026-12-30: Caleb, fallas 5 a 8 (lo que hay, la marca, el primer mensaje y el combo). `juan/` y `addons/dcasa_conversaciones`. EN PRODUCCIÓN

Causas y arreglos en `docs/CONTEXTO_AGENTICO.md` («Caleb: lo que hay, la marca que se ofrece…»). Pruebas: `juan/test/dcasa/fallas-5-a-8.test.ts`,
`test_tallas_agotadas.py` y `test_recompra.py`. Falta comprobar la lista del primer mensaje con la nota real de la tienda.

### 2026-12-29: con el celular acostado se puede agregar al carrito (PR #42). EN PRODUCCIÓN

ABRINAY vio las capturas de staging y contestó «Aprobamos los dos» (su sí y el de Juan). En la principal: `55a4ef6`.
- **Qué cambió.** Con el celular acostado la foto tapaba «Agregar al carrito»; ahora la barra queda por encima. Parado sigue igual.
- **Desplegar 52638121573** (6:36 a 6:49 p. m., con respaldo): `app_version` `87309b4c3e4b46820b3ae832a85166bd29b5414f`, `imagen_digest`
  `sha256:4321cf4e3cb3716ca5044706d9480bdc476716823830953cb1fe687e9b4d8f50`. La tienda estuvo arrancando unos 2 minutos.
- **Para volver atrás:** `80fd8c9aaec4e412be622e8b96c10926c06c34c8`, `sha256:0e341666434f6de97027b84d9635a790d094f3a583071bec2f91cbe1eaaa2da8`.
- **Comprobado en vivo** con un navegador que imita el celular (740x360, 667x375, 390x844), no con un teléfono real. Al medir hay que
  cerrar antes el aviso de cookies: también tapa el botón hasta que se contesta.
- **Sigue: el freno de precios de Caleb** (`juan/src/dcasa/salvaguardas.ts`, probado con datos inventados, sin caso real). Deja pasar el
  precio de otro producto si no hay tallas, y frena dos frases correctas: la caja junto a su combo, y la caja más las toallitas con su
  suma. Está en debate en Chatman (tema 16); no se programa hasta que ABRINAY decida.

### 2026-12-28: Caleb no da por hecho que el pedido ya salió. Solo `juan/`; SIN subir a producción

- **Qué pasó.** Conversación 497: Caleb le dijo a un cliente que el motorizado iba en camino, sin que nadie lo hubiera
  despachado. El dueño: «No envíes esos mensajes sin la autorización del dueño». La guardia de salida frenaba «le llega
  hoy», pero no «va en camino» ni «ya salió».
- **Qué cambia.** `daPorHechaLaSalida` (`juan/src/dcasa/salvaguardas.ts`): lo que escribe el bot, el borrador de
  «Sugerir» y lo que manda un agente por el MCP no da por hecha la salida. «Le escribe cuando vaya en camino» y «su bebé
  en camino» sí salen. Lo que una persona escribe a mano no se toca. Prueba: `juan/test/dcasa/salida-del-pedido.test.ts`.
- **Conocimiento.** La entrada 62 lo dice también; esperaba la confirmación del dueño en Telegram.
- **Sin cambiar.** «Sale hoy» (botón y `avisar_que_sale_hoy`) manda su texto fijo cuando alguien lo pide.

### 2026-12-27: el mapa del checkout a pantalla completa (opción B, PR #39)

Pedido del dueño, que vio las capturas y dijo «Sí, publicarlo» el 2026-12-27. El despliegue queda en *Actions › Desplegar*.
- **El botón de aceptar siempre se ve**: el mapa se abre a pantalla completa y la hoja de abajo dice qué falta. Detalle en
  [UBICACION.md](UBICACION.md). El gesto de «atrás» del teléfono cierra el mapa, no el checkout.
- **GitHub ya corre las pruebas que abren Chrome** (venía en el PR #36) y salieron dos arreglos de celular: el texto del buscador
  cortado en 360 px y la pestaña «Disponibles» de los choferes en 320 px.
- **Sofía**: tocar «Revisar ahora» antes de que cargara la pantalla podía quitar la tarjeta y lo escrito. Arreglado.
- **Sin probar en un teléfono real**, ni con el teclado encima del buscador.

### 2026-12-27: cuatro mejoras de D'CASA que faltaban (PR #38). Solo Odoo
Rama `claude/project-thread-czwd7j`. El dueño dijo el 2026-12-27 «Sí, hasta pruebas» y, a las 7:10 p. m., «Sí, publicar tras la
revisión». Revisado por otro agente (dos huecos, corregidos). El despliegue queda en *Actions › Desplegar*. Nadie lo ha probado a mano.
- **Lo apartado no se vende dos veces** (`dcasa_catalogo/models/apartados.py`): avisa al cotizar, y al subir la cantidad de una venta
  confirmada, y frena al confirmar. Un pago nunca se frena. Reglas en [OPERACION.md](OPERACION.md) («Apartados»).
- **Conversaciones descansa con la pestaña escondida**: deja de pedir datos y se pone al día al volver. El código QR de Conexiones
  sigue igual a propósito.
- **Web más liviana, sin cambiar el diseño**: las fotos también salen en 384 px y los estilos del pago, de Mi cuenta y de Yappy
  van en su propio paquete, que la portada no baja. `?search=%00` ya no da error 500.
- **El Inicio del panel no se tocó**: medido con datos inventados abre en unos 0,3 s y no repite consultas. No se midió en vivo.

### 2026-12-26: emojis partidos y razonamiento interno (PR #26). Solo Caleb

- Dos arreglos que D'CASA ya tenía y aquí faltaban: un recorte que partía un emoji hacía que Meta rechazara la petición
  entera, y el texto que el modelo escribía mientras consultaba podía salirle a la clienta. Detalle en
  [CONTEXTO_AGENTICO.md](CONTEXTO_AGENTICO.md). Pruebas: `juan/test/motor/emoji-partido.test.ts` y
  `juan/test/dcasa/fuga-razonamiento.test.ts`.
- El dueño dijo el 2026-12-26 (11:24 p. m.): «no te detengas hasta que todos los cambios estén en producción». Solo cambia `juan/`:
  sale con «Desplegar Juan». No se probó con un modelo real en staging antes de publicar.

### 2026-12-26: corregir una cotización no choca con su pago. EN PRODUCCIÓN (PR #35, `9299a592`, 11:18 p. m.). Solo Odoo
Rama `claude/trusting-franklin-ijfx3s` (sigue a `claude/trusting-franklin-njkb3m`). Abrinay aprobó en Chatman publicarlo (propuesta
12) y el dueño de Baby Caleb dijo que sí el 2026-12-26. Desplegar 52055315299, con respaldo previo: sana y vigilada 600 s. CI/CD 51986883384 (`9299a592`): 9.412 pruebas de Odoo sin fallos y
staging sano. Nadie ha probado a mano en staging corregir y pagar.
- El asistente aparta la cotización antes de corregirla o de sumarle el envío; el pago en línea y el comprobante, al nacer. El que
  llega segundo repite su petición y ve lo que hizo el primero (`_dcasa_apartar_cotizacion`, `cobro_del_pedido.py`).
- Mientras se abre el cobro de Yappy ya no se corrige. La que tocó una persona se reconoce también cuando borró una línea o
  cambió la lista de precios. Las piezas de un combo van debajo de su combo y el envío al final.
- Prueba: `test_corregir_y_cobrar.py`. No cubre a la clienta que está en la página de Tilopay sin haber pagado
  (si se corrige en ese rato, su pago queda para que lo mire Caja, como hoy).

### 2026-12-24: el enlace de pago nunca falta (conversación 487). Solo Caleb
En la compra de prueba del dueño, tras cambiar la talla salió «Aquí está el enlace para pagar:» sin enlace: el modelo lo copió del
chat sin llamar a `enlace_de_pago` y la guardia lo quitó. Ahora el Worker lo pide por él. No cambia Odoo.

### 2026-12-24: una cotización por pedido y cobro con su enlace propio, EN PRODUCCIÓN (PR #27, `4913e4a8`, 1:20 p. m.)
Plan aprobado por el dueño (la fila completa está en `BABY_CALEB.md`). Caleb corrige la misma cotización, espera el «sí» al
resumen antes de cobrar (lo exige Odoo, `cobro_del_pedido.py`), y da el enlace de esa cotización con el total exacto
(`dcasa_enlace_pago/models/cobro_asistente.py`). El equipo ve aviso si la clienta ya tiene una abierta, «Quitar de la lista» en
«Pagos por validar» y «pagado, por despachar» cuando entra un pago en línea.
Orden para subirlo: **primero Caleb (Worker) y después Odoo**; el Worker nuevo acepta los dos enlaces, el anterior no.
Por MCP, `ver_enlace_de_pago` todavía describe solo el enlace fijo: que diga también si el propio está encendido.
Se devuelve sin desplegar con *Ajustes de Juan › El asistente da el enlace propio*.
Falta: la compra de prueba del dueño (S, cambiar a RN y pagar) y revisar las primeras ventas reales.

### 2026-12-24: precios de otro producto en una lista de tallas (conversación 603). Solo Caleb

- Pidieron los pañales de cierre y salieron precios de otra marca y de una promo. Caleb recibe ahora los precios de hoy; la
  guardia solo acepta el de ese producto y esa talla; la lista reparada la arma el código con lo de Odoo. Detalle en
  [CONTEXTO_AGENTICO.md](CONTEXTO_AGENTICO.md). Prueba: `juan/test/dcasa/precio-de-otro-producto.test.ts`.
- Solo cambia `juan/`: staging con `desplegar_en=solo-juan-staging` y producción con «Desplegar Juan», sin tocar Odoo.

### 2026-12-24: las cuatro mejoras de D'CASA, EN PRODUCCIÓN (PR #23)

- `app_version` `4d66b6298fa3ec2abd8826ed244be8f6f752f5a6`, `imagen_digest`
  `sha256:1ea59956d747f7a1950b941fa1114b3cf915dac10f0edf3841e3696fc1e3e8a7`. Desplegar 51530403246, con respaldo previo;
  `/dcasa/salud` en orden. `juan/` no cambió. Abajo, cada entrega.

### 2026-12-24: mejoras de D'CASA, entrega 4: comprar en la web sin cuenta. Solo Odoo

- `compra_sin_cuenta.py` (en `dcasa_contactos` y `website_dcasa`, docs/CONTACTOS.md): el celular o correo que ya es de una
  ficha ya no frena la compra. Las cuatro entregas salen juntas: la revisión de la primera falló por una prueba que
  comparaba un diccionario exacto, y repetirla cuesta casi dos horas.
- Se quedó fuera, a la espera del dueño: entrar con Google (necesita sus llaves de Google).

### 2026-12-24: mejoras de D'CASA, entrega 3: Zona de Ataque a la medida. Solo Odoo

- Módulo `dcasa_zona_ataque` (docs/ZONA_DE_ATAQUE.md), escrito para Baby Caleb. El de D'CASA no se copió: cuelga del segundo
  número, del WhatsApp oficial con sus 24 horas, del retiro en tienda y de sus comisiones, y obligaba a tocar mucho a
  Caleb. Aquí se engancha a lo que ya hay (chats, oportunidades, cotizaciones) sin cambiar al asistente.
- Fuera a propósito: envío masivo, segundo número y comisiones de la Zona.

### 2026-12-24: mejoras de D'CASA, entrega 2: choferes. Odoo y borde

- Módulo `dcasa_choferes` (docs/CHOFERES.md) sin depender de la Zona: permiso propio «Reparto», punto de salida de la
  tarifa, colores del panel con su modo oscuro y a la clienta de usted. El borde deja pasar `/choferes` sin caché y con el
  freno de las entradas. Brian: `entregas_de_choferes`, `resumen_de_choferes`, `ver_entrega_de_pedido`.
- Falta del dueño: registrar a los choferes (nombre y celular), decidir si se enciende el correo «en camino» y, si quiere
  avisos en el celular, pegar las tres claves VAPID en Cloudflare.

### 2026-12-24: mejoras de D'CASA, entrega 1: «Pagos por validar» y enlace de pago. Solo Odoo

El dueño pidió traer todo lo nuevo de D'CASA (enlaces de pago, validar Yappy en el Inicio, choferes, Zona de Ataque y el
resto) y llevarlo a producción sin esperar su visto bueno en lo técnico y el diseño. Va por entregas, no de un solo golpe:

- **1 (esta):** «Pagos por validar» en el Inicio (sobre `dcasa.pago.validacion`, que ya existía aquí; no se trajo el
  `dcasa.za.comprobante` de D'CASA) y el módulo `dcasa_enlace_pago`: botón en Conversaciones, el enlace que vence (8 h) y el
  freno de lo agotado. Sin pasarela encendida, el botón da el enlace fijo de Yappy con el total.
- **2:** la pantalla de los choferes, sin depender de la Zona. **3:** la Zona de Ataque. **4:** lo demás.
- No se traen `dcasa_choferes_cuentas` ni «Envíos por pagar» por chofer: aquí el envío ya se paga solo al motorizado.

### 2026-12-23: «agotado», venta cerrada desde el teléfono y «compro otro día». Odoo y Caleb

- Un producto oculto en la web y en 0 (conversación 528, Dany Baby) es `agotado`: Caleb lo dice y ofrece otra cosa, sin
  pasar a una vendedora. Con existencias sigue `hay_sin_publicar`. Vale para buscar, ver por código y cotizar.
- Conversación 180: si el equipo contesta desde el teléfono que ya quedó y se lo envían, no sale el seguimiento.
- «Compro el viernes / en la quincena / más adelante»: se anota y se le escribe ese día (o a los 7 días) una sola vez.
  Detalle en `docs/JUAN.md`, regla 10. Los días se ven con `ver_seguimientos` y se cambian con `cambiar_dias_de_mas_adelante`.

### 2026-12-23: auditoría de Caleb (precios inventados, trato seco, direcciones y seguimientos). PR #21

El dueño pidió averiguar por qué Caleb inventa precios, suena tosco y suelta la venta. Revisadas las conversaciones de
después del último despliegue; aprobó 13 correcciones en una sola entrega, con la regla de tocar el código solo para lo que
es entender (cómo se vende, en el conocimiento). Lo que cambió:

- **Precios:** un monto que solo está en el conocimiento ya no respalda el precio de una talla que tiene el suyo en Odoo.
- **Primer mensaje:** sin producto, nombra lo que se vende y pregunta cuál le interesa (sin talla ni peso); al decir cuál,
  manda la lista completa de tallas, peso, cantidad y precio. Una duda no es una despedida.
- **Envíos** (`herramientas_envio_corregimiento.py`): si nombró su corregimiento y su edificio no está en la tabla, el precio
  es el del corregimiento; más lejos del máximo de km, primero la agencia y solo si insiste una vendedora.
- **Seguimientos:** no a quien tiene una venta confirmada, un comprobante recibido o un «Entregado» del equipo; un «Ok» no
  reinicia la cuenta; los redacta el modelo inteligente, que puede contestar `NO_ESCRIBIR`; un «no, gracias» se levanta si
  la persona vuelve con interés («no me escriban» es para siempre).
- **Notas de voz:** una mal oída que sale en inglés no cambia el idioma: se le pide que la escriba.

Las fichas del conocimiento se cambian por MCP después de desplegar (copia de las de antes en los archivos del proyecto).
Sigue: leer las conversaciones de los primeros días.

### 2026-12-23 (tarde): primera factura electrónica autorizada por Factura Fácil en pruebas. EN PRODUCCIÓN (`2144c43`, PR #19)

Las facturas de prueba daban 403. Causa doble: las claves de pruebas que había en el Worker no servían, y las nuevas
que pegó el dueño no llegaban a Odoo porque **dos «Desplegar» con la misma imagen no reiniciaron el contenedor**
(«no changes»). Se unió el PR #19 (el aviso del 401/403 muestra el `detail` de Factura Fácil) y se subió con CI
«Run workflow» → produccion: claves aceptadas. INV/2026/00082 y 00083 quedaron «Rechazado» para siempre: tomaron los
números 001-0000000001 y 002 que ya habían usado en QA las pruebas del conector del 2026-12-18. El diario Ventas pasó
al punto **002** y INV/2026/00085 (ZZ, $20 exento) quedó **autorizada**. Siguen los escenarios de QA de Factura Fácil
(contribuyente, gobierno, extranjero, nota de crédito, descuento de línea y global) y luego pedir las claves de
producción.

### 2026-12-23: errores frecuentes de Caleb (tallas con peso en el nombre, respuestas dobles, seguimientos). Solo Caleb

Commits `89ce276` (la guardia ya no borra la promo de las toallitas 1,040 por $40, de otra sesión), `a614728` (tallas
«L · 9–14 kg · 160 pañales»: combo junto al precio, talla de otro peso, talla que el producto no tiene, «6kh», sin aviso
del tope a un «gracias») y `5de3f49` (respuestas dobles por `cotizar_envio` y preguntas sin respuesta; seguimientos que
prometen despacho, nombran otro día o repiten un mensaje; «gracias de todas maneras» apaga seguimientos). Sin cambios en
Odoo. Quedan para el «sí» del dueño (datos y código de Odoo): Dany Baby (producto sin publicar con 1 unidad y precios de
2 cajas; la nota de Odoo manda a pasar a vendedora), el aloe en las fichas 10 y 11 del conocimiento, la ficha 62 que no
cabe en lo siempre visible, y en `dcasa_conversaciones` no dar seguimiento a quien mandó comprobante, no reiniciar el
contador con un «ok» y que un mensaje del equipo desde el teléfono cancele el seguimiento.

### 2026-12-22: factura electrónica lista para probar en producción con las credenciales de pruebas. EN PRODUCCIÓN (`ccaa6ebd`, Desplegar 25)

Tres entregas el mismo día, cada una probada y subida: `10b77c4e` (líneas sin impuesto como exentas y las herramientas
de MCP para configurarla, enviar y anular), `f036f65` (las herramientas para los escenarios que Factura Fácil pide en
QA: receptor gobierno y extranjero, CPBS, descuento de línea y global, nota de crédito) y `ccaa6ebd` (la auditoría
«con lupa» de los peores casos que pidió el dueño, porque Factura Fácil cobra cada documento). Detalle y paso a
producción en [FACTURA_ELECTRONICA.md](FACTURA_ELECTRONICA.md), «Auditoría de peores casos (2026-12-22)»; pruebas en
`dcasa_fe_pa/tests/test_peores_casos.py`. Sigue APAGADA hasta que el dueño la encienda para probar. Mientras el servidor
de producción use el ambiente de pruebas, solo van a la DGI las facturas de clientes cuyo nombre empieza por «ZZ».

### 2026-12-18 (noche): auditoría de la factura electrónica. En `claude/project-thread-7p6qiv`, SIN desplegar

El dueño pidió auditar todo lo de la factura electrónica buscando los peores casos y cuellos de botella. Corregido,
cada cosa con su prueba (`dcasa_fe_pa/tests/test_auditoria.py`; detalle en [FACTURA_ELECTRONICA.md](FACTURA_ELECTRONICA.md),
«Auditoría del 2026-12-18»):

- **Un cobro nunca se frena por la DGI:** con datos fiscales incompletos, una línea negativa o un documento que no se
  puede armar, la factura se publica igual y su documento queda «Rechazado» (sin gastar número, con nota en la
  factura). Interruptor nuevo para el que quiera frenar: `l10n_pa_fe_exigir_datos` (apagado).
- **Rebajas** (premio de Socios, promoción del envío) como descuento de lo vendido con el mismo ITBMS.
- **Cola:** un documento confirmado a la vez, uno que revienta no frena a los demás, respeta el tiempo del cron; la
  factura de contado sin pago espera 10 minutos el cobro; los abonos informan lo pagado y lo que falta.
- **Factura Fácil:** un duplicado se adopta solo si es el mismo cliente y de después de la factura; en contingencia
  nunca se imprime el CUFE que calcula Odoo (Factura Fácil pone el suyo).
- **Comprobante:** un rechazado no hace esperar; lo que espera a la DGI no ocupa lugar en la cola del correo ni en la
  del WhatsApp (antes 20 retenidos frenaban todos los correos y hacían que la cola se pidiera sin parar).
- **Pruebas:** `dcasa_fe_pa` en verde; `TestCola` de `dcasa_correo` y el comprobante por WhatsApp en verde.

### 2026-12-18: el conector de Factura Fácil (factura electrónica de la DGI). En `claude/project-thread-7p6qiv`, SIN desplegar

El dueño eligió Factura Fácil como PAC y dio el sí para empezar, solo contra su ambiente de pruebas. Detalle en
[FACTURA_ELECTRONICA.md](FACTURA_ELECTRONICA.md), sección «Factura Fácil»:

- **Adaptador** `dcasa_fe_pa/models/pac_facturafacil.py` (su JSON `/detailed/`, número fiscal propio para reintentar
  sin duplicar, anular, CAFE) y el documento guarda `pac_id` y `cafe_url`. `dcasa_fe_pa` entra en `ODOO_MODULES`
  (apagado).
- **El comprobante espera la autorización** (`_dcasa_fe_retenido`, en `dcasa_invoice`; lo usan `dcasa_correo` y el
  comprobante por WhatsApp de `dcasa_conversaciones`), como mucho 30 minutos.
- **Borde:** `FACTURAFACIL_COMPANY`, `FACTURAFACIL_API_KEY`, `FACTURAFACIL_BRANCH` y `FACTURAFACIL_URL` viajan al
  contenedor (opcionales; secretos del panel de Cloudflare).
- **Pruebas:** `dcasa_fe_pa` 64 en verde (22 nuevas del adaptador), `TestCola` de `dcasa_correo` y el comprobante por
  WhatsApp de `dcasa_conversaciones` (28 en verde, 2 nuevas), el borde 330 en verde. **Probado de verdad** contra
  `qa-api.facturafacil.com.pa`: factura con descuento autorizada (0260), reintento con el mismo CUFE, nota de crédito
  04 y anulación.
- **Sigue:** la activación del dueño, la contadora, los datos fiscales y staging (ver PRIORIDADES).

### 2026-11-22 (tarde): «Movimiento» (comparar periodos) y un simulador de márgenes. En `claude/merge-rama-to-main-ty3koz`, SIN desplegar

La dueña pidió seguir con lo de ver los artículos de mayor y menor movimiento y rotación **por tiempos y comparando periodos**, para hacer campañas de publicidad y de redes más fácil. Detalle en [MOVIMIENTO.md](MOVIMIENTO.md):

- **Pantalla «Movimiento»** (`dcasa_marketing`: `models/movimiento.py`, `static/src/{js,xml,scss}/movimiento.*`, `controllers/movimiento.py`, `views/movimiento_views.xml`): se elige el periodo (7, 15, 30, 60, 90 días, este mes, el mes
  pasado o fechas) y contra qué se compara (el de justo antes, el mismo del año pasado o fechas). Muestra el resumen (unidades, pedidos y productos, ahora y antes; el dinero solo para Gerencia y administradores),
  una gráfica por día o semana y la lista con el estado de cada producto (subió, despertó, igual, bajó, se enfrió, quieto), lo vendido ahora y antes (unidades y pedidos), el cambio %, para cuántos días alcanza lo que hay,
  ancla, agotado y sin foto. «Crear campaña con los primeros 8» (Camila, en `dcasa_camila`), «Ver estos en Productos» y Excel. Entradas: Inventario › Movimiento, el botón «Comparar periodos» de Marketing y un enlace en Rotación.
  Brian: `comparar_movimiento`. Guía: `movimiento-productos`.
- **El modelo se llama `dcasa.movimiento_productos`**: `dcasa.movimiento` ya es el libro de puntos de Socios y chocó (la base no cargaba, `KeyError: 'partner_id'`). Ver CONTEXTO_AGENTICO.
- **Pruebas:** `TestMovimiento` 26 en verde (extremos exactos de los periodos, estados, cambio %, nota de crédito, pedidos, cobertura, listas y orden, resumen, gráfico, permisos, Excel), `TestMovimientoEnElNavegador` 3 en verde
  (390 y 1440 px con Chrome; Gerencia y el rol Marketing sin dinero) y el resto de `dcasa_marketing`, `dcasa_guia`, `dcasa_camila`, `dcasa_brian` y la lista blanca de RPC.
- **Simulador de márgenes** (un artefacto privado, no está en el repositorio): precio, costo, rebaja, programa de vendedores con código, pasarela de pago (Tilopay o Yappy, % que cobra) y comisión del empleado de la web, en cuatro
  pasos; la dueña lo encontró complicado y se simplificó a «¿nos conviene?». Los precios y porcentajes son de ejemplo. No cambia nada en el sistema.
- **«Margen y rotación» en Rotación** (solo Gerencia y administradores; parte del pedido del jefe: «los de mejor rotación o probar SKU que mejoren márgenes»): cuatro botones nuevos (estrellas, venden mucho/dejan poco,
  buen margen/se mueven poco, ni se mueven ni dejan margen) con cortes que son las **medianas de la propia tienda** (la pantalla dice los números), una etiqueta en cada fila y una columna en el Excel. Brian: `grupo=estrella|trafico|oportunidad|revisar`.
  Pruebas: `TestRotacionMargen` y `TestRotacionMargenEnElNavegador` (medianas con filas inventadas, el corte exacto, permisos, Excel, 390 y 1440 px).
- **Capturas y «sí» de la dueña a staging (2026-11-22):** vio las capturas de «Margen y rotación» y dijo «pásalo a staging». El CI #386 (commit `0ef2ba4`, `desplegar_en = staging`) salió en rojo en
  «Tests de Odoo»: `TestModoOscuroServidor.test_los_rellenos_propios_se_leen_de_noche` (Rotación y Movimiento no tenían colores de noche). Arreglo: `dcasa_interfaz/static/src/oscuro/rotacion.dark.scss`
  (con captura en modo oscuro) y, de la corrida local de 814 pruebas, la prueba del Inicio que no conocía el atajo «Rotación». Ver CONTEXTO_AGENTICO › «Lo que enseñó «Margen y rotación»».
- **Falta:** relanzar el CI a staging con el arreglo, verificar staging y avisarle; producción solo con su «sí» después de verlo en staging
  (`-u dcasa_marketing,dcasa_camila,dcasa_interfaz,dcasa_guia`).

### 2026-11-22: «Rotación» del inventario (pedido del jefe) y «Operación Sun Tzu». En `claude/merge-rama-to-main-ty3koz`, SIN subir y SIN desplegar

El jefe pidió (por la dueña) saber qué productos no rotan, en 30, 60, 90 días…, para rebajarlos y recuperar capital de trabajo, enfocarse en lo que mejor rota y en los
productos ancla, y mejorar las mediciones de Marketing y del Inicio. Detalle completo en [ROTACION.md](ROTACION.md):

- **Pantalla «Rotación»** (`dcasa_marketing`: `models/rotacion.py`, `static/src/{js,xml,scss}/rotacion.*`, `controllers/rotacion.py`, `views/rotacion_views.xml`): una barra por grupo de
  **días sin vender** (menos de 30, 30 a 59, 60 a 89, 90 a 179, 180 o más, nunca vendido, llegó hace poco, pedido abierto), los botones «30 / 60 / 90 / 180 días o más sin vender», la lista
  por producto (existencias, última venta, vendidas en 30·60·90 días, cuántos días alcanza, capital parado, precio y margen), **ancla** (los que juntos hacen el 80 % de las unidades de
  90 días), una **simulación de rebaja** (solo una cuenta: cuánto entra, cuánto queda sobre el costo y cuántos quedarían bajo el costo) y **Excel**. El capital es la valuación de «Valor
  del inventario». **El dinero es solo de Gerencia y administradores**; el rol Marketing ve unidades y días. Entradas: Inventario › Rotación, el botón de la pantalla Marketing y un
  acceso en el Inicio (`rotacion`). Brian: `rotacion_de_inventario`. Guía: `rotacion-inventario`.
- **Pruebas** (base nueva con el módulo, Python 3.12): `dcasa_marketing` 67 en verde (27 de Rotación, 3 de navegador a 390 y 1440 px con Chrome, y el resto de siempre); 10 mutaciones de
  Rotación (el dinero a todos, un corte movido, sin pedido abierto, un ajuste como llegada, el 80 % cambiado, el orden, el «bajo el costo», la nota de crédito, el tope de 100…): todas
  caen salvo una a propósito (la simulación tiene dos guardias para quien no ve dinero y se quitó una). `ruff check addons` limpio.
- **Falta, en este orden:** (1) las capturas antes/después con datos de prueba para la dueña (es una **pantalla nueva = cambio de diseño**: su «sí» antes de producción, LEEME §2); (2) lo que
  conteste sobre los cortes (30, 60, 90, 180), el «llegó hace poco» (30 días; los pedidos tardan 3 a 4 meses) y qué hacer con lo parado; (3) CI → staging → producción. No hace falta `-u` de
  otros módulos; sí `-u dcasa_marketing,dcasa_interfaz,dcasa_guia` (vista y acción nuevas, atajo del Inicio y entrada de la Guía).
- **«Operación Sun Tzu»** (estrategia contra el competidor, con el plan «Caballo de Troya» por diseñar): es un documento **privado en Claude Docs, no en el repositorio** (es público y habla de la
  competencia de la empresa). Quien lo retome lo pide a la dueña.
- **Lunes (pendiente de la dueña):** poner las claves de Tilopay y de Yappy Comercial en Cloudflare (**nunca por el chat**), y los cierres R9 a producción (siguen esperando su «sí»).
- **Entorno local:** el `.venv` no existía y el sistema no trae `babel`. Receta que funcionó: `python3.12 -m venv`, `pip install psycopg2-binary` y los requisitos de Odoo **sin** `psycopg2` ni
  `python-ldap` (necesitan compilar), más `docker/requirements-dcasa.txt`, `ruff` y `websocket-client`; PostgreSQL con `pg_ctlcluster 16 main start`. Las pruebas de Chrome corren con el
  `google-chrome` de `/usr/bin`.

### 2026-11-21 (tercera ronda): Yappy directo, quinta vuelta (RV8b): R9-1 a R9-5 arreglados o documentados. En `local/rv7-arreglos` (sobre `f81d669`), SIN subir y SIN desplegar

El revisor RV8b atacó `492fe22`: los 12 hallazgos de la vuelta anterior quedaron cerrados, sin regresiones, **pero el cierre de R8-1 estaba incompleto** (dos puertas más). Detalle y
tabla en [YAPPY.md](YAPPY.md) §14; cada punto con su prueba y su mutación:

- **R9-1:** el `create` del pedido miraba `vals` y no `default_transaction_ids` del contexto (Odoo lo aplica después): la vendedora creaba un pedido con un cobro ajeno y Bodega
  lo veía pagado. Ahora se mira lo que el pedido trae **después de crear**. **R9-2:** crear a mano un recibo (`out_receipt`) con el cobro de otro SÍ se podía (la regla «quien no
  cobra no hace facturas sueltas» solo mira `out_invoice`) y luego `write(move_type='out_invoice')` lo volvía factura: ahora la misma comprobación posterior en `AccountMove.create`
  y una guardia sobre `move_type` (cambiar el tipo de un documento de cliente es de Caja o Gerencia; lo que toque una nota de crédito, de Gerencia). **`sale._create_invoices` crea con
  `sudo` y no se afecta** (la prueba «la vendedora sigue creando la factura de un pedido ya cobrado» sigue en verde). **R9-3:** `action_refund`, `action_capture` y `action_void`
  (core, corren con `sudo` tras mirar solo el ACL) se niegan a quien no cobra. **R9-4:** `resumen.cita` quita los caracteres de formato y de control (`Cf`, `Cc`). **R9-5:** los
  textos que prometían de más, corregidos (incluida la lección de CONTEXTO_AGENTICO que decía que «otras dos reglas» cerraban el `create` de la factura: solo se había probado con
  `out_invoice`).
- **Dos cosas nuevas que costaron corridas de CI** (anotadas en CONTEXTO_AGENTICO): `scripts/test.sh` cuenta como falla toda línea de registro ERROR/CRITICAL aunque Odoo diga «0
  failed» (las pruebas que provocan un error a propósito lo capturan con `assertLogs`), y el CI usa Python 3.12 (no 3.11 como esta máquina).
- **Pruebas** (base nueva con los 32 módulos, `-u` de los módulos tocados): `dcasa_base` 450, `website_dcasa` 499, `dcasa_pago_yappy` 425 (con Chrome), `dcasa_pago_tilopay` 347 y
  `dcasa_guia` 97: **0 rojas, 0 con error y 0 líneas ERROR/CRITICAL** (contadas con la misma expresión regular que `scripts/test.sh` y el CI) en Python 3.11. Las mismas 1,404 pruebas corridas
  también con Python 3.12 (el del CI; entorno propio armado con los requisitos de Odoo): 0 rojas, 0 con error, 0 líneas ERROR. `ruff check addons` limpio. 6 mutaciones de esta vuelta, todas caen. No hace falta `-u` de
  ningún módulo nuevo al desplegar (todo es Python; sin campos ni datos nuevos).

### 2026-11-20 (noche, segunda ronda): Yappy directo, cuarta vuelta (RV8): R8-1 a R8-7 arreglados o documentados. En `local/rv7-arreglos` (sobre `2e23d3a`), SIN subir y SIN desplegar

El revisor independiente RV8 atacó `2e23d3a` y dijo: staging apagado, sí; encender en prueba, sí; cobrar de verdad, todavía no. Sin ninguna regresión (ningún
flujo legítimo de ningún rol dio `AccessError`). Lo que encontró y se hizo (detalle y tabla en [YAPPY.md](YAPPY.md) §14), cada pieza con su prueba y rompiendo el
arreglo a propósito:

- **R8-1 (la importante):** R7-1 había cerrado la transacción pero no **la otra mitad de la misma relación**: la vendedora escribía `sale.order.transaction_ids` y
  `account.move.transaction_ids` y ligaba un cobro ajeno a un pedido (Bodega lo veía pagado y soltaba la mercancía), lo aplicaba a la factura de otro cliente o escondía
  un pago. Ahora `transaction_ids` se niega a quien no cobra en `write` de pedido y factura y en `create` de pedido (`dcasa_base/models/cobros.py`).
  **Incompleto:** el `create` del pedido miraba solo `vals` y el `create` de la factura se había dejado sin guardia con un argumento falso: la vuelta siguiente (RV8b,
  abajo) cerró las dos puertas que faltaban. **R8-2 y R8-6:** la transacción pasa de lista negra a **lista blanca vacía** (quien no cobra no escribe
  NADA ni crea; antes escribía `partner_id`, `landing_route` —un `javascript:` en el navegador de la clienta— y `state_message`; y el `create` solo se negaba por casualidad).
- **R8-3 (solo texto):** cuando el cobro suelto es de OTRO pedido del mismo cliente, el pendiente de Caja dice las dos salidas («confirma ESTE pedido a mano y registra su pago»)
  y a la clienta ya no se le dice «tu pedido ya figuraba como pagado» si no se sabe. **Se valoró comparar el monto y no se hizo** (no distingue un cobro parcial de este pedido
  de un anticipo de otro; YAPPY.md §14). **R8-4:** en el pendiente de 15 minutos, lo que escribió la clienta (nombre, celular, valores personalizados de producto) va entre
  comillas y recortado a 60 caracteres. **R8-5:** aceptable, sin cambio. **R8-7:** textos que prometían de más corregidos (YAPPY.md §3.4 y §14, PERMISOS.md y un texto del pendiente
  con «esta frase» sin ninguna); la trampa de las pruebas de permisos (bajar la caché) está en CONTEXTO_AGENTICO, con un matiz: `assertRaises(AccessError)` de Odoo ya la limpia sola.
- **Pruebas** (base nueva con los 32 módulos, `-u` de los módulos tocados): `dcasa_base` 439, `website_dcasa` 499, `dcasa_pago_yappy` 410 (con las de Chrome), `dcasa_pago_tilopay`
  347, `dcasa_guia` 97 y `dcasa_comision_web` 621 (sin tocarlo) = **1,867, 0 rojas, 0 con error**; `ruff check addons` limpio. 9 mutaciones de esta vuelta, todas caen (y la
  décima, «la regla también contra `sudo`», tumba 35 pruebas de la tienda y del aviso). No hace falta `-u` de ningún módulo nuevo al desplegar.
- **Falta:** otra revisión independiente de estos arreglos, unirlo a la rama de trabajo, y lo de siempre antes de cobrar de verdad (compra de ensayo, respuestas de Yappy,
  política de privacidad, conciliación diaria, decisión R7-7).

### 2026-11-20 (noche): Yappy directo, tercera vuelta (RV7): los hallazgos R7-1 a R7-10 arreglados o documentados. En `local/rv7-arreglos` (sobre `a3bffac`), SIN subir y SIN desplegar

El segundo revisor independiente (RV7, sobre `9154bb2`) dijo: staging apagado, sí; encender en prueba, sí; cobrar de verdad, todavía no. Esto es lo que
se arregló (detalle y tabla en [YAPPY.md](YAPPY.md) §14), cada pieza de dinero o permisos con su prueba **y rompiendo el arreglo a propósito** (la prueba
cae):

- **R7-1 (dinero):** la vendedora (por Facturación) ya no puede escribir el estado, el monto, el entorno, el proveedor, el cobro, los pedidos y facturas
  ligados ni ningún `dcasa_*` de una `payment.transaction`; antes un `write(state='done')` dejaba un pedido pagado sin dinero. Vive en
  `dcasa_base/models/cobros.py` (módulo que ya está en el despliegue, sin dependencias nuevas; sirve a cualquier proveedor); lo del sistema corre con
  `sudo` y no cambia. **R7-2:** gancho `_dcasa_apartado_en_pausa`: el barrido nocturno salta el pedido con un cobro de Yappy abierto **sin borrarle la
  fecha**. **R7-3:** el texto que manda quien llama al aviso ya no llega a la transacción ni al pendiente de Caja (frase fija; el pendiente dice «no se
  pudo aceptar ningún aviso… Mira Yappy Comercial»). **R7-5:** un cobro suelto de Caja en el diario Yappy cuenta como dinero de otra vía (por cliente:
  regla gruesa, falla hacia la revisión). **R7-6:** el botón de Caja exige que Yappy haya recibido la orden (pendiente o con su identificador). **R7-8:**
  la guarda `beforeunload` se quita al cambiar a otro método.
- **Solo documentado:** R7-4 («Administra la nómina» entra por contabilidad: puede confirmar y leer el celular; no se cambió el permiso; YAPPY.md, la
  Guía y PERMISOS.md), R7-9 (qué dominio firma Yappy: supuesto a comprobar en la compra de ensayo, YAPPY.md §8 fila 17; no se aflojó la verificación) y R7-10
  (los textos que no decían lo que pasaba).
- **No se construyó (decisión de la dueña): R7-7**, el rastro del botón de Caja (aviso a Gerencia, filtro «confirmados a mano», motivo, y orden y monto
  en el cuadro de confirmar, que sería un cambio visual): YAPPY.md §14.
- **Pruebas** (base nueva con los 32 módulos, `-u` de los módulos tocados): las 126 de los hallazgos y las que las rodean, en verde; corrida completa de
  `dcasa_base`, `website_dcasa`, `dcasa_pago_tilopay`, `dcasa_pago_yappy`, `dcasa_guia` y `dcasa_comision_web` (1,835 en la primera pasada; las 2 rojas
  eran guardias de `dcasa_base` —la lista blanca de métodos públicos y la búsqueda de `sudo()` sobre pagos— que se arreglaron y se repitieron en verde);
  `ruff check addons` limpio. Mutaciones: 10, todas caen (a propósito). No se tocó `edge/`. **No hace falta `-u` de ningún módulo nuevo** al desplegar
  (`dcasa_base` ya estaba; no hay campos ni datos nuevos; el texto de ayuda de dos campos de Yappy se refresca con `-u dcasa_pago_yappy`).
- **Falta:** una revisión independiente de estos arreglos (la pide la jefa del proyecto), unirlo a la rama de trabajo, y todo lo de siempre antes de cobrar de
  verdad (compra de ensayo, respuestas de Yappy, política de privacidad, conciliación diaria, la decisión de R7-7).

### 2026-11-21 (02:24 UTC): la rama de trabajo unida está EN PRODUCCIÓN (`f81d669d4ca4`, PR #130, Desplegar #78), con Tilopay y Yappy apagados y la comisión web sin versión de reglas

- **Camino (receta de DESPLIEGUE.md):** CI/CD #381 y #382 salieron rojos por dos cosas que no eran del código de negocio y se corrigieron:
  una prueba de fecha de liquidación (un `dict` recortado con `[:10]` da `TypeError` en Python 3.11 —esta máquina— y `KeyError` en
  3.12 —CI e imagen—) y tres pruebas de avisos rechazados de Yappy que provocan a propósito una línea `ERROR` (el CI cuenta como falla
  toda línea `ERROR`/`CRITICAL`, aunque Odoo diga «0 failed»; ahora se capturan con `assertLogs`). **CI/CD #383 sobre `f81d669d4ca4`**:
  7,234 pruebas, 0 fallas, 0 líneas ERROR; borde, Juan, puente, integración, simulacro de restauración e imagen en verde; **staging sano**
  (`version` `f81d669d4ca4`, `base_al_dia` true, 600 s de vigilancia). Se trajo `main` con `merge -s ours` (mismo árbol `9fb0e975bb0b`).
- **PR #130** (squash `d3349ed1`, comprobado: el árbol de `main` = el del commit probado). El primer intento de unirlo lo bloqueó el
  clasificador de permisos hasta que la dueña dijo «sí» (unir y desplegar ahora). **Desplegar #78** a `production` desde `main`:
  `app_version` `f81d669d4ca4229d03fecda204deb5f843ce0fd2`, `imagen_digest` `sha256:706e79546da200b9cf7be5a2772724de4d0a8ae91abb00046d4e9afe75e5d7f3`,
  `respaldo_previo` true; terminó **success** a las 02:24 UTC; `https://dcasapty.com/dcasa/salud` con `version` `f81d669d4ca4`, `base_al_dia`
  true, `humo` ok; `/`, `/shop` y `/contactus` en 200. **No se desplegó Juan** (`juan/` y `puente-wa/` no cambiaron). Se canceló el CI que
  abrió el PR (corre aunque el título diga `[skip ci]`).
- **Qué quedó en producción:** «Forma de pago» en facturas y Exportar para Gerencia, ventas por día, segundos del carrusel configurables,
  Andrés ampliado en escritorio, el rediseño de la pasarela y el lote «legibilidad» (aprobados por la dueña: «Me gustó todo el trabajo»),
  retoques de la web, Tilopay y Yappy directo **instalados y apagados**, la comisión web **sin versión de reglas** (solo mide) y los candados
  de permisos del pago en línea de RV7 y RV8.
- **Revisiones independientes de este tramo:** RV7 y RV8 (Yappy) y RV8b encontraron huecos en los permisos del pago en línea; RV7/RV8 se
  cerraron antes de subir. **RV8b encontró dos puertas más (R9-1 y R9-2)**, ya arregladas en `local/rv7-arreglos` (`cdd25e11`) y en revisión
  RV8c; **no están en producción**. Con los pagos apagados no se explotan, pero **hay que cerrarlas antes de encender cualquier pago**.
- **Sigue:** unir R9 (si RV8c lo aprueba) → CI → staging → producción; luego lo que depende de otros (claves de Tilopay y Yappy en Cloudflare,
  programa de pruebas de Yappy, privacidad, cifras de la comisión web, contadora). La tabla «Historial de despliegues» de CONTEXTO_AGENTICO
  se quedó en Desplegar 15: el historial real vive en esta bitácora.

### 2026-11-20 (tarde): la rama de trabajo unida con todo lo pendiente (`960bf34`), el informe de ChatGPT contrastado con el código, y un audio y un video de 38 minutos para los jefes. SIN subir a producción (sigue `d2ba8caf`)

- **Rama unida y subida a `claude/merge-rama-to-main-ty3koz` (`960bf34`, igual que `origin`; subirla no despliega nada):** «Forma de pago» en facturas,
  ventas por día, retoques de la web, Tilopay (apagado), la comisión web (5 rondas de revisión; última unión `eaf2b33`, sin versión de reglas), el
  rediseño visual de la pasarela, el lote «legibilidad» y **Yappy directo (`4e84bef`, apagado) ya unido**. La dueña vio las capturas antes/después y dijo
  «Me gustó todo el trabajo» (vale como «sí» para la pasarela rediseñada, la legibilidad con el relleno del botón de WhatsApp, ventas por día,
  facturas, Andrés ampliado y las pantallas de comisión) y **eligió el botón gris `dark` de Yappy**; la portada (hero) queda exactamente como hoy.
- **Pruebas:** Workers en verde (borde 319, Juan 1,924 con 40 omitidas, puente-wa 667). La batería completa de Odoo sobre `960bf34` (32 módulos, base
  nueva) y la segunda revisión independiente de Yappy (RV7) estaban en curso al escribir esto: ver la línea «Resultado» de abajo.
- **El informe de ChatGPT** (la auditoría que la dueña hizo preguntándole a Brian): se leyó la conversación entera y se comparó con el código y con lo que
  Brian contestó. Lo aclarado, con el archivo donde vive cada cosa, está en [CONTEXTO_AGENTICO.md](CONTEXTO_AGENTICO.md) («Lo que enseñó contrastar el
  informe de ChatGPT con el código»). **Sigue abierto, para comprobar con el sistema en vivo:** si el interruptor del CRM automático está encendido y
  cuántas cotizaciones no están vinculadas a su oportunidad (de ahí las «cero ganadas»), 111 frente a 93 cotizaciones, el margen de octubre (34.3 % o
  35.9 %) y si los $44.96 de IA ya están dentro de los $111.93.
- **Para los jefes, sin PDF:** un tablero (Artifact «Data», privado) con las cifras claras, y **un audio y un video de 38 minutos** que narran el informe
  completo y resumen cada cuadro (63 diapositivas con la marca), hechos con una **voz local gratis**. La voz profesional (Emma, ElevenLabs, la de la
  marca) costaría ≈ US$7.30 en total y **espera el «sí» de la dueña**. Cómo se hizo y qué trampas tuvo, en CONTEXTO_AGENTICO. Los archivos y el guion
  llevan cifras de la empresa: **no** van al repositorio (es público).
- **Falta, en este orden:** el resultado de la batería y de RV7 (arreglar lo que salga) → subir por la receta (§3): staging con todo apagado, verificar,
  producción (Tilopay y Yappy apagados, comisión web **sin** versión de reglas, `-u dcasa_base,dcasa_comision_web,website_dcasa,dcasa_guia` y los módulos
  de pago). Lo que depende de otros: las claves de Tilopay y Yappy en Cloudflare (**nunca por el chat**), el programa de pruebas de Yappy y la compra de
  ensayo, la política de privacidad (Google/Yappy), las cifras de la comisión web, el tratamiento contable y el «sí» a la voz profesional.
- **Resultado de la batería y de RV7:** (se anota abajo al terminar).

### 2026-11-20 (Yappy directo, segunda revisión independiente RV6): sus hallazgos H1–H10 arreglados o documentados, más cuatro retoques que salieron de probar el botón real. En `local/yappy-fix` (sobre `local/yappy`), SIN unir a la rama de trabajo y SIN desplegar

El revisor independiente atacó `96bbd48` y dijo: unir y subir a staging apagado, sí; encender en prueba, sí con una condición (H1); cobrar de verdad, no
todavía (H2, H3, H5, H6). Todo eso está hecho (detalle y tabla en [YAPPY.md](YAPPY.md) §14), y se sumó lo que salió de probar el componente
**real** de Yappy en Chrome (rama `local/yappy`, ya unida aquí). Cada arreglo con su prueba, y **cada prueba se comprobó rompiendo el arreglo a
propósito** (mutaciones en `scratchpad`).

- **Dinero (H2, H3):** nunca un segundo cobro. Un aviso `E` sobre un pedido que ya tiene dinero por otra vía (cobro a mano de Caja, otro cobro en
  línea) o que está **cancelado** va a revisión humana, con su alerta y un mensaje honesto a la clienta (no «Confirmamos tu pedido»). El
  pendiente «sin aviso» se cierra solo cuando llega el aviso. **Política única para Caja:** abrir Yappy Comercial y, si el dinero entró,
  pulsar **«Confirmar que el dinero entró»** en «Pagos con Yappy» (mismo camino que el aviso, un solo cobro, queda quién y cuándo); **no** registrar el
  cobro a mano. El pendiente, la Guía y YAPPY.md §3.4 dicen lo mismo. El apartado que vence por la noche **salta** (no anula) un pedido con un cobro de
  Yappy abierto de menos de 15 minutos, y **su fecha de vencimiento ya no se borra** (la tercera vuelta, RV7, R7-2: antes sí se borraba).
- **Privacidad (H5):** el celular de Yappy, el id de Yappy y la huella son de Caja y superiores **a nivel de campo**; la nota del pedido ya no lleva
  el celular de Yappy. **H4:** la lista exacta de dominios que carga el botón y un borrador de párrafo **sin aplicar** están en YAPPY.md §16 para que la
  dueña decida; el texto legal no se tocó.
- **Aviso (H6) y staging (H1):** el dominio del aviso se normaliza (`http://`, mayúsculas, `:443`, barras) sin dejar pasar uno ajeno (batería de
  813,375 candidatos: 503 aceptados, 0 ajenos); un aviso rechazado deja en el registro el dominio que llegó y el declarado, y el pendiente ya no dice
  «Yappy no avisó» si sí avisó. `YAPPY_URL_BASE` (staging la fija en `edge/wrangler.jsonc` con `https://dcasa-staging.dcasapty.workers.dev`; Odoo la
  ignora en producción) hace que el aviso llegue a staging: **comprobar con el `curl` de YAPPY.md §7 B** y ver si Yappy acepta esa `ipnUrl`.
- **Topes y botón (H7, H8):** el tope de 5 cobros por pedido es estricto en paralelo; Enter mantenida y varios clics no abren más cobros; pruebas que
  matan las dos mutaciones que sobrevivían (`eventSuccess` a otra página y el host de producción roto en el JavaScript).
- **Retoques del botón real:** el gris `dark` se mantiene oscuro con el ratón encima (contraste 6.48:1 y 5.41:1 al pulsar, antes 2.44:1); en «revisión»
  la pantalla de estado no ofrece «Intentar de nuevo»; con un cobro pendiente de menos de 5 minutos de la propia sesión, `/shop/cart` y `/shop/payment`
  mandan a `/payment/status`; aviso del navegador (`beforeunload`) solo mientras hay un intento vivo.
- **Pruebas (conteos exactos, base nueva con los 32 módulos, `scripts/test.sh`):** 1,730 pruebas (Odoo cuenta subpruebas): `dcasa_pago_yappy` 339,
  `website_dcasa` 496, `dcasa_pago_tilopay` 347, `dcasa_contabilidad` 187, `dcasa_guia` 97, `dcasa_base` 389, `dcasa_comision_web` 379; 0 rojas y 2
  errores de Chrome que pasaron al repetirlas solas (`website_dcasa test_pago_celular`, intermitente con y sin Yappy, y la de «atrás» de Yappy, que
  ahora aguanta el instante en que la página cambia: las 23 de navegador de Yappy en verde). Las de concurrencia real (opt-in): 4 de 4. Borde: **319**
  (317 + 2) y `typecheck` limpios; `ruff check addons` limpio.
- **Falta (no es de código):** compra de ensayo contra el Yappy real y las respuestas por escrito de §15; que la dueña decida la política de privacidad
  (§16); su «sí» a las capturas (cambio visual); conciliar a diario desde el primer cobro y la comisión (contadora); revisar a Juan (§11).

### 2026-11-20 (Yappy directo): el Botón de Pago de Yappy Comercial en la tienda, y «qué compró cada persona». En su propia rama (`local/yappy`), SIN unir a la rama de trabajo y SIN desplegar: espera el «sí» de la dueña a las capturas

**Nada de esto está en producción ni en la rama de trabajo.** Es un módulo nuevo, `dcasa_pago_yappy` (ver [YAPPY.md](YAPPY.md)), hermano
de Tilopay, que cobra con el **Botón de Pago de Yappy Comercial** sin sacar a la clienta de la tienda. Trae un cambio visual (la fila
«Yappy» del pago con su campo de celular y el botón de Yappy, y el bloque «Qué compró» en el pedido), así que por la regla del
2026-11-20 se hicieron capturas antes/después (computadora 1440×900 y celular 390, datos inventados, el botón de Yappy es un
**sustituto** con su aspecto documentado) y **no se une ni se despliega hasta su «sí»**.

- **Qué hace:** la clienta escribe su número de Yappy, toca el botón y aprueba en su app. **Solo el aviso firmado de Yappy** (HMAC-SHA256
  en tiempo constante, y el dominio nuestro comprobado **antes** del hash) paga el pedido; lo que diga el navegador no decide nada. Cada caso
  raro (aviso repetido, `R` tras `E`, pago a un cobro ya cancelado, pedido que cambió de total, entorno distinto) termina en un estado
  explicado y, si entró dinero que no cuadra, en **revisión humana** (nunca se paga solo). Si el aviso no llega, a los 15 minutos
  queda un pendiente para Caja (Yappy no tiene consulta de estado).
- **Nace apagado y sin publicar;** las claves solo en Cloudflare (`YAPPY_ID_COMERCIO` y `YAPPY_CLAVE_SECRETA` secretos; `YAPPY_DOMINIO` y
  `YAPPY_ENTORNO` normales; staging fijado en `prueba`). Cuando se ofrece, **reemplaza al «Yappy» manual** de siempre (la tienda lista
  métodos, no proveedores: método propio `yappy_directo`, también llamado «Yappy»), y el cobro cae en el mismo diario «Yappy».
- **Lo que pidió la dueña, «que el equipo vea con claridad qué compró cada persona»:** un bloque «Pago, entrega y origen» arriba de las
  líneas del pedido; una pantalla «Pagos con Yappy» con la tabla de lo que compró (producto y modelo, cantidad, precio, descuento); una
  nota interna en el pedido al entrar el pago; y un pendiente para Caja con el mismo detalle si el aviso no llega. La orden de Yappy empieza
  con el número del pedido, así que el reporte de Yappy Comercial lleva directo al pedido. Sin canal nuevo ni datos del cliente fuera de Odoo.
- **Pruebas (conteos exactos, `scripts/test.sh` en base nueva):** `dcasa_pago_yappy` **208 pruebas, 0 rojas**, con todos los módulos
  instalados (205 corren siempre; 3 de concurrencia real son opt-in con `DCASA_PRUEBA_CONCURRENCIA=1` y, con la variable, pasan);
  `website_dcasa` 382, `dcasa_pago_tilopay` 241, `dcasa_contabilidad` 145 (en verde; 3 de `website_dcasa` piden `dcasa_tienda_borde`
  y pasan con todos los módulos), `dcasa_guia` 81 y `dcasa_base:TestPermisosVendedora` 9 en verde; borde **317** (299 + 18 nuevas) y
  `typecheck` limpios; `ruff check addons` limpio. Las pruebas encontraron dos cosas reales: el menú de «Pagos con Yappy» lo veía la
  vendedora (lo atrapó una guardia de `dcasa_base`) y el controlador del aviso se tragaba el error de concurrencia de PostgreSQL
  (daba 500 en vez de dejar que Odoo repita la petición).
- **Lo que decidí yo (y va en el informe):** método propio `yappy_directo` y retirar al manual en vez de dos filas «Yappy»; reutilizar el
  diario «Yappy» que ya existía; bloqueo de espera (no `SKIP LOCKED`) para no perder un aviso; guardar la orden de Yappy y confirmarla antes
  de llamar a Yappy; 403 sin motivo para un aviso que no cuadra y 500 para un fallo nuestro; aceptar 16 maneras de escribir nuestro
  dominio (Yappy no documenta cómo lo devuelve) en vez de «sin https ni www ni barra»; los ayudantes de Tilopay copiados, no compartidos.
- **Trampa nueva, importante:** `--test-tags /dcasa_pago_yappy` **no corre ninguna prueba** (la expresión regular de Odoo toma «py» por un
  archivo). `scripts/test.sh` ya lo corrige; mirar siempre el conteo de pruebas (CONTEXTO_AGENTICO).
- **Falta:** el «sí» de la dueña a las capturas; la revisión independiente (es dinero); el acceso al programa de pruebas de Yappy
  (`botondepagoyappy@bgeneral.com`) y las preguntas de [YAPPY.md](YAPPY.md) §8; una compra de ensayo; conciliar a diario contra Yappy Comercial;
  la contadora decide la comisión de Yappy (no está modelada); revisar a Juan al encender (YAPPY.md §11, no se tocó).

### 2026-11-19 y 2026-11-20: «Forma de pago» en facturas, ventas por día, carrusel y Andrés ampliado, Tilopay y la comisión web. En la rama de trabajo, probado, SIN subir (producción sigue en `d2ba8caf`)

**Nada de esto está en producción todavía.** Todo vive en `claude/merge-rama-to-main-ty3koz` (cada pieza en su rama
local `local/*`, unidas). Seis piezas hechas en paralelo, cada una con su **revisión adversarial independiente** (tres
vueltas la de Tilopay) y las pruebas del revisor copiadas al módulo sin debilitarlas. Orden de salida pensado: primero lo que no mueve
dinero, luego Tilopay (nace **apagado**), y la comisión **sin versión de reglas** (solo mide; nadie cobra nada) hasta que
Gerencia ponga cifras y la contadora diga cómo se trata.

- **Facturas** (`local/facturas`, `5405fc0a`): columna, filtro y «agrupar por» de **Forma de pago** (el diario de cada cobro;
  «Nota de crédito»; «Sin pago registrado» si Odoo la da por pagada sin pagos), y **Exportar a Excel** para Gerencia, que
  baja solo `account.move`, sus líneas, `account.payment`, `sale.order` y sus líneas (los administradores, todo). El xlsx escribe
  los textos como texto (nunca fórmula). Revisión: 6 hallazgos (idioma del texto guardado, fórmulas en el xlsx, exportar de
  más, columna ambigua, vistas de proveedor, calidad de pruebas), todos arreglados.
- **Ventas por día** (`local/ventasdia`, `378d2314`): una tarjeta «Cobrado por forma de pago» con **Día / Semana / Quincena /
  Mes** sobre la lista, `dcasa.tablero.cobros_del_periodo`, y las cifras **suben animadas** en todas las pantallas (`useCifrasQueSuben`).
  «Cobro» sigue teniendo una sola definición (`_dominio_de_cobros`, ahora solo clientes).
- **Portada y Andrés** (`local/retoques`, `58122eb1`): los **segundos del carrusel** los define Gerencia (3 de fábrica, de 2 a 15)
  en un modelo propio `dcasa.portada.ajustes`, **sin ningún permiso sobre `website`** (la revisión halló que escribir en `website`
  le abría a Gerencia, como superusuario, las acciones de servidor del sitio sin grupo); la vitrina pública tiene caché de
  60 s; el chat de **Andrés abre ampliado en escritorio** (≥ 1024×600, sin puntero táctil; la preferencia se recuerda).
- **Tilopay** (`local/tilopay`, `588c6363`, módulo `dcasa_pago_tilopay`): tarjeta, Yappy y más desde la tienda y el portal.
  Nace apagado y sin publicar; las claves viven solo en Cloudflare (`TILOPAY_API_KEY`, `TILOPAY_API_USER`,
  `TILOPAY_API_PASSWORD`; la variable `TILOPAY_ENTORNO`, «prueba» primero). 241 pruebas de Odoo, 299 del borde. Tres vueltas del
  revisor: tope global de llamadas a la vez (la tienda ya no se cae si Tilopay tarda), cobro que no cuadra con el pedido → revisión
  humana (nunca se paga sola), «Modo de prueba» en producción solo para el equipo. **Antes de cobrar de verdad** (lista en
  `docs/TILOPAY.md` §9.1): registrar el aviso `https://dcasapty.com/payment/tilopay/webhook` con Soporte, preguntar la vigencia de
  la página de pago, conciliar a diario contra el panel de Tilopay y las verificaciones de siempre. Todo se probó con un
  Tilopay simulado: **falta una compra de ensayo con la cuenta de pruebas de Tilopay**.
- **Comisión por ventas del sitio web** (`local/comision`, `766ee8b8`, módulo `dcasa_comision_web`): % fijo sobre las ventas del
  sitio (sin meta) y tarifa fija aparte, a empleados de Nómina elegidos por Gerencia, libro inmutable, reglas con versión
  hacia adelante, liquidación de periodo libre (quien cobra no aprueba lo suyo), no es salario. Gerencia respondió ocho preguntas y
  cuatro casos (2026-11-19 y 20; están en `docs/PLAN_COMISION_WEB.md`): VEN paga al dueño del enlace **y** cuenta para el sitio; la
  cotización armada por Juan cuenta; Andrés ya no cuenta siempre (si una vendedora atendió el chat de Juan en 30 días, no cuenta);
  las vendedoras nunca reciben nada por lo online. Primera revisión: 4 bloqueantes (origen forjable, aprobar lo propio editando la
  ficha, doble pago por concurrencia, dos cortes de fecha), 4 importantes y menores; todos arreglados. **Segunda revisión: en curso.**
- **Anotado, no hecho:** factura de emergencia sin conexión (un solo archivo HTML) en el issue
  [#129](https://github.com/dcasapty/D_Casa_new_word/issues/129).

**Lo que decidí yo (y se le dijo):** el permiso de exportar de Gerencia se limita por modelo (no «todo»); los segundos del carrusel
van en un modelo aparte; Tilopay nace apagado; la comisión sale sin cifras.

**Sigue:** batería completa sobre la rama, segunda revisión de la comisión, y subir por la receta (§3); Tilopay a staging con
claves de la cuenta de pruebas de Tilopay (no pasan por el chat); la contadora decide cómo se trata la comisión y el diario
«Tilopay» (se crea al desplegar aunque el proveedor siga apagado); confirmar que `web.json.enabled` no está puesto en producción.

### Entradas anteriores (una línea cada una; el texto completo en [historico/BITACORA_ANTERIOR.md](historico/BITACORA_ANTERIOR.md))

- **2026-11-17 (3) y 2026-11-18:** la segunda entrega completa en producción (CI/CD 380 y Juan 29)
- **2026-11-17 (2):** la portada nueva en producción (CI/CD 377), el hero como fondo en movimiento
- **2026-11-17:** la pantalla «Armar combo», tres arreglos de Socios y del chat, y los parches de IA de Juan
- **2026-11-16 (3):** el Black Friday en producción (Desplegar 77 y Juan 28)
- **2026-11-16 (2):** todo el plan Andrés, voz y portada subido a la rama, incluso lo que quedó a medias (traspaso a otra cuenta)
- **2026-11-16:** Black Friday y «Andrés» listos en la rama sin subir (pausa por límite de uso); plan de la ronda siguiente
- **2026-11-15 (3):** bandas en azul noche y pie claro, menú sin «Escríbenos», contacto y el carrito en el chat, en producción (Desplegar 76); Black Friday y «Andrés» en la rama
- **2026-11-15 (2):** portada v3 (paleta, espaciado, categorías y carriles en una fila, carrito como ícono, chat de vidrio), en producción (Desplegar 75)
- **2026-11-15:** alternativas para Messenger e Instagram sin la revisión de Meta (OpenReply y 14 repos más); solo investigación, ningún cambio
- **2026-11-13 (2) y 2026-11-14:** avisos de Telegram ordenados, lote 1 de la web, «Busca con una foto», ícono de Brian y horario (Desplegar 71 y Juan 25); Brian de la tienda y lote 2 de la web (Desplegar 72 y Juan 26); la burbuja que cambia con el scroll (Desplegar 73); el 15, Brian siempre activo de noche (Juan 27 y Desplegar 74), en producción
- **2026-11-13:** Juan ya no dice «no lo manejamos» de lo que no está publicado (Desplegar 69 y Juan 23) y
  responde comentarios de Instagram y Facebook, apagado (Desplegar 70 y Juan 24), en producción
- **2026-11-12:** Juan cotiza envíos con la promoción, reparto justo de chats y Costos de IA con «Pagar», en
  producción (Desplegar 68 y Juan 21); se descubrió que Messenger e Instagram no les llegan a los clientes
- **2026-11-11 (3):** Inicio nuevo, el celular al entrar, la caja del chat, entregas = Bodega, «Más datos» y modo oscuro, en producción (Desplegar 65, 66 y 67)
- **2026-11-11 (2):** auditoría visual del panel; 21 arreglos en producción (Desplegar 64); propuesta 2 del Inicio
- **2026-11-11:** versión estable 4; Instagram con fotos confirmado; enlace de choferes encendido; cierre de semana
- **2026-11-10:** WhatsApp 131070 RESUELTO («redireccionar conversación» a D'CASA Juan); Juan pide el control y anota todo
- **2026-11-09 (tarde y noche):** enlace para choferes; «Colchones» abre WhatsApp; Messenger conectado; WhatsApp bloqueado por Meta (131070)
- **2026-11-09:** «No llegó» por el pago de Meta (131042); preguntas sin respuesta para las vendedoras; videos con voz
- **2026-11-07 (3):** Camila: «Abrieron» y «Tocaron» en 0; remitente propio de las campañas y aviso de Resend, en producción
- **2026-11-07 (2):** issues #24 (Juan) y #25 (Conversaciones), lo que quedaba, en producción.
- **2026-11-07 (1):** citas, reenviados, reacciones y palomitas en el chat, en producción.
- **2026-11-06 (9):** Camila etapa 1b: la lista de las novedades crece sola.
- **2026-11-06 (8):** «Ver más» en la foto del catálogo y Dependabot, en producción.
- **2026-11-06 (7):** la pantalla de Sofía.
- **2026-11-06 (6):** Brian al día.
- **2026-11-06 (5):** Camila etapa 2 («a lo grande, todo conectado con todo»), en producción.
- **2026-11-06 (4):** Camila, la asistente del mail marketing (módulo nuevo `dcasa_camila`, etapa 1).
- **2026-11-06 (3):** la varita mágica («Sugerir») escribe siempre, o dice por qué y deja reintentar.
- **2026-11-06 (2):** la calculadora de envíos en el menú Envíos (módulo nuevo `dcasa_envios`).
- **2026-11-06 (1):** limpieza y mantenimiento; WhatsApp guarda antes de contestar; Camila (diseño).
- **2026-11-05 (4):** «Guardar y responderle».
- **2026-11-05 (3):** Sofía baja con scroll; «Guarda sus datos».
- **2026-11-05 (2):** Sofía, la asistente del CRM (módulo nuevo `dcasa_sofia`).
- **2026-11-05:** tasa de cierre en el Resumen de Juan; idea del agente del CRM.
- **2026-11-04:** tarifas de envío (propuesta, en pausa) y clientes repetidos (buscar por celular, «Es esta persona»).
- **2026-11-03 (tarde y noche):** tres paneles en el Inicio, CRM al chat, vendedoras activas, notas de voz y fotos.
- **2026-11-02 (tarde) y 2026-11-03 (madrugada):** Juan en el WhatsApp de la tienda, medios en el chat, origen y cotizaciones que vencen.
- **2026-11-02:** Valor del inventario y cobrado por forma de pago.
- **2026-10-27 (tarde):** «Rastrear inventario» bloqueado por la regla del motivo del ajuste; motivo del sistema y
  Desplegar 32 (PR #65).
- **2026-10-26 (noche) y 2026-10-27:** traslado de `dcasapty.com` al Cloudflare de D'CASA (Desplegar 29 a 31, PR #64) y
  correo con Resend (`info@` reenviado al Gmail de la empresa).
- **2026-10-23 (tarde):** lentitud resuelta (el Inicio y el panel de Bodega ya no miran el pago factura por factura),
  reintento del borde ante «Network connection lost», nota de entrega sin repetidos y scroll de Marketing (Desplegar 27,
  PR #62); combos cama + colchón con el descuento en su renglón y los 4 descuentos aprobados (Desplegar 28, PR #63); la
  dueña creó los diarios Visa, Mastercard, American Express, Clave y KrediYa y archivó «Tarjeta» y «Punto de venta BN».
- **2026-10-23 (madrugada):** datos limpios en producción: nombres en formato título para el cliente, productos repetidos,
  costo cerrado, clave de descuento por Telegram y abonos por vencer (Desplegar 26, PR #61). Desplegar 25 no tocó
  producción: Odoo estaba apagado (503; causa sin confirmar).
- **2026-10-22 (noche):** la tanda del 22 oct en producción (Desplegar 24, PR #60): panel de Bodega, Reponer con tiempo de
  llegada, ventas por día, app Marketing, combos, teléfono fijo, mermas y alertas de bodega, adelantos, comprobante de
  planilla y ZIP de comprobantes.
- **2026-10-22:** la dueña personalizó la pantalla de entrada de Cloudflare Access y confirmó que la cámara se ve en su
  iPhone; tanda grande en ocho ramas.
- **2026-10-19:** la cámara del lector se pinta en un lienzo (Desplegar 23, PR #59); las vendedoras cotizan y no facturan
  sueltas, la cámara se ve y Compras › Reponer (Desplegar 22, PR #58); las 14 preguntas que faltaban, para el jefe.
- **2026-10-18:** ticket promedio y unidades por tipo (Desplegar 21, PR #57); Ajustes se guarda, Inicio de Gerencia sobre
  facturas y reglas contables de la gerencia (Desplegar 19, PR #55); `/master` con diagnóstico, «Iniciar sesión» a Mi
  cuenta, documentación para replicar y Meta apagada (Desplegar 20, PR #56); respuestas I1–L8 del jefe.
- **2026-10-17:** barra del celular y menú con esquinas suaves (Desplegar 18, PR #54); abonos, Mi cuenta, celular y correo
  obligatorios, comparador de ventas y correos apagados (Desplegar 17, PR #53); comparación con el mes pasado y cámara del
  Escáner (Desplegar 15); 17 decisiones de la dueña; permisos de vendedoras y Meta en sus ramas.
- **2026-10-16:** incidente 1 (las Etapas 1 y 2 rompieron el Inicio; arreglo: la imagen sabe su commit y la salud es
  estricta, Desplegar 9); versiones estables 1 y 2; Desplegar 10 a 13 (Etapa 3, Inicio con cotizaciones arriba, bono por
  meta, pedidos repetidos, meta de la vendedora); decisiones sobre Juan; regla de revisión adversarial.
