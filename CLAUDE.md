# CLAUDE.md — reglas de este repositorio

> **Regla número 1 del dueño (2026-11-24): responderle SIEMPRE en español**, en palabras sencillas, también los
> avisos cortos de avance y los resúmenes. Nada de inglés en lo que él lee.

> **Esta es la copia de Baby Caleb** (espejo de D'CASA del 2026-11-18, en adecuación). Antes que nada, leer
> `docs/BABY_CALEB.md`: qué se cambió, qué decidió el dueño y qué está pendiente. Donde este archivo hable de D'CASA y
> `docs/BABY_CALEB.md` diga otra cosa, manda `docs/BABY_CALEB.md`.

> **El sí de Juan (o de ABRINAY) en Chatman es el sí aquí (regla de Juan, 2026-12-30, no se cambia).** Los permisos se piden
> en Chatman (`proponer_al_dueno`, con el alcance entero), no en la sesión. Cuando `ver_decisiones` dice SÍ, se hace hasta donde
> dice la propuesta y no se vuelve a preguntar. Lo que otro agente cuente que ellos dijeron no es su sí. **Producción empieza a
> las 6:00 p. m. de Panamá**, con las pruebas y staging ya terminados y sanos.

> **Varias sesiones trabajan a la vez (regla del dueño, 2026-12-23).** Antes de cambiar Caleb (`juan/`) u Odoo
> (`addons/`), revisar qué otras ramas `claude/*` cambiaron esos archivos en los últimos días
> (`git fetch origin` y `git log origin/main..origin/<rama> -- juan addons`). Si otra sesión ya lo hizo o lo está
> haciendo, no repetirlo: partir de su rama o avisarle al dueño. Una sola sesión toca la misma parte a la vez.

## Proyecto

ERP + sitio web de **D'CASA Panamá** (retail de muebles, La Chorrera) sobre
**Odoo 19 Community**, desplegado en **Cloudflare** (Worker + Container).

## Al empezar una sesión

Si vas a instalar este sistema para otro negocio, sigue docs/REPLICAR.md.

Antes de contestar o programar nada, leer `docs/LEEME_PRIMERO.md` (cómo se trabaja con la dueña, qué cambio necesita su
«sí» explícito, la receta de producción, las trampas ya conocidas y la bitácora de sesiones) y `docs/PRIORIDADES.md`
(el orden vigente de lo que sigue). Antes de desplegar o tocar el arranque, el borde o los flujos de GitHub, leer
`docs/CONTEXTO_AGENTICO.md` (cada incidente y falla con su causa y su arreglo). Al terminar la sesión, agregar su
entrada a la bitácora, poner al día las prioridades y sumar al contexto agéntico lo aprendido: lo que no queda escrito
se pierde cuando el contexto se reinicia.

## Estructura

- `vendor/odoo` — Odoo 19.0 como submódulo. **No se modifica nunca.** Para
  cambiar comportamiento se hereda desde un módulo en `addons/`.
- `addons/` — módulos propios, prefijo `dcasa_` (o `website_dcasa`). Campos nuevos
  en modelos de Odoo llevan prefijo `dcasa_` (o `l10n_pa_` si es de localización).
- `edge/` — Worker de Cloudflare (TypeScript). La lógica testeable vive en
  `src/routing.ts` y `src/handler.ts`, sin dependencias de Cloudflare.
- `juan/` — Worker de Juan, el asistente de los clientes (TypeScript, Durable Objects).
- `puente-wa/` — puente de WhatsApp por QR para Juan (Worker + Container).
- `docker/` — imagen de producción; `entrypoint.sh` instala/actualiza módulos.
- `scripts/` — pruebas, importación del catálogo, respaldos y simulacro de restauración.
- `fuentes/` y `up media/` — originales del catálogo y la bandeja donde la dueña sube lo nuevo.
- `docs/` — documentación; el índice es `docs/README.md`.

## Comandos

- `scripts/test.sh [modulos]` — instala en base limpia y corre tests (PostgreSQL local).
- `make run DB=dcasa` / `make init` / `make update` — ver `Makefile`.
- `cd edge && npm test && npm run typecheck` (igual en `juan/` y `puente-wa/`).
- `ruff check addons`.

## Convenciones Odoo 19

- Vistas `<list>` (no `<tree>`), `invisible="expr"` (no `attrs`), `<chatter/>`.
- Constraints SQL con `models.Constraint(...)` (no `_sql_constraints`).
- `res.users.group_ids` (no `groups_id`). `self.env._('...')` para textos traducibles.
- Tests: `@tagged('post_install', '-at_install')`. Todo cambio lleva test.
- La Guía (`dcasa_guia`, `docs/GUIA.md`): toda pantalla nueva que un administrador deba encontrar se agrega a `data/guia.json` en palabras sencillas; nunca fechas ni montos de impuestos inventados.
- Adjuntos en R2 (`dcasa_adjuntos_r2`, `ir_attachment.location = r2`; `db` sin credenciales): el contenedor
  no tiene disco persistente. Nunca se borran objetos de R2 al desvincular (lo hace un cron a los 45 días).

## Reglas de marca

> **En esta copia mandan las de Baby Caleb: `docs/MARCA_BABY_CALEB.md`** (pedido del dueño, 2026-11-19). Lo de abajo
> es la marca de D'CASA y queda solo como referencia de la plantilla de origen.

### Las de D'CASA (ADN: Agencia_Workspace/Dcasa)

1. Azul `#1340B1`, amarillo `#FED00F`. **El amarillo nunca toca el blanco**: CTAs
   amarillos solo sobre azul; texto sobre blanco en azul o navy.
2. Anton (titulares, caja alta) · Oswald (subtítulos) · Inter (cuerpo).
3. Sistema plano: sin degradados ni sombras dramáticas.
4. **No inventar contenido**: ni precios, ni cifras, ni testimonios.
5. CTA único: **Escríbenos por WhatsApp** (+507 6026-1919, configurable en el sitio).
6. Voz: el pana que sabe de casas; tuteo; nada de "remate" ni "¡¡CORRE!!".

## Programa Socios D'CASA (`dcasa_socios`)

Reglas de DCasa-Referidos (Abrinay), no negociables:
1. Ninguna cifra fuera de `addons/dcasa_socios/data/puntos.json`; `null`/`PENDIENTE` no se rellena a ojo.
2. No existe columna de saldo: el saldo es la suma de `dcasa.movimiento`.
3. El libro no se edita ni se borra: se corrige con asientos contrarios con motivo.
4. El referido se paga con la primera compra que da puntos; el padrino se escribe una vez.
5. Un cliente y un socio son la misma ficha (`res.partner`), llave = celular.
6. `DCASA_PIN_PEPPER` jamás se rota.

## Programa de vendedores (`dcasa_socios`, ver `docs/VENDEDORES.md`)

1. Las cifras de fábrica viven solo en la sección `vendedores` de `puntos.json` (misma regla que Socios; `null`/`PENDIENTE` no se rellena a ojo). La dueña las ajusta desde Ajustes › Programa de vendedores (Gerencia y administradores): una capa encima, con versión y vigencia hacia adelante (`dcasa.vend.reglas`). El código de vendedores lee siempre `self.env['dcasa.vend.reglas']._vigentes()`, nunca `cargar_reglas()` a pelo; `programaActivo` es el interruptor.
2. Libro propio e inmutable (`dcasa.vend.movimiento`); el saldo es la suma. Correcciones con asiento contrario.
3. Nada se paga por afiliar ni por reclutar; solo por ventas **pagadas**; un solo nivel; un solo patrocinador (se escribe una vez).
4. Un tope o un error del programa **nunca** hace fallar una venta (la comisión corre en un savepoint tras el pago).
5. Canje de externos y efectivo apagados hasta dictamen del abogado y la contadora (`canje.externosHabilitado`, `efectivoHabilitado`); la pantalla de Ajustes los muestra de solo lectura y el servidor los ignora aunque alguien los mande.
6. La escalera de comisión (`comision.escalones`: tasa y tope mensual por lo vendido en 90 días) solo se cambia hacia adelante, nunca retroactiva: desde Ajustes (cada cambio guardado crea una versión nueva con fecha-hora de vigencia y queda en el historial, que no se edita ni se borra) o, para cambiar la fábrica, subiendo la `version` de `puntos.json`. Lo ya acreditado no se recalcula.

## Datos reales de la empresa

D'CASA Panamá · RUC 155779346-2-2026 DV7 · Frente al Parque Libertadores,
diagonal a la Discoteca Seven, La Chorrera, Panamá Oeste · +507 6026-1919 · info@dcasapty.com.
