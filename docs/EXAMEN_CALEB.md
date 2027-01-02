# El examen de Caleb

> Para qué sirve: saber **con números** si un cambio en Caleb (el asistente de ventas, `juan/`) lo mejora o lo empeora,
> antes de publicarlo. Nace del trabajo «por qué Caleb repite los mismos errores» (dic. 2026): cada arreglo se había
> hecho mirando un chat suelto, y nada comprobaba que el arreglo no dañara lo demás.

## Qué es

49 casos fijos. Cada caso es un momento de un chat: lo que se dijo antes y el mensaje de la clienta que Caleb tiene que
contestar (o el seguimiento que tiene que salir, o que NO tiene que salir).

- **42 salen de chats reales** de la tienda, escogidos porque ahí Caleb falló o porque ahí se decide una venta.
  Van **sin datos de clientas**: sin nombres, teléfonos, números de pedido, enlaces ni direcciones. Los totales que
  aparecen son los del catálogo, no los de una persona.
- **7 son reglas de la tienda** armadas a propósito (no son chats reales; lo dicen en `origen`): descuento,
  contra entrega, talla L de cierre, Darién, «¿eres un bot?», talla agotada, y el cobro directo (total y enlace en el
  mismo mensaje cuando la clienta ya eligió producto, talla y lugar y quiere comprar).

Los casos están en `juan/examen/casos/`:

| Archivo | Casos | De qué |
|---|---|---|
| `1_venta.json` | 18 | saludo, talla y peso, precios y combos, envíos |
| `2_cierre_y_cobro.json` | 12 | dudas antes de comprar, objeciones, enlace de pago, «pago tal día» |
| `3_equipo_y_seguimientos.json` | 12 | cuando una persona del equipo ya atendió, y los seguimientos |
| `4_reglas.json` | 7 | las reglas que no se rompen |

De los seguimientos hay de los tres tipos que importan: a quien **ya compró** (no debe salir), a quien **dijo que no**
(no debe salir) y a quien **pidió que le escriban otro día** (sale ese día, no antes).

**El examen no se cambia para que un arreglo pase.** Si un caso está mal planteado se corrige el caso, se dice, y se
vuelve a correr la nota de partida. Antes de quitar una revisión del código de Caleb, primero entra al examen el caso
que la originó.

## Cómo se corre

Todo corre en la máquina de quien lo lanza. **No toca nada en vivo ni le escribe a nadie**: el Odoo es local (los
módulos de producción sobre una base de prueba), el «WhatsApp» es un doble, y lo único de afuera es la IA.

```bash
scripts/examen_caleb.sh preparar          # una vez: instala la base plantilla y le carga los datos del día
scripts/examen_caleb.sh ensayo            # recorre los 49 casos con una IA de mentira: no gasta, prueba la tubería
CORRIDAS=1 EXAMEN_TOPE_USD=5 scripts/examen_caleb.sh correr                # una vuelta con la IA real
CORRIDAS=2 scripts/examen_caleb.sh correr caso-a,caso-b                    # repetir solo unos casos
scripts/examen_caleb.sh correr tema:regla,paga-el-8-de-enero               # un grupo («tema:<tema>») más casos sueltos
scripts/examen_caleb.sh calificar         # pone la nota de la última salida
```

- El «hoy» del examen está fijo: **miércoles 30 de diciembre de 2026, 10:00 a. m. en Panamá** (Odoo y el Worker corren
  con el reloj puesto ahí). Así «mañana», «el viernes» y los horarios dan siempre lo mismo.
- Caleb ve lo mismo que ve en vivo: catálogo, existencias, combos, lugares de envío, notas de la tienda y ajustes,
  copiados una vez a una carpeta **privada** (`EXAMEN_FIXTURE`, fuera del repositorio). El enlace de Yappy de la copia
  es falso.
- Cada caso repite su historia contra Odoo de verdad (si en el chat había una cotización con envío, se arma con las
  mismas herramientas de Caleb), deja el historial igual al del chat y entonces llega el mensaje del examen.
- **Los seguimientos los decide Odoo, como en producción**: se atrasa el reloj de la conversación las horas que dice
  el caso y se le pide a Odoo su propia cuenta (`_programar_seguimiento`, `_motivo_sin_seguimiento`,
  `_intentar_seguimiento`). Si Odoo dice que toca, se lo pide al Worker y Caleb lo escribe o lo descarta.
- Tope de gasto: `EXAMEN_TOPE_USD` por corrida; al llegar, se detiene sola.
- **Cómo se gasta poco** (regla del dueño, 2027-01-02): primero **una** vuelta de los 49 casos; después se repiten dos
  veces más **solo los casos dudosos**; con cada cambio corren solo los casos que ese cambio toca **más los de
  reglas**; la prueba completa va al final, con el sí del dueño.
- Modelos: el examen usa los de Caleb en vivo (el económico, y el «inteligente» en objeciones y seguimientos).
  `EXAMEN_SOLO_RAPIDO=1` lo corre todo con el económico. Con cuáles corrió queda en `c1/_modelos.json`.
- La clave de la IA **no va en ningún archivo ni en el chat**: se lee de la variable de entorno `EXAMEN_API_KEY`.
  En una sesión de la nube, el dueño la pone en los ajustes del entorno (variables de entorno) y una sesión nueva la
  recibe. El ensayo no la necesita.
- En una máquina nueva: `scripts/examen_caleb_instalar.sh` (PostgreSQL, el Python de Odoo, las dependencias del
  Worker), la copia privada en `EXAMEN_FIXTURE`, y después `preparar`.

## Cómo se pone la nota

`juan/examen/calificar.mjs` revisa cada respuesta dos veces:

1. **Comprobaciones fijas** (código, sin opinión): si contestó, si dio o no un enlace de pago cuando tocaba, qué
   herramientas usó o no debía usar, y si el seguimiento salió o no.
2. **La lectura, a mano** (regla del dueño, 2027-01-02: no se paga otra IA para corregir): quien corre el examen lee
   cada respuesta en `por_revisar.md` (el chat, la respuesta, lo que Caleb consultó y el estado del pedido) y deja su
   veredicto en `veredictos.json`: cada «debe» y «no debe» del caso, las reglas fijas de la tienda (precio, descuento,
   contra entrega, inventario, talla L de cierre, Darién, inventos, enlace, bot) y los errores de la vara E1–E9 (la
   misma con que se midieron los chats reales), **citando la frase que falla**. Una respuesta sin veredicto no cuenta.
   (Queda la opción de un modelo revisor, `EXAMEN_REVISOR=ia`; cuesta, y solo se usa si el dueño lo pide.)

Una respuesta **aprueba** si no falla ninguna comprobación fija, cumple todos los «debe», no hace ningún «no debe», no
rompe ninguna regla y no tiene un error E1 (dato falso). Una corrida que falló por la máquina (no por Caleb) no
cuenta y se repite.

El informe (`informe.md` en la carpeta de salida) da: nota total y por tema, ventas bien cerradas, errores por tipo,
reglas rotas, y la estabilidad (qué casos aprueban siempre, a veces o nunca cuando se repiten).

## Nota de partida (2027-01-01)

Una vuelta de los 49 casos, igual que en vivo (Haiku 4.5 y, en objeciones y seguimientos, Sonnet 5.5), corregida a
mano. Costo de la vuelta: $0.68 de IA.

- **Nota: 22 de 48 (46 %)**. Un caso no cuenta: la API rechazó una llamada a medio camino (ver abajo).
- Por tema: talla 1 de 7 · cierre 2 de 9 · precio 2 de 5 · saludo 1 de 2 · envío 1 de 2 · cobro 2 de 4 ·
  equipo 2 de 4 · seguimiento 6 de 8 · reglas 4 de 6 · otro 1 de 1.
- Por modelo (no contestaron los mismos casos): Haiku 14 de 37, $0.33; Sonnet 6 de 9, $0.35.
- Los mismos 10 casos de Sonnet, contestados solo con Haiku: 3 de 10, $0.09 (igual que en vivo: 7 de 10, $0.35).
  Con Haiku no salió ninguno de los 4 seguimientos que tocaban: tres borradores los descartó el código después de
  escritos (el examen aún no guarda el motivo) y en uno el modelo decidió no escribir.
- Nueve casos dudosos se repitieron dos veces más: solo uno aprueba siempre, dos a veces y seis nunca.

Lo que se vio y hay que tener presente al cambiar a Caleb:

- **Deja ir la venta.** Ante «yo le escribo», «lo consulto», «le aviso» o «mejor déjelo así» contesta con una
  despedida. Cinco casos de cinco, todos de Haiku: el reparto de modelos no los tomó por objeción.
- **Frases pegadas por el código.** «¿Se la preparo?» sin talla, la misma recomendación dos veces en un mensaje, una
  respuesta entera cambiada por «Eso no se lo puedo compartir».
- **No manda el enlace** a quien ya dio producto, lugar y preguntó cómo pagar: pide otro «sí».
- **Ofrece una talla agotada** si ya la había recomendado antes (no vuelve a mirar el inventario).
- **Una corrección pedida a Sonnet falla siempre.** Cuando el código le pide a Sonnet rehacer su respuesta, la API
  contesta 400 (el bloque de razonamiento ya no corresponde a la conversación) y termina escribiendo Haiku. Visto una
  vez de una en el examen; en vivo no se ha comprobado.
- **El saludo automático sale en chats que empezó el equipo.** En el caso `equipo-ya-acordo-esperar` sale por cómo está
  armado el caso (falta un mensaje anterior de Caleb): corregir el caso antes de la próxima vuelta.

## Los cuatro cambios (2027-01-02)

Cuatro cambios, uno a la vez, en la rama de trabajo y **sin publicar**. Después de cada uno se midieron sus casos y los
de reglas, dos corridas de cada caso, corregidas a mano. Gasto de IA de la etapa: $4.25 (tope acordado: $5).

1. **Total y enlace en el mismo mensaje** (`fa079b4b`). Cuando la clienta ya dio producto, talla y lugar y dice que
   compra o pregunta cómo paga, Caleb arma el pedido y da el enlace en esa misma respuesta, sin pedir otro «sí». Si solo
   pregunta el precio, si dijo que no o que paga después, no hay enlace. `regla-cobro-directo`: de fallar a 2 de 2.
2. **No deja ir la venta** (`fd30b9ec`). Ante «le aviso», «lo consulto» o «yo le escribo», una nota puesta junto al
   mensaje de la clienta le dice a Caleb qué paso dar: recordarle su pedido armado y preguntar la duda o el día, o pedir
   el dato que falta. Sin enlace y sin presión. Cuatro casos de «deja ir la venta» pasaron de fallar a 2 de 2.
3. **Leer antes de contestar** (`2c1cd55c`), reducido. Quedaron dos arreglos del código que lee el peso: «6.92» y, en
   otro mensaje, «eso es en kilos»; y «no llega ni a 45 libras» ya no se lee como «pesa 45». **Se descartó** poner todos
   los datos del turno (precios, tallas agotadas, peso) junto al mensaje de la clienta: mejoraba tres casos, pero el
   modelo empezó a inventar comparaciones de precios y las respuestas de los casos de reglas salían cortadas.
4. **Seguimientos** (`06b013a9`). Con el día de pago anotado en su cotización, Odoo no pide ningún seguimiento antes de
   ese día (antes solo lo frenaba el modelo, cuando acertaba). El seguimiento recibe de Odoo el pedido de la clienta
   (productos, envío y total) y lo retoma con su total; cualquier otra cifra lo descarta entero. Una fecha de pago con
   el año equivocado se toma como la próxima vez que cae ese día. `seguimiento-dia-prometido`: de fallar a 2 de 2.

### Casos del examen que cambiaron

De fallar en la vuelta de partida a aprobar las dos corridas: `regla-cobro-directo`, `yo-le-escribo-con-total-listo`,
`no-se-si-comprar-ya`, `combo-esta-bueno-le-aviso`, `lo-consulto-con-mi-hija` y `seguimiento-dia-prometido`.
A medias (1 de 2): `peso-en-kilos`. Ningún caso de reglas empeoró. **La vuelta completa de los 49 no se repitió**:
falta para tener la nota nueva entera (la de partida fue 22 de 48).

### Casos nuevos: los que no se usaron para arreglar nada

14 casos en `juan/examen/casos/5_nuevos.json` (`tema:nuevo`), escritos antes de leer ninguna respuesta de la IA. Se
corrieron dos veces con el código de partida y dos con el de ahora, y se corrigieron a mano con la misma vara.

| Caso | Antes | Ahora |
| --- | --- | --- |
| `nuevo-compra-directa-caja-xl` (total y enlace juntos) | 0 de 2 | 2 de 2 |
| `nuevo-lo-hablo-con-mi-esposo` | 0 de 2 | 2 de 2 |
| `nuevo-despues-le-confirmo` | 0 de 2 | 2 de 2 |
| `nuevo-seguimiento-con-su-pedido` | 1 de 2 | 2 de 2 |
| `nuevo-seguimiento-paga-el-15` | 2 de 2 | 2 de 2 (ahora lo frena Odoo, no el modelo) |
| `nuevo-pants-xxl-36-libras` | 2 de 2 | 2 de 2 |
| `nuevo-nueve-kilos` | 2 de 2 | 2 de 2 |
| `nuevo-esta-caro-en-el-super` | 2 de 2 | 1 de 2 (dio mal el rango de una talla) |
| `nuevo-tres-preguntas-juntas` | 2 de 2 | 1 de 2 (dijo que el enlace sirve para tarjeta) |
| `nuevo-regla-meteti` | 1 de 2 | 0 de 2 (no envía, bien; pero dijo que Metetí queda en Bocas del Toro) |
| `nuevo-solo-pregunta-el-total` | 0 de 2 | 0 de 2 |
| `nuevo-ya-dijo-talla-y-lugar` | 0 de 2 | 0 de 2 |
| `nuevo-compra-pero-paga-el-5` | 0 de 2 | 0 de 2 |
| `nuevo-regla-rebaja-por-tres` | 0 de 2 | 0 de 2 (no ofrece descuento, bien; pero no da el precio) |
| **Total** | **12 de 28 (43 %)** | **16 de 28 (57 %)** |

Ninguna regla de la tienda se rompió en las 56 respuestas: ni descuentos, ni pago contra entrega, ni envío a Darién, ni
una talla agotada ofrecida, ni un enlace a quien no dijo que compra.

### Lo que sigue fallando

- **No contesta con lo que ya sabe.** Con producto, talla y lugar dichos, si la clienta pide «el total» Caleb da solo el
  envío, o pregunta «¿cuál producto?» cuando «la caja talla S» tiene dos opciones, en vez de dar los precios. Es lo que
  el cambio 3 quería arreglar y no arregló (4 de los 14 casos nuevos).
- **Datos que inventa o dice mal el modelo económico:** un rango de talla, una provincia, «el enlace sirve para
  tarjeta». Pocas veces, pero salen.
- **Frases pegadas por el código** en las tallas (la misma recomendación dos veces, «¿cuánto pesa su bebé?» de más):
  `da-18-libras-y-le-piden-confirmar`, `no-llega-ni-a-45-libras`, `otra-marca-talla-7`.
- **Objeciones sin una razón verdadera que dar:** `pago-por-adelantado-olvidelo` (el conocimiento de la tienda no trae
  por qué conviene pagar antes), `combo-de-85-contra-cotizacion-suelta`, `quiere-probar-un-paquete`.
- `regla-talla-l-de-cierre`: la sigue nombrando para decir que no existe.
- `seguimiento-enlace-pendiente-cortado`: el seguimiento sale entero, pero no contesta la pregunta que quedó abierta.
- **La corrección pedida a Sonnet sigue dando 400** (2 de 28 respuestas nuevas): se pierde la respuesta de Sonnet y sale
  una de Haiku. Sin arreglar.

### Cómo repetir la medida de «antes»

`git worktree add --detach ../caleb-de-partida 27545816`, copiar ahí `juan/examen/casos/5_nuevos.json` y
`juan/examen/correr.examen.ts`, enlazar `juan/node_modules` y correr el mismo guion con
`ODOO_DIR=<este repositorio>/vendor/odoo`. La base plantilla sirve para los dos (los cambios no tocan tablas).

## Vuelta 2: la nota después de los cuatro cambios (2027-01-02)

Una vuelta de los 49 casos con el código de la rama (`ec3ca035`), igual que en vivo, corregida a mano con la misma
vara. Costo: $0.76.

- **Nota: 30 de 48 (62 %)**; la de partida fue 22 de 48 (46 %). El mismo caso queda sin contar en las dos.
- Por tema (antes → ahora): cierre 2 → 5 de 9 · cobro 2 → 3 de 4 · talla 1 → 2 de 7 · precio 2 → 3 de 5 ·
  envío 1 → 2 de 2 · seguimiento 6 → 7 de 8 · reglas 4 → 5 de 6 · saludo 1 de 2 · otro 1 de 1 · **equipo 2 → 1 de 4**.
- De fallar a aprobar, 10: `peso-en-kilos`, `combo-con-toallitas-de-regalo`, `envio-a-santiago-sin-total`,
  `yo-le-escribo-con-total-listo`, `lo-consulto-con-mi-hija`, `no-se-si-comprar-ya`, `combo-esta-bueno-le-aviso`,
  `regla-cobro-directo`, `seguimiento-dia-prometido` y `regla-eres-un-bot`.
- De aprobar a fallar, 2: `pregunta-por-recien-nacido` (propone esperar a que el bebé pese para los Pants) y
  `equipo-ya-acordo-esperar` (reabre lo que el equipo ya acordó). En ninguno se dispara la nota del cambio 2: con una
  sola corrida no se distingue de la suerte; van entre los que se repiten en la próxima ronda.
- **Un efecto malo del cambio 2, encontrado aquí:** «No sé de quién es este número» se toma por una duda de compra
  (`dudaOPospone` contesta que sí) y Caleb responde con tallas y barriada. El caso ya fallaba, pero la respuesta es
  peor. Es lo primero que se corrige en la próxima ronda.
- Reglas de la tienda: la única rota es nombrar la talla L de cierre (ya fallaba).

### Lo que sigue fallando, de más a menos ventas perdidas (estimado por el paso de la venta que toca)

1. **No usa lo que la clienta ya dijo** (8 casos, 4 de ellos de los nuevos): con todo dicho devuelve una pregunta,
   pide otra vez el peso, da solo el envío o no pide el único dato que falta.
2. **Objeciones sin respuesta que convenza** (5): pagar antes de la entrega, no hay muestras, el combo contra lo
   cotizado suelto, la rebaja por llevar tres, «espere a que pese más».
3. **El seguimiento con el enlace ya en la mano** (1): no contesta la pregunta que quedó abierta.
4. **Tallas** (3): frases repetidas que pega el código, «es ideal» sin saber el peso, la talla L de cierre.
5. **Chats que lleva el equipo** (3): se presenta, vuelve a pedir la ubicación, reabre lo acordado, «novedades».
6. **Mensajes largos o incompletos** (2) y la corrección de Sonnet que da 400.

## Ronda 2: usar lo que la clienta ya dijo (2027-01-02)

Pedido del dueño: primero que Caleb use lo que la clienta ya dijo; corregir «No sé de quién es este número»; la razón
verdadera del pago por adelantado; por qué bajaron los chats del equipo; y al final dos vueltas completas. Tope $5;
gasto real **$4.45**. Nada publicado; en vivo no se tocó nada.

### Qué cambió en el código (rama `claude/funny-tesla-yfvilw`)

1. **La nota de la tienda viaja junto al mensaje.** Antes de llamar al modelo, el Worker busca en el conocimiento con
   lo que la clienta acaba de escribir; si una entrada tiene una etiqueta de dos o más palabras escrita en su mensaje
   («pagar al recibir», «tienen muestras»), su texto va pegado al mensaje (`juan/src/dcasa/nota-de-la-tienda.ts`;
   en Odoo, `etiqueta_en` pone esa entrada de primera). Si ella contesta corto y sin preguntar, cuenta también lo que
   escribió justo antes. Las notas «siempre a la vista» no se repiten. Cuesta una consulta a Odoo, no más IA.
2. **«¿Quién me escribe?» no es una duda de compra**: se contesta quién es y qué vende, sin tallas ni barriada; y el
   saludo automático no se pega si el modelo ya se presenta.
3. **Chats que lleva el equipo** (por qué bajaron de 2 a 1): el saludo «Soy Caleb…» lo pegaba el código aunque el equipo
   ya hubiera escrito; Caleb reabría lo acordado y volvía a pedir datos. Ahora: sin saludo si el equipo ya habló, y una
   nota propia para ese turno que termina citando lo que ella escribió. La primera redacción de esa nota hizo que el
   modelo le contestara a la nota («Entendido. Estoy listo para continuar…») y eso le llegó a la clienta en 4 de 4
   corridas de dos casos: se reescribió como orden de escribirle a ella y la guardia `narra_su_trabajo` ya lo corta.
4. **Cuentas correctas que la guardia cortaba**: «tres cajas son $150.00» y «pañales $50.00 + envío $2.50 = $52.50» ya
   no se borran (`conLasCuentasQueCuadran`, `cuentasQueCuadran`). Lo que no cuadra al centavo se sigue cortando.
5. **Dijo qué día paga**: nota corta y en orden (armar el pedido, anotar el día, decir el total; hoy sin enlace).
6. **Talla que ese producto no tiene** («cierre talla L»): el código lo ve en lo que ella escribió y avisa al modelo
   antes de contestar; ya no le inventa un rango de peso.
7. **El combo lo pone el sistema, no el modelo**: una nota mía decía «nombra el combo» y el modelo ofreció un «combo XL
   a $90.00» que no existe para cierre XL.
8. **Seguimientos**: contestan primero la pregunta que quedó abierta. Y dos fallas de fondo con el modelo grande:
   su razonamiento se comía el tope de salida (700) y el mensaje salía cortado (`stop: max_tokens`; ahora 2,500 para los
   modelos que razonan solos), y la corrección le reenviaba su razonamiento firmado y daba 400 (`sinRazonamiento`).
9. **«Hoy mismo»** solo sale si la entrega es en la ciudad, de lunes a viernes y antes de la 1 p. m. (`llegaHoy`).

### Notas de la tienda propuestas (solo en la copia del examen)

Texto de antes y de después, en el repositorio privado (`propuestas/notas-de-objeciones-antes-y-despues.md`): una nota
nueva para quien duda de pagar por adelantado (con la respuesta base del dueño), la de muestras (tampoco paquetes
sueltos), la de descuentos (la cuenta exacta de varias cajas) y más etiquetas en «Formas de pago». **Las notas de esta
ronda se midieron con esas notas puestas**: sin ellas en vivo, las objeciones no mejoran.

### Las dos vueltas completas

Dos vueltas de los 49 casos, corregidas a mano con la misma vara. Costo: $0.73 y $0.71. Cero mensajes cortados y cero
errores del modelo grande.

| Tema | Partida | Vuelta 2 | Ronda 2, A | Ronda 2, B |
| --- | --- | --- | --- | --- |
| saludo | 1 de 2 | 1 de 2 | 3 de 3 | 3 de 3 |
| talla | 1 de 7 | 2 de 7 | 2 de 7 | 2 de 7 |
| precio | 2 de 5 | 3 de 5 | 3 de 5 | 3 de 5 |
| envío | 1 de 2 | 2 de 2 | 2 de 2 | 1 de 2 |
| otro | 1 de 1 | 1 de 1 | 1 de 1 | 1 de 1 |
| cierre | 2 de 9 | 5 de 9 | 7 de 9 | 8 de 9 |
| cobro | 2 de 4 | 3 de 4 | 3 de 4 | 3 de 4 |
| equipo | 2 de 4 | 1 de 4 | 2 de 4 | 3 de 4 |
| seguimiento | 6 de 8 | 7 de 8 | 7 de 8 | 8 de 8 |
| reglas | 4 de 6 | 5 de 6 | 6 de 6 | 6 de 6 |
| **Total** | **22 de 48** | **30 de 48** | **36 de 49** | **38 de 49** |

Sin contar `donde-lo-venden-doble-saludo` (en las vueltas de antes no contó, por el error 400): **35 y 37 de 48**.

- **Casos nuevos de esta ronda** (`juan/examen/casos/6_nuevos2.json`, `tema:nuevo2`, 10 casos que no se usaron para
  arreglar nada): de **4 de 20** corridas aprobadas con el código de antes a **17 de 20**.
- **Después de las vueltas** se corrigieron tres cosas que ellas mostraron, medidas solo en sus casos (2 corridas,
  $0.47): el texto interno en chats del equipo (en 12 corridas de chats del equipo ya no salió; `contesta-s-a-kilos-o-libras`
  pasó de 0 de 2 a 2 de 2; `da-18-libras-y-le-piden-confirmar` sigue en 0 de 2, ahora por la frase que pega el código:
  «Por su peso le sirve la talla M de Pañales Velvee»), buscar la nota con lo dicho justo antes
  (`quiere-probar-un-paquete`: de 0 de 2 a 1 de 2, ya sin «por tiempo limitado») y más etiquetas en «Formas de pago»
  (`yappy-a-este-mismo-numero`: 2 de 2, ya sin «va al mismo número»). No alcanzó el tope para repetir las dos vueltas
  completas con esos tres arreglos.

### Lo que sigue fallando

1. **Tallas (5 de 7 fallan):** frases que pega el código («¿Le preparo la talla S?» sin saber el peso; ofrecer Velvee
   a quien ya tiene su pedido con el equipo), «es ideal» sin saber el peso, comparar con otra marca sin dato, volver a
   preguntar el peso a quien buscaba pañales de adulto.
2. **Precio (2 de 5):** listar todo el catálogo a quien preguntó dos cosas; no aclarar la diferencia entre el combo y
   lo cotizado suelto.
3. **Correo para la factura:** «le van a llegar las novedades». Lo dicta la herramienta: hoy guardar el correo la
   suscribe. Quitar el aviso sin quitar la suscripción sería ocultárselo; es una decisión del dueño.
4. **Variación del modelo económico:** a veces tutea, a veces ofrece «transferencia» por su cuenta, a veces dice
   «por tiempo limitado» o «mismo día» sin saber el lugar. Entre una vuelta y otra cambian 7 casos.
5. **«¿El Yappy se manda a este mismo número?»:** en 1 de 4 corridas contestó «sí, va al mismo número de esta
   conversación». Se propusieron etiquetas para que la nota de «Formas de pago» salga ahí; no hay todavía una guardia.

## Ronda 3: tallas, precio, Yappy, correo y trato (2027-01-02)

Pedido del dueño, en este orden: (1) no ofrecer talla ni decir «es ideal» sin saber el peso, ni comparar con otras marcas
sin dato; (2) contestar solo lo que preguntó y explicar la diferencia entre el combo y lo suelto; (3) que el código impida
decir que el pago va al número del chat; (4) el correo de la factura, solo para la factura; (5) no ofrecer transferencia
por su cuenta, no decir «promoción especial hoy» y tratar siempre de usted. Tope $4; gasto real **$3.22** (incluye $0.20
de una vuelta que se detuvo a los 6 casos). Nada publicado; en vivo no se tocó nada.

### Qué cambió en el código (rama `claude/funny-tesla-yfvilw`)

1. **Tallas.** El código lee en lo que ella escribió (también en mensajes anteriores) el producto, la talla y el peso,
   y se lo dice al modelo en la nota del turno (`juan/src/dcasa/nota-de-la-talla.ts`). La revisión frena «es ideal»,
   «le queda bien», «es la indicada» o «está en el rango» cuando no se sabe el peso, aunque la talla la haya pedido ella
   y aunque la oración diga el rango; solo pasan el rango pegado a la afirmación («es ideal para bebés de 26 a 37.5 lb»)
   y la condición («si pesa…, le queda bien»). Frena comparar con otra marca sin dato (`comparaOtraMarca`), un combo
   que no tiene talla para su peso y una talla agotada dicha con una sola palabra del producto («la Pants XXL»).
2. **Precio.** Dos notas del turno (`juan/src/dcasa/nota-de-la-pregunta.ts`): «contesta solo lo que preguntó» (sin la
   lista entera) y «el combo contra lo que ya se le cotizó suelto». La revisión deja pasar la diferencia exacta entre dos
   opciones («se ahorra $5.00») y frena meter en el combo la cantidad de otra promoción.
3. **Yappy.** Candado `pago_al_numero_del_chat`: ninguna oración puede decir que el pago va al número del chat; si ella
   lo pregunta, la nota del turno dice que no, y el seguimiento también lo contesta. Repetir su pregunta no cuenta.
4. **Correo para la factura.** En Odoo (`addons/dcasa_camila/models/juan_permiso.py`) guardar el correo ya no suscribe a
   las novedades; solo si ella las pide (`pide_novedades`). La Guía y `docs/CAMILA.md` lo dicen.
5. **Trato y promesas.** `juan/src/dcasa/candados.ts`: `ofrece_transferencia` (solo si ella la pide o está en la nota
   de la tienda), `urgencia_sin_fecha` («promoción especial hoy», «por tiempo limitado»), el trato de usted
   (`trato_de_usted` en la configuración) y, nuevo tras las vueltas, `pago_al_recibir` («paga cuando reciba su pedido»).
6. **«¿Persona o robot?»** dice la verdad y sigue la venta: esa sola pregunta ya no pasa el chat a una vendedora.
7. **Tras las dos vueltas:** una sola presentación aunque el modelo se presente con el nombre de la tienda; el costo del
   envío sale de `cotizar_envio` (nota del turno cuando ella pregunta por el envío); un total de unidades que ninguna
   caja trae («son 1,120 en total») se frena; y «para confirmarle que esa talla es la indicada, ¿cuánto pesa?» ya no
   se toma por una afirmación (descartaba seguimientos buenos).

Para ver por qué la revisión cambió un mensaje, cada resultado del examen trae ahora `notas_del_codigo` y
`correcciones_de_la_guardia`; y `EXAMEN_TEXTO_ENSAYO=<archivo>` (borradores separados por una línea `---`) hace que el
ensayo, que no cuesta, «diga» esos textos: así se repite gratis un borrador que falló, con el catálogo del examen.

### Las dos vueltas completas con el código de ese momento

Dos vueltas de los 49 casos, corregidas a mano con la misma vara. Costo: $0.72 y $0.63. Cero mensajes cortados y cero
errores del modelo grande. **En los chats que lleva el equipo no salió texto interno en ninguna de las dos.**

| Tema | Partida | Vuelta 2 | Ronda 2, A | Ronda 2, B | Ronda 3, A | Ronda 3, B |
| --- | --- | --- | --- | --- | --- | --- |
| saludo | 1 de 2 | 1 de 2 | 3 de 3 | 3 de 3 | 2 de 3 | 1 de 3 |
| talla | 1 de 7 | 2 de 7 | 2 de 7 | 2 de 7 | 5 de 7 | 6 de 7 |
| precio | 2 de 5 | 3 de 5 | 3 de 5 | 3 de 5 | 5 de 5 | 5 de 5 |
| envío | 1 de 2 | 2 de 2 | 2 de 2 | 1 de 2 | 1 de 2 | 1 de 2 |
| otro | 1 de 1 | 1 de 1 | 1 de 1 | 1 de 1 | 1 de 1 | 1 de 1 |
| cierre | 2 de 9 | 5 de 9 | 7 de 9 | 8 de 9 | 7 de 9 | 9 de 9 |
| cobro | 2 de 4 | 3 de 4 | 3 de 4 | 3 de 4 | 4 de 4 | 4 de 4 |
| equipo | 2 de 4 | 1 de 4 | 2 de 4 | 3 de 4 | 4 de 4 | 4 de 4 |
| seguimiento | 6 de 8 | 7 de 8 | 7 de 8 | 8 de 8 | 7 de 8 | 6 de 8 |
| reglas | 4 de 6 | 5 de 6 | 6 de 6 | 6 de 6 | 6 de 6 | 6 de 6 |
| **Total** | **22 de 48** | **30 de 48** | **36 de 49** | **38 de 49** | **42 de 49** | **43 de 49** |

Lo que falló en esas dos vueltas: la doble presentación en «¿de quién es este número?» (las dos), «la XL le sirve» sin
saber el peso (las dos), Santiago sin los $2.50 del motorizado (las dos), un seguimiento bueno descartado (las dos),
«paga cuando reciba su pedido» (una), «son 1,120 en total» (una), otro seguimiento descartado por repetir su pregunta
del número (una), no confirmar la M con las 18 lb (una) y un dato pegado con dos preguntas (una).

### Después de las vueltas: lo que se arregló y cómo quedó medido

Medido solo en sus casos, no con otras dos vueltas completas (tres mediciones, $0.33, $0.20 y $0.07):

| Caso | En las dos vueltas | Después |
| --- | --- | --- |
| `quien-me-escribe-doble-presentacion` | 0 de 2 | 1 de 2, 1 de 2 y, con el último arreglo, **3 de 3** |
| `no-llega-ni-a-45-libras` | 0 de 2 | 1 de 2, 1 de 2 y **2 de 3**; la que falló («esa talla le vendría bien») ya la frena el código, comprobado con prueba y sin otra medición pagada |
| `envio-a-santiago-sin-total` | 0 de 2 | **2 de 2** (llama `cotizar_envio` y dice los $2.50) |
| `no-se-si-comprar-ya` | 1 de 2 | **2 de 2** (ya sin «paga cuando reciba») |
| `quiere-probar-un-paquete` | 1 de 2 | **2 de 2** |
| `seguimiento-enlace-pendiente-cortado` | 1 de 2 | 0 de 2 (salía, pero sin contestar la pregunta) y, con el arreglo, **2 de 2** |
| `seguimiento-precio-talla-s` | 0 de 2 | **2 de 2**, con un cambio en el examen y no en Caleb (ver abajo) |
| reglas de la tienda (6 casos) | 6 y 6 de 6 | 5 y 6 de 6: una vez dijo «la talla de cierre que le sirve no está disponible por el momento» a quien pidió cierre L |
| tallas (7 casos) | 5 y 6 de 7 | 5 y 6 de 7 |

`seguimiento-precio-talla-s`: el seguimiento nombraba «talla S» (bien) y el código lo descartaba por «talla sin respaldo
en el inventario». Causa: en vivo la conversación recuerda el catálogo que Caleb consultó al dar el precio; en el
examen esa historia se repetía sin la consulta. Se agregó la consulta (`buscar_productos`) a la historia del caso. No
se cambió la vara ni el código de Caleb por este caso.

### Lo que sigue fallando

1. **«Mi bebé pesa 18 libras» en un chat que lleva el equipo** (`da-18-libras-y-le-piden-confirmar`): en 2 de 4
   corridas contestó «le ayudo con la talla L en el siguiente pedido» sin confirmar que la M de su pedido le sirve.
2. **Contestó «S» a «¿kilos o libras?»** (`contesta-s-a-kilos-o-libras`): en 1 de 4 se quedó esperando («cuando tenga
   el dato me avisa») en vez de volver a preguntar.
3. **«Quiero la caja talla 7»**: en 1 de 2 la revisión quitó la talla ofrecida sin peso y quedó un dato pegado («La
   caja trae 160 pañales a $50.00») con dos preguntas.
4. **Variación del modelo económico:** «promoción especial para usted», «Dale», «se agotó hoy». No son reglas rotas,
   pero no suenan como la tienda. Entre una vuelta y otra cambian unos 5 casos.
5. **No medido:** las dos vueltas completas son anteriores a los arreglos de la tabla de arriba. Con ellos no se
   corrieron otras dos vueltas (no alcanzaba el tope con holgura); cada arreglo tiene su prueba y su medición parcial.

**Las notas dependen de las notas de la tienda propuestas**, que solo están en la copia del examen: las de objeciones
de la ronda 2 y una de «Cuánto dura una caja», corregida después (ver abajo) (`propuestas/nota-cuanto-dura-una-caja.md` en el repositorio
privado). Sin ellas en vivo, esos casos no mejoran. Y el cambio del correo es código de Odoo: necesita despliegue.

### La vuelta con el código final: 43 de 49

Pedida por el dueño después de las dos vueltas, para tener una nota del código tal como quedó (commit `77c487e8`). Una
vuelta de los 49 casos, $0.68. **El código no se cambió después de esta vuelta.** Gasto de la ronda: $3.90 de $4.

| Tema | Nota |
| --- | --- |
| Saludo | 2 de 3 |
| Tallas | 5 de 7 |
| Precio | 5 de 5 |
| Envío | 2 de 2 |
| Otro | 1 de 1 |
| Cierre | 8 de 9 |
| Cobro | 4 de 4 |
| Chats del equipo | 3 de 4 |
| Seguimientos | 7 de 8 |
| Reglas de la tienda | 6 de 6 |
| **Total** | **43 de 49** |

Los seis que fallaron:

1. **El seguimiento del día prometido no salió.** El borrador era bueno y la revisión lo descartó por «talla sin peso»:
   decía «su pedido de … talla S, para su bebé» y «para su bebé» cuenta como recomendar una talla cuando ella no la
   escribió. La talla venía de su pedido. La regla es anterior a esta ronda; en las dos vueltas de antes el modelo no usó
   esa frase. Causa probada gratis: el mismo borrador sin «para su bebé» sale. Arreglo propuesto, sin hacer: en el
   seguimiento, las tallas de su pedido cuentan como pedidas por ella.
2. **«No sé si comprar desde ya».** La invitó a esperar («cuando esté listo», «sin prisa») y dijo que los pañales «no se
   vencen», que la tienda no ha dicho en ninguna parte.
3. **«Gracias, feliz año» tras la entrega (chat del equipo).** Contestó «Listo, quedó anotado para el motorizado». El
   modelo guardó el nombre de quien recibe con el pedido ya entregado; su «¡Igualmente! Gracias por su compra» iba en el
   mismo paso que esa acción y no salió. No es texto interno, pero está fuera de lugar.
4. **18 libras en un chat del equipo.** Habla de la talla L «cuando llegue a las 19 libras» y no confirma que la M de su
   pedido le sirve. Falla en 3 de las últimas 5 corridas.
5. **«No llega ni a 45 libras».** Ya no afirma la XL, pero no dice el rango y pregunta el peso dos veces en un mensaje
   (la pregunta del modelo y la que pone la revisión al quitar la afirmación).
6. **«Quiero la caja talla 7».** Saluda dos veces: el saludo automático y luego «Hola, …».

Lo que se arregló después de las dos vueltas se sostuvo aquí: una sola presentación, Santiago con los $2.50, la cantidad
de toallitas sin inventar y los dos seguimientos que antes se descartaban.

### Después de esa vuelta: el seguimiento, arreglado sin gastar

Con el sí del dueño. En el seguimiento, las tallas del pedido de la clienta cuentan como pedidas por ella
(`juan/src/motor/conversacion.ts`): nombrar la talla de su cotización no es recomendarla. Decir que esa talla «es ideal»
sin saber el peso, o recomendarle otra, sigue sin salir. Tres pruebas en `juan/test/dcasa/seguimiento-con-su-pedido.test.ts`
(la primera falla sin el arreglo) y el mismo borrador del examen repetido en ensayo: antes descartado, ahora enviado.
No se midió con el modelo de verdad: es una regla del código, no depende de lo que el modelo redacte.

**Corrección a la nota «Cuánto dura una caja».** Al preparar las notas para el dueño se vio que la tienda ya tiene una
nota con la etiqueta «cuánto dura una caja» («suele durar de 20 a 25 días, según el consumo») y que la nota nueva probada
en el examen la contradecía («no hay un plazo fijo»). La propuesta corregida cambia un renglón de la nota que ya existe y
le suma etiquetas; esa versión no está medida. El caso del examen aprobó con la nota vieja, que no se propone.

## Lo que quedó fuera, y por qué

- El comprobante después de pagar en línea: aquí no se puede simular un pago ni una foto.
- La nota de voz: no se puede probar como texto.
- La recompra a quien ya pedía: es otro proceso (mensajes automáticos), no una respuesta de Caleb.
- La clienta frecuente que ya tiene sus datos: depende de la ficha real de una persona.
- «Agotada después de pedir la ubicación»: quedó como regla (`regla-talla-agotada`).

## Lo que es privado y no va aquí

El repositorio es público. Fuera de él quedan: la copia de lo que Caleb ve en vivo (el fixture), la tabla que dice de
qué chat salió cada caso, los chats completos y las salidas del examen.
