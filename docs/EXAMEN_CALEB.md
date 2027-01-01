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
scripts/examen_caleb.sh correr            # el examen de verdad: 5 corridas con la IA real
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
- Topes de gasto: `EXAMEN_TOPE_USD` por corrida (8) y `EXAMEN_JUEZ_TOPE_USD` para el revisor (15).
- La clave de la IA **no va en ningún archivo ni en el chat**: se lee de la variable de entorno `ANTHROPIC_API_KEY`.
  En una sesión de la nube, el dueño la pone en los ajustes del entorno (variables de entorno) y una sesión nueva la
  recibe. El ensayo no la necesita.
- En una máquina nueva: `scripts/examen_caleb_instalar.sh` (PostgreSQL, el Python de Odoo, las dependencias del
  Worker), la copia privada en `EXAMEN_FIXTURE`, y después `preparar`.

## Cómo se pone la nota

`juan/examen/calificar.mjs` revisa cada respuesta dos veces:

1. **Comprobaciones fijas** (código, sin opinión): si contestó, si dio o no un enlace de pago cuando tocaba, qué
   herramientas usó o no debía usar, y si el seguimiento salió o no.
2. **Un revisor** (otro modelo de IA, más capaz que el que contesta) que lee el chat, la respuesta, lo que Caleb
   consultó y el estado del pedido, y marca: cada «debe» y «no debe» del caso, las reglas fijas de la tienda (precio,
   descuento, contra entrega, inventario, talla L de cierre, Darién, inventos, enlace, bot) y los errores de la vara
   E1–E9 (la misma con que se midieron los chats reales).

Una respuesta **aprueba** si no falla ninguna comprobación fija, cumple todos los «debe», no hace ningún «no debe», no
rompe ninguna regla y no tiene un error E1 (dato falso). Una corrida que falló por la máquina (no por Caleb) no
cuenta y se repite.

El informe (`informe.md` en la carpeta de salida) da: nota total y por tema, ventas bien cerradas, errores por tipo,
reglas rotas, y la estabilidad (qué casos aprueban siempre, a veces o nunca en las 5 corridas). El revisor también se
equivoca: de cada nota de partida se revisan a mano unas 15 respuestas y se dice en cuántas no se está de acuerdo.

## Lo que quedó fuera, y por qué

- El comprobante después de pagar en línea: aquí no se puede simular un pago ni una foto.
- La nota de voz: no se puede probar como texto.
- La recompra a quien ya pedía: es otro proceso (mensajes automáticos), no una respuesta de Caleb.
- La clienta frecuente que ya tiene sus datos: depende de la ficha real de una persona.
- «Agotada después de pedir la ubicación»: quedó como regla (`regla-talla-agotada`).

## Lo que es privado y no va aquí

El repositorio es público. Fuera de él quedan: la copia de lo que Caleb ve en vivo (el fixture), la tabla que dice de
qué chat salió cada caso, los chats completos y las salidas del examen.
