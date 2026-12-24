# Choferes: «Mis entregas» y el tablero (`dcasa_choferes`)

Traído de D'CASA el 2026-12-24 (pedido del dueño) **sin la Zona de Ataque** y con la marca de Baby Caleb. El chofer entra
con su celular y un PIN a `/choferes` (no es usuario de Odoo) y Gerencia sigue todo en **Envíos › Tablero de entregas**.

## Para empezar a usarlo

1. **Envíos › Choferes › Nuevo**: nombre y celular. Botón **Dar un PIN nuevo**: sale un PIN de 6 números que se le dicta.
2. El chofer abre `https://<el sitio>/choferes`, entra y escoge su propio PIN.
3. En la venta pagada y lista (o en el tablero) se toca **Mandar al chofer**.

**Mientras no haya ningún chofer registrado, nada cambia**: validar la salida de bodega sigue contando como entregado
(`dcasa.chofer.ajustes._listo_en_bodega_vigente`). Al crear el primero empieza «Listo en bodega», solo hacia adelante.

## Cómo funciona

| Estado | Qué es |
|---|---|
| `disponible` | Mandado; cualquier chofer con PIN lo puede tomar |
| `tomada` | Lo lleva un chofer («En camino» cuando toca «Ya voy») |
| `entregada` · `no_estuvo` · `devuelta` | Cómo salió el viaje, con nota y foto |
| `cancelada` | Ya no hace falta (Bodega lo despachó sin chofer o se canceló la venta) |

- El estado cambia **solo** por `_transicion` (un UPDATE que compara el estado de antes): dos choferes no toman el mismo.
- Cada paso queda en `dcasa.chofer.evento`, que no se edita ni se borra. Deshacer un «Entregado» agrega un renglón.
- **Nada de aquí mueve inventario ni dinero.**
- Antes de tomarlo, el chofer ve barrio, kilómetros y qué lleva; nombre, dirección y teléfono solo del que tomó. Nunca
  precios, facturas ni chats.
- «Mi ruta» ordena las paradas en línea recta desde el punto de salida de la tarifa de envíos (`dcasa.envio.tarifa.origen`).

## Quién puede qué

| Persona | Puede |
|---|---|
| Gerencia y administradores | Todo: fichas, PIN, ajustes, mover tarjetas, deshacer |
| Permiso «Reparto (choferes)» (`group_reparte`) | Mandar, asignar, soltar, reprogramar y marcar entregado a mano |
| Jefatura de Inventario | Ver el tablero y «Recibido en bodega» |
| Vendedoras | Nada, salvo que Gerencia encienda «Las vendedoras ven y organizan envíos» |

## Ajustes (Envíos › Ajustes de los choferes)

De fábrica: solo ven lo que se les manda · con un solo chofer se le asigna directo · sin tope de pedidos · orden por zona ·
7 días de historial · **aviso por correo a la clienta «en camino» APAGADO** (es un mensaje a clientas: lo enciende el
dueño) · avisos a Gerencia por pedidos trabados.

## El pago del motorizado NO está aquí

Baby Caleb ya le paga solo al motorizado (`dcasa_envios`, «Pagar solo al motorizado», docs/ENVIOS.md). Por eso no se trajo
`dcasa_choferes_cuentas` (la cuenta y el cierre semanal por chofer): llevaría dos veces la misma deuda. Decisión pendiente
del dueño si un día quiere pagar por chofer.

## Avisos en el celular (opcional)

Sin claves, los avisos push quedan apagados y la lista se actualiza sola cada minuto. Para encenderlos:

1. Crear las claves una sola vez: abrir `scripts/claves_avisos_choferes.html` en la computadora y tocar «Crear las claves»
   (no manda nada a ningún lado), o `python3 scripts/generar_claves_push.py`. **Nunca por chat, correo ni commit.**
2. Pegarlas como **secretos del Worker** en Cloudflare: `DCASA_VAPID_PUBLIC`, `DCASA_VAPID_PRIVATE` y `DCASA_VAPID_SUBJECT`
   (un `mailto:` o una dirección `https://`). El borde ya las pasa al contenedor (`edge/CONTRATO_CONTENEDOR.md`).
3. En iPhone hace falta instalar la app desde Safari y tener iOS 16.4 o más nuevo.

## El borde

`/choferes` nunca se guarda en caché, el código del pedido no va al registro y entrar o cambiar el PIN llevan el mismo
freno que `/socios` (`edge/src/routing.ts`, `bots.ts`, `puerta.ts`).

## Diferencias con D'CASA (para traer mejoras después)

- Sin `dcasa_zona_ataque`: no están «Mis pedidos», la franja del caso, las etiquetas de venta ni el bot de la Zona. El
  permiso `group_za_persona` aquí es `dcasa_choferes.group_reparte`.
- Los colores salen de `--dc-*` (`dcasa_interfaz`), no de `--za-*`; a la clienta se le habla de usted.
- El punto de salida sale de la tarifa, no de una constante.

## Pruebas

`scripts/test.sh dcasa_choferes` y, de Brian, `dcasa_brian:TestBrianChoferes`.
