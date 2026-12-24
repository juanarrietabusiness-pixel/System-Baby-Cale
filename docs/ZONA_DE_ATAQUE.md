# Zona de Ataque (`dcasa_zona_ataque`)

CRM › Zona de Ataque: las ventas que se quedaron a medias, en el orden en que conviene atenderlas.

## Quién entra (cada media hora y con «Revisar ahora»)

Una clienta entra una sola vez, por lo más urgente:

| Motivo | Cuándo |
|---|---|
| Espera respuesta | La atiende una persona (o Caleb la pasó) y lleva 2 horas o más, y menos de una semana, sin que le contesten |
| Cotización o carrito sin pagar | Con total mayor que cero y `za_horas` (24) sin moverse, hasta `za_dias_atras` (30) |
| Le interesó y no volvió | Oportunidad abierta tibia o caliente, sin mensajes en `za_horas` y sin compras en esos días |

No entra: quien pidió que no le escriban, alguien del equipo, quien ya compró, quien tiene un comprobante en «Pagos por
validar» o un pago en marcha, quien acordó un día de pago que no ha llegado, la que el equipo ya despidió («su pedido va en
camino») y **aquella a la que a Caleb todavía le toca escribirle** (seguimiento, recordatorio de pago o el día que ella
dijo). Una que ya se cerró solo vuelve a entrar si pasó algo nuevo después.

## El orden (`models/reglas.py`, sin base de datos)

1. **Hoy sin falta:** espera respuesta, contestó, toca volver a escribirle o su cotización vence hoy o mañana.
2. **Hoy:** cotizaciones y clientas calientes. 3. **Cuando puedas:** carritos y tibias.
4. **Ya le escribiste:** `za_dias_entre` (2) días de espera antes de insistir.

Dentro de cada grupo, primero quien contestó y la venta más grande.

## Quién sale

Al confirmar una venta sale como «Compró». Es **recuperada** solo si alguien del equipo le escribió antes, en los 30 días
previos; lo que Caleb cierra solo no se cuenta. Si nadie la trabajó y la cotización se cancela, la oportunidad se cierra o
ya le contestaron, sale como «Ya no hacía falta».

## Reglas

- Nada se le manda a la clienta desde aquí. «Abrir el chat» deja el texto en la caja y la persona lo envía.
- Los ganchos en mensajes y ventas corren en un savepoint: un error de la Zona nunca tumba un mensaje ni una venta.
- Nadie escribe los casos directo: todo pasa por los métodos de `models/panel.py`, que revisan permisos y bloquean la fila.
- La historia (`dcasa.za.evento`) no se edita.
- Ajustes de Juan › Zona de Ataque: encendida, horas, días atrás y días entre mensajes.
- Brian y MCP: `cola_de_ataque` (lectura) y `anotar_en_zona_de_ataque`.
