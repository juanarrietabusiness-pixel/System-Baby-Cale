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

## Lo que quedó fuera, y por qué

- El comprobante después de pagar en línea: aquí no se puede simular un pago ni una foto.
- La nota de voz: no se puede probar como texto.
- La recompra a quien ya pedía: es otro proceso (mensajes automáticos), no una respuesta de Caleb.
- La clienta frecuente que ya tiene sus datos: depende de la ficha real de una persona.
- «Agotada después de pedir la ubicación»: quedó como regla (`regla-talla-agotada`).

## Lo que es privado y no va aquí

El repositorio es público. Fuera de él quedan: la copia de lo que Caleb ve en vivo (el fixture), la tabla que dice de
qué chat salió cada caso, los chats completos y las salidas del examen.
