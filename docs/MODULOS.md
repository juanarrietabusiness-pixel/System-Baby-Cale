# Módulos propios (`addons/`)

Qué hace cada módulo, de qué depende, qué guarda y qué pantallas trae. Sacado de cada `__manifest__.py`, de
`models/`, de `security/` y de las vistas (2026-10-18; puesto al día el 2026-11-06 con los módulos nuevos). Si algo de
aquí no coincide con el código, manda el código.

Reglas que valen para todos (de [`CLAUDE.md`](../CLAUDE.md)):

- `vendor/odoo` no se toca nunca: todo cambio de comportamiento se hereda desde un módulo de `addons/`.
- Prefijo `dcasa_` en módulos y en campos nuevos de modelos de Odoo (`l10n_pa_` si es de localización).
- Todos son LGPL-3, versión `19.0.x.y.z`, autor y sitio de D'CASA en el manifiesto.
- Qué ve cada rol: [PERMISOS.md](PERMISOS.md). Cómo se conectan con Cloudflare: [ARQUITECTURA.md](ARQUITECTURA.md).

## Cuáles se instalan

`addons/` tiene **32 módulos** (2026-11-13). El contenedor instala (y actualiza en cada versión nueva) los **31** de la
lista `ODOO_MODULES` de [`docker/entrypoint.sh`](../docker/entrypoint.sh) (línea 176): **todos**; `dcasa_fe_pa` entró el
2026-12-18 (se instala **apagado**: sin activarla y sin PAC, Odoo factura igual). `make init` (el [`Makefile`](../Makefile))
instala una lista más corta (28): le faltan también `dcasa_seguridad`, `dcasa_sesiones` y `dcasa_adjuntos_r2`. `scripts/test.sh` sin argumentos prueba **todos** los
de `addons/`, también `dcasa_fe_pa`.

## Resumen

«Brian» = cuántas herramientas del asistente del panel declara el módulo (`@herramienta`). «Apagado» = viene instalado
pero sin efecto hasta que alguien lo enciende.

| Módulo | Para qué | Depende de (propios) | Brian | ¿Apagado de fábrica? | Documento |
|---|---|---|---|---|---|
| `dcasa_base` | Empresa, Panamá (ITBMS, RUC con DV), roles Vendedora, Caja y Gerencia, reglas contables, tope de descuento | — | — | No | [PERMISOS.md](PERMISOS.md) |
| `dcasa_invoice` | Factura, cotización, compra y entrega con la marca; «Imprimir documentos» | base | — | No | [auditoria/ronda7/factura.md](auditoria/ronda7/factura.md) |
| `dcasa_abonos` | Hoja «Condiciones de abono» (copia cliente y copia empresa) | invoice | — | No | — |
| `dcasa_socios` | Programa de puntos y referidos, y programa de vendedores | base, invoice | — (las suyas están en `dcasa_brian`) | Socios no; canje de externos y efectivo **sí** | [SOCIOS.md](SOCIOS.md) · [VENDEDORES.md](VENDEDORES.md) |
| `dcasa_mi_cuenta` | Panel del cliente en `/mi-cuenta` | website_dcasa, socios, invoice | — | No | [SOCIOS.md › Mi cuenta](SOCIOS.md#mi-cuenta) |
| `dcasa_google` | Entrar a Mi cuenta con la cuenta de Google; ligarla con un código | mi_cuenta, socios | — | **Sí**: sin ID y secreto de Google no sale el botón | [MI_CUENTA_GOOGLE.md](MI_CUENTA_GOOGLE.md) |
| `website_dcasa` | Sitio y tienda, editados desde el código | base, socios, contactos | — | El constructor visual de Odoo, **sí** (a propósito) | [OPERACION.md](OPERACION.md) · [REDISENO.md](historico/REDISENO.md) |
| `dcasa_catalogo` | Carga el catálogo (Excel + fotos) y el código público del producto | base, website_dcasa | — | No | [CATALOGO.md](CATALOGO.md) |
| `dcasa_interfaz` | Inicio por rol, Estadísticas, íconos, sin avisos de Enterprise | base, catalogo | — | No | [auditoria/ronda6/panel.md](auditoria/ronda6/panel.md) |
| `dcasa_contabilidad` | Reportes contables, bancos, conciliación, cierre de mes, presupuestos, cheques | base, invoice, interfaz | — | No | [CONTABILIDAD.md](CONTABILIDAD.md) |
| `dcasa_consolidacion` | Estados financieros de varias empresas en uno | contabilidad | — | No | [CONSOLIDACION.md](CONSOLIDACION.md) |
| `dcasa_nomina` | Planilla de Panamá, décimo, vacaciones, liquidación, reembolsos, adelantos y préstamos, comprobante de pago, bono por meta | base, contabilidad | (3 en `dcasa_brian`) | El correo del comprobante sigue el interruptor de `dcasa_correo` | [NOMINA.md](NOMINA.md) |
| `dcasa_contactos` | Una persona, una ficha (celular, correo y RUC no se repiten) | base, socios | (1 en `dcasa_brian`) | No | [CONTACTOS.md](CONTACTOS.md) |
| `dcasa_equipo` | Ícono y visibilidad del menú Empleados | base | — | No | [EQUIPO.md](EQUIPO.md) |
| `dcasa_migracion` | Carga única desde el sistema anterior | base, contactos, catalogo | — | No (solo administradores) | [MIGRACION.md](MIGRACION.md) |
| `dcasa_barras` | Escáner de códigos de barras y etiquetas; panel de Bodega (despachar entregas) | catalogo, interfaz, invoice | — | No | [BARRAS.md](BARRAS.md) |
| `dcasa_existencias` | Mermas, daños, muestras y regalos (F6); bitácora de bodega; alertas diarias por Telegram; el hueco del Inventario físico | base, brian, contabilidad, interfaz | (3 en `dcasa_brian`) | Alertas **sí** (y sin umbrales); cuentas de mermas vacías | [EXISTENCIAS.md](EXISTENCIAS.md) |
| `dcasa_brian` | Brian, el asistente del panel (chat, Telegram, MCP) | interfaz, contabilidad, catalogo, socios, contactos | 105 | Sin `BRIAN_API_KEY` no contesta (el despliegue la exige) | [BRIAN.md](BRIAN.md) |
| `dcasa_guia` | «¿Qué necesitas hacer hoy?»: atajos en palabras sencillas | interfaz | — | No | [GUIA.md](GUIA.md) |
| `dcasa_marketing` | Fotos del producto en grande (ver, subir varias, ordenar, recortar) y la app **Marketing** (stock por categoría, más vendidos, movimiento, quietos, fotos que faltan) | catalogo, interfaz, barras, brian | 2 | No | [MARKETING.md](MARKETING.md) |
| `dcasa_envios` | **Envíos**: la calculadora (buscar el lugar como lo dice el cliente, el precio con su desglose), la lista de lugares y la tarifa que aprueba Gerencia; un motor en Python puro que mañana sirve a la web | base, interfaz, contabilidad, brian | 1 | Sin datos hasta que Gerencia carga el archivo; la tarifa nace «en revisión»; el enlace para choferes nace apagado; la web no cotiza | [ENVIOS.md](ENVIOS.md) |
| `dcasa_conversaciones` | Bandeja de conversaciones con clientes, reparto, CRM automático y la API de Juan | brian, catalogo, interfaz, socios, contactos | 5 (+13 de Juan) | Sin los tokens de Juan, la API responde 503 | [JUAN_ODOO.md](JUAN_ODOO.md) · [JUAN.md](JUAN.md) · [JUAN_CANALES.md](JUAN_CANALES.md) |
| `dcasa_sofia` | Sofía, la asistente del CRM: revisa con un botón y cada mañana y propone; una persona aprueba | conversaciones, contactos | (2 en `dcasa_brian`) | No (las propuestas siempre las aprueba una persona) | [SOFIA.md](SOFIA.md) |
| `dcasa_camila` | Camila, la asistente del mail marketing: arma la campaña de correo cada 15 días con lo que hay en tienda y el precio de la tienda en línea; una persona la aprueba y sale por Resend Broadcasts solo a quien dijo que sí (permiso en la ficha) | correo, marketing, conversaciones, sofia, brian, contactos, website_dcasa | 1 | **Sí**: sin `RESEND_CAMPANAS_API_KEY` no sale ninguna campaña; staging nunca envía; el cron solo arma borradores | [CAMILA.md](CAMILA.md) |
| `dcasa_brian_tienda` | Brian, el chat de ventas de la tienda web: la burbuja (en lugar de la de WhatsApp), el pase para el Worker de Juan, el carrito y la cotización en PDF del visitante, el envío por ubicación y Sitio web › Brian de la tienda | website_dcasa, conversaciones | — (lo ve `costos_de_juan`) | **No**: encendido (la dueña lo aprobó); sin `JUAN_URL`/`JUAN_WORKER_TOKEN` no da pases | [BRIAN_TIENDA.md](BRIAN_TIENDA.md) |
| `dcasa_pago_tilopay` | Pagos con tarjeta y Yappy por la página segura de Tilopay: confirma preguntándole a Tilopay (nunca por el navegador), cobro en el diario «Tilopay» | payment, account_payment, website_sale, base | 1 | **Sí**: nace apagado; hace falta que Gerencia lo encienda, las tres claves en Cloudflare y `TILOPAY_ENTORNO` coherente con el interruptor | [TILOPAY.md](TILOPAY.md) |
| `dcasa_comision_web` | La comisión por las ventas del sitio web: mide cada factura online pagada como una sucursal, calcula con un porcentaje fijo y una tarifa fija (reglas por versión, sin cifras de fábrica), libro inmutable y liquidaciones (propuesta, aprobación, pago); una venta online nunca es de una vendedora | base, nomina, invoice, conversaciones, website_sale | 6 | **Sí**: nace sin versión de reglas; sin ella solo mide y nada se calcula ni se paga (nada se paga solo nunca) | [COMISION_WEB.md](COMISION_WEB.md) |
| `dcasa_correo` | Correo a clientes por Resend (factura, abono, bienvenida) | base, invoice, socios, website_dcasa, conversaciones | 3 | **Sí**: sin `RESEND_API_KEY` y sin encenderlo en Ajustes no sale nada (en producción, encendido desde el 2026-10-27) | [CORREO.md](CORREO.md) |
| `dcasa_buscar_foto` | **Busca con una foto** en la tienda web: la cámara en la búsqueda, el Worker de Juan lee la foto (solo un registro cerrado) y salen los productos publicados que se le parecen; la foto nunca se guarda | website_dcasa, conversaciones | — | No: nace **encendido** (la dueña dijo que sí); topes por visitante, por conexión y por día, y 5 USD de IA de la foto al mes | [CATALOGO.md › Busca con una foto](CATALOGO.md#busca-con-una-foto) |
| `dcasa_meta_catalogo` | El catálogo de la tienda por URL para los anuncios de Facebook e Instagram | base, catalogo, website_dcasa | (`estado_de_meta` en `dcasa_brian`) | **Sí**: la dirección no entrega nada hasta que Gerencia lo enciende | [META_CATALOGO.md](META_CATALOGO.md) |
| `dcasa_meta_eventos` | Píxel de Meta con consentimiento y las ventas pagadas por la Conversions API | base, contactos, tienda_borde, website_dcasa | (`estado_de_meta` en `dcasa_brian`) | **Sí**: interruptor, sección de Meta en la política de privacidad, `META_CAPI_TOKEN` y el consentimiento de la persona | [META_EVENTOS.md](META_EVENTOS.md) |
| `dcasa_fe_pa` | Factura electrónica de la DGI (preparación, PAC simulado) | base, invoice | (1 en `dcasa_brian`) | **Sí** (se instala apagado desde el 2026-12-18) | [FACTURA_ELECTRONICA.md](FACTURA_ELECTRONICA.md) |
| `dcasa_enlace_pago` | Enlace de pago desde Conversaciones, con reloj y freno de agotados | conversaciones, envios, website_dcasa | 1 | No (se apaga en Ajustes de Juan) | Abajo |
| `dcasa_compra` | Un solo enlace donde la clienta completa sus datos una vez, confirma a dónde va y paga; aviso de la hora de corte | enlace_pago, ubicacion, zona_ataque, barras, contactos | — | No (se apaga en Ajustes de Juan) | [ENLACE_DE_COMPRA.md](ENLACE_DE_COMPRA.md) |
| `dcasa_choferes` | «Mis entregas» del chofer (celular y PIN) y Tablero de entregas | envios, ubicacion, socios, correo | 3 en `dcasa_brian` | Sin choferes registrados no cambia nada; correo «en camino» y avisos push apagados | [CHOFERES.md](CHOFERES.md) |
| `dcasa_zona_ataque` | CRM › Zona de Ataque: las ventas a medias, en orden, para escribirles y cerrarlas | conversaciones, sofia, website_sale, sale_crm | 2 | No (se apaga en Ajustes de Juan). No le escribe a nadie | [ZONA_DE_ATAQUE.md](ZONA_DE_ATAQUE.md) |
| `dcasa_seguridad` | Doble factor, bloqueos, accesos, puerta del equipo `/master`, Turnstile, robots.txt | — | — | La obligatoriedad y la puerta dependen de variables | [SEGURIDAD_ACCESO.md](SEGURIDAD_ACCESO.md) |
| `dcasa_sesiones` | Sesiones de Odoo en PostgreSQL y `/dcasa/salud` | — | — | No | [DESPLIEGUE.md](DESPLIEGUE.md) |
| `dcasa_tienda_borde` | Avisa al Worker qué páginas cambiaron (caché de páginas anónimas) | website_dcasa | — | La caché se enciende con `TIENDA_ESTATICA` | [`edge/CONTRATO_CONTENEDOR.md`](../edge/CONTRATO_CONTENEDOR.md) §5 |
| `dcasa_adjuntos_r2` | Guarda fotos y PDF en R2 en vez de la base | — | — | No (con credenciales de R2) | [OPERACION.md › Adjuntos en R2](OPERACION.md) |

## Cómo dependen entre sí

Solo las dependencias entre módulos propios (de cada `__manifest__.py`). Las de Odoo están en cada sección.

```mermaid
flowchart TD
  base[dcasa_base] --> invoice[dcasa_invoice]
  invoice --> abonos[dcasa_abonos]
  base --> socios[dcasa_socios]
  invoice --> socios
  base --> contactos[dcasa_contactos]
  socios --> contactos
  base --> web[website_dcasa]
  socios --> web
  contactos --> web
  web --> catalogo[dcasa_catalogo]
  base --> catalogo
  catalogo --> interfaz[dcasa_interfaz]
  base --> interfaz
  web --> micuenta[dcasa_mi_cuenta]
  socios --> micuenta
  invoice --> micuenta
  micuenta --> google[dcasa_google]
  enlacepago[dcasa_enlace_pago] --> compra[dcasa_compra]
  socios --> google
  interfaz --> conta[dcasa_contabilidad]
  invoice --> conta
  conta --> conso[dcasa_consolidacion]
  conta --> nomina[dcasa_nomina]
  base --> equipo[dcasa_equipo]
  catalogo --> barras[dcasa_barras]
  interfaz --> barras
  invoice --> barras
  brian --> existencias[dcasa_existencias]
  conta --> existencias
  interfaz --> brian[dcasa_brian]
  conta --> brian
  catalogo --> brian
  socios --> brian
  contactos --> brian
  brian --> conv[dcasa_conversaciones]
  conv --> correo[dcasa_correo]
  web --> correo
  interfaz --> guia[dcasa_guia]
  catalogo --> marketing[dcasa_marketing]
  interfaz --> marketing
  barras --> marketing
  brian --> marketing
  interfaz --> envios[dcasa_envios]
  conta --> envios
  brian --> envios
  contactos --> migracion[dcasa_migracion]
  catalogo --> migracion
  invoice --> fe[dcasa_fe_pa]
  web --> borde[dcasa_tienda_borde]
  conv --> sofia[dcasa_sofia]
  contactos --> sofia
  web --> metacat[dcasa_meta_catalogo]
  catalogo --> metacat
  base --> metacat
  web --> metaev[dcasa_meta_eventos]
  contactos --> metaev
  borde --> metaev
  base --> metaev
  web --> foto[dcasa_buscar_foto]
  conv --> foto
  correo --> camila[dcasa_camila]
  marketing --> camila
  sofia --> camila
  seguridad[dcasa_seguridad]
  sesiones[dcasa_sesiones]
  r2[dcasa_adjuntos_r2]
```

`dcasa_seguridad`, `dcasa_sesiones` y `dcasa_adjuntos_r2` no dependen de ningún módulo propio. `dcasa_sesiones` se carga
además como módulo de todo el servidor (`server_wide_modules = base,web,dcasa_sesiones`).

---

## `dcasa_base` — Base

- **Para qué:** la empresa (datos de `data/res_company_data.xml`, con `noupdate`: después se editan en *Ajustes ›
  Empresas*), Panamá (plan contable `l10n_pa`, ITBMS, RUC con DV, USD, zona horaria `America/Panama`, español
  `es_419`), los dos roles de la tienda y las reglas que cierran lo contable a quien solo vende.
- **Depende de (Odoo):** `contacts`, `crm`, `sale_management`, `sale_stock`, `purchase`, `stock`, `account`, `l10n_pa`.
- **Modelos:** `dcasa.humo` (prueba de humo del arranque: columnas que faltan y pantallas clave), `dcasa.mantenimiento`
  (vigilancia de disco, memoria y base; depuración y reporte mensual). Hereda `sale.order.line` (tope de descuento),
  `stock.quant` (existencias solo por Gerencia), `product.template`/`product.product` (precio y costo solo Gerencia,
  código público), `sale.order` (costo y ganancia por línea al confirmar), `res.partner`, `res.company`, `account.move`.
- **Seguridad:** `security/dcasa_roles.xml` (grupos **Vendedora** y **Gerencia**), `security/dcasa_reglas_contables.xml`
  (reglas de registro), `models/campos_contables.py` (campos con grupo de contabilidad).
- **Pantallas y menús:** *Ventas › Hoy › Ventas de hoy* y *Cobros de hoy (caja)*; *Ventas › Facturas*; *Ajustes de
  Ventas › Descuento máximo de la vendedora*. Esconde los reportes del CRM a quien no es gerente de ventas.
- **Crons:** vigilancia horaria de disco, memoria y base; depuración mensual; reporte mensual de tamaños.
- **Apagado de fábrica:** no.

## `dcasa_invoice` — Factura

- **Para qué:** el formato de los documentos con la marca: factura (sello **PAGADO**, monto en letras, Cédula/RUC con
  DV), cotización, pedido de compra, nota de entrega y «nota de entrega fácil», con su QR. «Imprimir documentos» saca
  entrega → factura del cliente → copia de la empresa. Los textos de garantía, cambios y términos se escriben una vez
  (`models/res_company.py`, `TEXTOS_INICIALES`) y después se cambian en *Ajustes › Empresas › Documentos D'CASA*.
- **Depende de (Odoo):** `account`, `sale`, `stock`, `sale_stock`, `purchase`.
- **Modelos:** `dcasa.impresion.paquete` (asistente de impresión), `dcasa.facturas.panel`, `dcasa.documento`,
  `dcasa.qr.mixin`; hereda `account.move`, `sale.order`, `purchase.order`, `stock.picking`, `res.company`.
- **Rutas web:** `/dcasa/doc/<tipo>/<referencia>` (el QR del documento) y `/dcasa/paquete.pdf`.
- **Apagado de fábrica:** no.

## `dcasa_abonos` — Condiciones de abono

- **Para qué:** la hoja «Condiciones de abono» en dos copias (COPIA CLIENTE y COPIA EMPRESA), una hoja cada una, con la
  marca de las facturas. Sale en «Imprimir documentos», marcada en el primer abono. Solo imprime: no cambia la
  contabilidad. El texto inicial está en `models/condiciones.py` (`CONDICIONES_INICIALES`) y se escribe una sola vez; se
  cambia en *Ajustes › Empresas › Documentos D'CASA* (campo `dcasa_abono_condiciones`).
- **Modelos:** el reporte `report.dcasa_abonos.report_condiciones_abono`; hereda `res.company` y el asistente de impresión.
- **Apagado de fábrica:** no.

## `dcasa_socios` — Socios D'CASA (puntos y referidos) y programa de vendedores

- **Para qué:** puntos automáticos al pagarse la factura, referidos (padrino y ahijado), premios, canjes, cumpleaños y
  la app del socio con celular + PIN en `/socios`. También el programa de vendedores (comisión por ventas pagadas, un
  solo nivel). **Ninguna cifra vive en el código:** todas salen de `data/puntos.json`.
- **Depende de (Odoo):** `sale_management`, `account`, `website_sale`.
- **Modelos:** `dcasa.movimiento` (el libro de puntos; nadie lo escribe por RPC), `dcasa.compra`, `dcasa.canje`,
  `dcasa.premio`; vendedores: `dcasa.vend.movimiento` (su libro), `dcasa.vend.comision`, `dcasa.vend.canje`,
  `dcasa.vend.reglas` (las cifras vigentes con versión y fecha), `dcasa.vend.ajustes`; asistentes de ajuste, anulación,
  compra manual, afiliar vendedor y cobrar premio. Hereda `res.partner` (PIN, código de socio, padrino).
- **Pantallas y menús:** app **Socios** (Socios, Canjes, Compras, Libro de puntos, Vendedores, Canjes de vendedores,
  Comisiones, Libro de vendedores, Historial de reglas), *Reportes* (Puntos por vendedora, Pasivo del programa, Costo y
  pasivo de vendedores) y *Configuración* (Premios, Premios para vendedores, Registrar compra a mano, Ajustes del
  programa de vendedores).
- **Rutas web:** `/socios` y sus pasos (`/socios/entrar`, `/registro`, `/pin`, `/cuenta`, `/premios`, `/canjear`,
  `/terminos`, `/salir`…), `/r/<código>` (enlace de referido), `/v/<código>` y `/socios/vendedor*` (vendedores),
  `/vendedores/terminos`.
- **Herramientas de Brian (en `dcasa_brian`):** `saldo_puntos`, `ajustar_puntos` (sensible) y seis de vendedores
  (`consultar_vendedor`, `resumen_programa_vendedores`, `afiliar_vendedor`, `suspender_vendedor`, `reactivar_vendedor`,
  `ajustar_puntos_vendedor`).
- **Crons:** vencer canjes y regalos de cumpleaños (cada hora).
- **Apagado de fábrica:** el programa de vendedores lo controla `vendedores.programaActivo` de `puntos.json` (en este
  commit está encendido); el canje de vendedores externos (`canje.externosHabilitado`) y el canje en efectivo
  (`efectivoHabilitado`) están **apagados** y el servidor los ignora aunque alguien los mande. Reglas no negociables:
  [PERMISOS.md › Socios y Vendedores](PERMISOS.md#reglas-no-negociables-de-socios-y-vendedores).

## `dcasa_mi_cuenta` — Mi cuenta (panel del cliente)

- **Para qué:** `/mi-cuenta` para el cliente: sus compras, cuánto le falta de cada abono, entregas, puntos y datos.
  Entra con celular + PIN (sesión de Socios) o con la cuenta de la tienda (usuario portal). Solo lee.
- **Depende de (Odoo):** `sale_stock`, `website_sale`.
- **Modelos:** `dcasa.mi.cuenta` (arma lo que se muestra, siempre filtrado por la ficha del cliente).
- **Rutas web:** `/mi-cuenta`, `/mi-cuenta/compras`, `/mi-cuenta/compras/<id>`, `/mi-cuenta/facturas/<id>`,
  `/mi-cuenta/puntos`, `/mi-cuenta/datos`; redirige `/socios/cuenta` y el `/my` del cliente de la tienda.
- **Apagado de fábrica:** no.

## `website_dcasa` — Sitio web y tienda

- **Para qué:** el sitio y la tienda con la marca, **mantenidos desde el código**: el constructor visual de Odoo está
  apagado a propósito (guardar con él hace una copia que deja de recibir los cambios del código; ver
  [OPERACION.md › El sitio se edita por código](OPERACION.md)). Paleta y tipografías en
  `static/src/scss/primary_variables.scss`. Páginas legales en `views/legal_templates.xml`. Apartados por la web con
  plazo (`website_dcasa.apartado_dias`), Black Weekend con ventana de fechas, reseñas, SEO y datos estructurados.
- **Depende de (Odoo):** `website_sale`.
- **Modelos:** `dcasa.imagen.variante` (fotos WebP al ancho justo); hereda `website` (número de WhatsApp
  `dcasa_whatsapp_number`, SEO), `sale.order` (apartar), `res.config.settings`.
- **Pantallas y menús:** *Ventas › Hoy › Apartados por vencer*; *Sitio web › Configuración › Ajustes* (WhatsApp de todos
  los botones y días del apartado).
- **Rutas web:** `/visitanos`, `/privacidad`, `/terminos` (y `/terms` → `/terminos`), `/whatsapp`, `/codigo/<código>`,
  `/dcasa/carrito/agregar`, `/dcasa/img/...` y la página de la campaña Black Weekend.
- **Crons:** anular los apartados de la web que nadie reclamó (diario).
- **Apagado de fábrica:** el constructor visual (`dcasa_interfaz.sitio_editable` en 0). Black Weekend solo dentro de su
  ventana (variables `DCASA_BLACK_WEEKEND*`).

## `dcasa_catalogo` — Catálogo

- **Para qué:** carga en Odoo los productos de `data/catalogo.json` (hoy, Baby Caleb: escrito a mano con la lista del
  dueño, con precio, existencias y la «Presentación» de cada variante; sin fotos) y `data/inventario_anterior.csv` (solo
  el encabezado). El mismo producto sirve para inventario, ventas y tienda. Le da a cada producto un código público y la
  columna de stock ordenable. Existencias de prueba solo en staging (`DCASA_STOCK_PRUEBA`). Ver [CATALOGO.md](CATALOGO.md).
- **Ojo para otro negocio:** la carga corre al **instalar** (`post_init_hook`): la base nueva recibe lo que diga
  `catalogo.json`. Ver [REPLICAR.md](REPLICAR.md) §4.
- **Depende de (Odoo):** `website_sale_stock`.
- **Modelos:** sin modelos nuevos; hereda productos y `sale.order` (cotización por WhatsApp).
- **Apagado de fábrica:** no.

## `dcasa_interfaz` — Interfaz

- **Para qué:** la cara de Odoo por dentro: **Inicio** con el tablero del día según el rol (`dcasa.tablero`), menú
  **Estadísticas** (lo más vendido, mejor margen, lo que no se mueve; Gerencia y administradores), íconos propios, la
  barra lateral, el favicon y el manifiesto web, la pantalla de login con la marca, y fuera los avisos de Enterprise
  (salen como «En desarrollo»), el recorrido guiado y OdooBot. Le quita a todos el grupo de diseñador del sitio.
- **Depende de (Odoo):** `website`, `sale_management`, `stock`, `stock_delivery`, `account`, `web_tour`, `mail_bot`.
- **Modelos:** `dcasa.tablero` (cifras del Inicio, comparar ventas), `dcasa.sitio` (vista previa móvil y el candado del
  constructor). Hereda `res.company` (la marca del panel: `dcasa_panel_logo`, `dcasa_panel_icono`,
  `dcasa_panel_color_principal`, `dcasa_panel_color_acento`) e `ir.ui.menu` (los íconos de las apps con esos colores).
- **Rutas web:** `/dcasa_interfaz/marca/hoja/…` (la hoja del panel pintada con los colores de la empresa; con sesión) y
  `/dcasa_interfaz/marca/icono/…` (favicon e íconos del celular hechos de su imagen; públicos).
- **Pantallas y menús:** *Inicio*, *Estadísticas*, *Sitio web › Configuración › Vista previa móvil*, *Ajustes › Marca
  del panel* (administradores: logo, ícono y colores del panel por empresa, en caliente; la web no cambia,
  [MARCA_DEL_PANEL.md](MARCA_DEL_PANEL.md)); reacomoda quién ve *Pagos a proveedores*, *Reportes contables*,
  *Productos* y *Listas de precios*.
- **Apagado de fábrica:** no.

## `dcasa_contabilidad` — Contabilidad

- **Para qué:** reportes contables propios (resumen, estado de resultados, balance general, flujo de efectivo, por
  cobrar, por pagar, balance de comprobación, libro mayor, ITBMS, analítica) en pantalla, Excel y PDF; conciliación
  bancaria con importación de extractos CSV y reglas; presupuestos; cierre de mes guiado; cheques.
- **Depende de (Odoo):** `account`, `analytic`, `account_check_printing`.
- **Modelos:** `dcasa.reporte.contable`, `dcasa.conciliacion`, `dcasa.importar.extracto`, `dcasa.formato.extracto`,
  `dcasa.presupuesto` (+ línea), `dcasa.cierre.mes` (+ paso), `dcasa.atajo.fechas`.
- **Pantallas y menús:** *Contabilidad › Bancos* (Conciliación bancaria, Importar extracto, Reglas de conciliación,
  Formatos de extracto), *Reportes contables* (todos los de arriba y Presupuestos), *Cierre de mes*, y la app **Envíos**
  y «En desarrollo» (pantallas que todavía no existen).
- **Rutas web:** `/dcasa/contabilidad/excel`.
- **Herramientas de Brian (en `dcasa_brian`):** 16 (reportes, comparar periodos, antigüedad de saldos, facturas, pagos,
  conciliar, guía y cierre de mes).
- **Apagado de fábrica:** no.

## `dcasa_consolidacion` — Consolidación

- **Para qué:** estado de resultados, balance general y balance de comprobación de varias empresas del grupo en uno
  (columna por empresa, eliminaciones entre empresas y consolidado), con mapa de cuentas y PDF.
- **Modelos:** `dcasa.consolidacion` (+ línea), `dcasa.consolidacion.mapa`, `dcasa.consolidacion.motor`.
- **Pantallas y menús:** *Contabilidad › Reportes contables › Consolidación* y *Mapa de cuentas (consolidación)*.
- **Apagado de fábrica:** no (solo sirve con más de una empresa).

## `dcasa_nomina` — Nómina

- **Para qué:** fichas de colaboradores, planilla quincenal de Panamá (seguro social, seguro educativo, ISR), décimo
  tercer mes, vacaciones, prima, liquidación, reembolsos en nómina, bono por meta de ventas y su asiento contable. Las
  tasas las valida el contador (`data/nomina_data.xml`). La meta y el % del bono de D'CASA están en
  `data/meta_ventas_data.xml`.
- **Depende de (Odoo):** `hr`, `account`, `mail`.
- **Modelos:** `dcasa.nomina.planilla` (+ línea), `dcasa.nomina.parametros`, `dcasa.nomina.isr.tramo`,
  `dcasa.nomina.config`, `dcasa.nomina.vacacion`, `dcasa.nomina.liquidacion`, `dcasa.nomina.reembolso`,
  `dcasa.nomina.meta.regla`, `dcasa.nomina.meta.bono`.
- **Seguridad:** grupo propio **Administra la nómina** (`group_nomina`), que Gerencia incluye; reglas por empresa; cada
  quien ve solo sus reembolsos.
- **Pantallas y menús:** app **Nómina** (Planillas quincenales, Décimo tercer mes, Colaboradores, Vacaciones,
  Liquidaciones, Reembolsos, Bono por meta, Configuración › Tasas y reglas, Cuentas y diario, Meta de ventas) y, para
  todo el personal, **Mis gastos por reembolsar**.
- **Crons:** poner al día el bono por meta (diario).
- **Apagado de fábrica:** no.

## `dcasa_contactos` — Contactos sin duplicados

- **Para qué:** un celular (con o sin +507), un correo y un RUC/cédula = una sola ficha. Lista de posibles duplicados con
  fusión segura (solo Gerencia, de a una persona), aviso de ficha repetida al cotizar, celular y correo obligatorios
  (con la casilla «Cliente no tiene correo electrónico»). El chat y la tienda reutilizan la ficha que ya existe.
- **Depende de (Odoo):** `hr`, `mail`, `sale_management`, `account`.
- **Modelos:** `dcasa.contacto.duplicado`; hereda `res.partner` (llaves `pa:` / `intl:`) y `sale.order`.
- **Pantallas y menús:** *Socios › Configuración › Posibles duplicados* y *Clientes sin correo o sin celular*.
- **Apagado de fábrica:** no.

## `dcasa_equipo` — Equipo

- **Para qué:** el ícono de marca de **Empleados** y quién ve ese menú (Gerencia, administradores, contabilidad y quien
  administra al personal; la vendedora no). Los datos de las personas viven solo en Odoo.
- **Depende de (Odoo):** `hr`.
- **Apagado de fábrica:** no.

## `dcasa_migracion` — Cargar datos del sistema anterior

- **Para qué:** carga única de clientes, proveedores, productos, existencias, precios de proveedor, ventas y compras
  pendientes, facturas y pagos del año, con «Revisar» (no cambia nada) antes de «Cargar». Los archivos viajan por la
  pantalla de Odoo, nunca por el repositorio (lo vigila una prueba).
- **Modelos:** `dcasa.migracion.carga`.
- **Pantallas y menús:** *Ajustes › Cargar datos del sistema anterior* (solo administradores).
- **Apagado de fábrica:** no, pero solo lo ve el administrador.

## `dcasa_existencias` — Control de existencias

- **Para qué:** mermas, daños, muestras y regalos con su código, su costo, su cuenta (la elige la contadora) y el aviso
  del 0.5 % de lo comprado; reclamo al proveedor en PDF; bitácora de bodega (antes → después, motivo y quién); alertas
  diarias por Telegram a Gerencia; menús, «Deshacer el ajuste», el desecho y los movimientos hacia «Ajuste de
  inventario» solo para Gerencia.
- **Depende de (Odoo):** `stock_account`, `purchase_stock`.
- **Modelos:** `dcasa.existencias.config`, `dcasa.bitacora.bodega`, `dcasa.merma.resumen` y `dcasa.merma.reclamo`
  (asistentes), `dcasa.existencias.alertas` (cron); campos `dcasa_*` en `stock.scrap`.
- **Pantallas y menús:** Inventario › Ajustes › Mermas, daños, muestras y regalos; Inventario › Reportes › Mermas del mes
  y Bitácora de bodega; Inventario › Configuración › Ajustes de bodega y mermas.
- **Apagado de fábrica:** las alertas (y sin umbrales); las cuentas de las mermas vienen vacías.

## `dcasa_barras` — Lector de códigos de barras

- **Para qué:** *Inventario › Escáner*: busca por código, referencia o empaque, muestra foto, precio «+ ITBMS» y
  existencias, con la cámara del celular. Gerencia cuenta el inventario, cambia el precio con rastro y asigna etiquetas
  numeradas de un rollo. *Inventario › Configuración › Códigos de barras* llena los códigos desde la referencia.
  *Inventario › Bodega* (y el acceso del Inicio): las entregas pendientes para despachar o retirar, para tablet; se
  abren con el QR de la nota, se marca lo que sale y se validan.
- **Depende de (Odoo):** `stock`, `stock_delivery`.
- **Modelos:** `dcasa.barras`, `dcasa.barras.asignacion` (+ línea), `dcasa.barras.etiqueta` (historial),
  `dcasa.bodega` (abstracto: el panel de Bodega); campo `delivery.carrier.dcasa_es_retiro`.
- **Apagado de fábrica:** no.

## `dcasa_brian` — Brian, el asistente del panel

- **Para qué:** chat de IA en todas las pantallas (Ctrl + J; en computadora, un botón flotante que no tapa nada en
  las pantallas propias), por Telegram y como servidor MCP, con un solo catálogo de
  herramientas. Todo corre con los permisos de quien conversa; lo sensible pide **Permitir** en una tarjeta; lo
  prohibido no tiene herramienta. Proveedores: Anthropic, OpenAI y compatibles (xAI, Groq, Together, OpenRouter,
  Ollama).
- **Depende de (Odoo):** `mail`, `purchase_stock`.
- **Modelos:** `brian.conversacion`, `brian.mensaje`, `brian.accion` (registro de auditoría, solo lectura),
  `brian.uso` (consumo y costo), `brian.importacion` (+ línea), `brian.telegram.enlace`, `brian.telegram.codigo`;
  abstractos sin superficie RPC: `brian.herramientas`, `brian.proveedores`, `brian.politica`.
- **Pantallas y menús:** app **Brian** (Conversaciones, Telegram, Importaciones de productos para Gerencia; Registro de
  acciones, Consumo de IA y Ajustes para administradores).
- **Rutas web:** `/brian/mcp` y `/brian/telegram/<secreto>` (el borde no las guarda en caché).
- **Herramientas (105, 2026-11-06):** por categoría, catálogo 32, clientes 15, contabilidad 24, generales 6 (pantalla
  actual, ayuda, buscar en todo, abrir, abrir una pantalla propia, la Guía), usuarios 6 y ventas 22. Las de Sofía y Meta
  viven aquí aunque esos módulos no son dependencia (si faltan, la herramienta lo dice). Niveles: lectura,
  construcción, sensible. Lista viva: `grep -rn "@herramienta" addons/dcasa_brian/models`; qué hace cada una:
  [BRIAN.md](BRIAN.md).
- **Crons:** borrar conversaciones viejas y adjuntos huérfanos (mensual).
- **Apagado de fábrica:** el tope de gasto de IA viene en 0 (sin tope) hasta que la dueña ponga la cifra.

## `dcasa_guia` — Guía del negocio

- **Para qué:** «¿Qué necesitas hacer hoy?»: atajos en palabras sencillas a lo que hay que hacer. Las entradas están en
  `data/guia.json` (toda pantalla nueva que un administrador deba encontrar se agrega ahí; regla de `CLAUDE.md`).
- **Modelos:** `dcasa.guia`, `dcasa.guia.uso` (cada quien ve solo su uso).
- **Pantallas y menús:** app **Guía**.
- **Herramientas de Brian (en `dcasa_brian`):** `buscar_en_guia`.
- **Apagado de fábrica:** no.

## `dcasa_marketing` — Marketing y fotos de productos

- **Para qué:** tocar la foto de un producto (ficha, lista y tarjetas de Productos, Escáner) la abre en grande con
  zoom, pasar entre fotos, reemplazar (archivo o cámara), recortar (Cropper.js que trae Odoo), girar, poner como
  principal, quitar y descargar; la galería sube varias a la vez y ordena arrastrando (botón «Fotos del producto» en la
  pestaña Ventas). La app **Marketing**: stock por categoría (más y menos), más vendidos (facturas, la base del
  Inicio), mayor movimiento y más quietos en Semana / 15 días / Mes, y «Fotos» (buscar y subir, con lo que falta
  marcado). Acceso «Marketing» en el Inicio de Gerencia y administradores.
- **Depende de (Odoo):** `website_sale` (las «Imágenes extra»), `html_editor` (el recortador).
- **Modelos:** `dcasa.marketing` (abstracto); métodos `dcasa_fotos*` en `product.template`.
- **Pantallas y menús:** app **Marketing** (Gerencia y administradores); el visor y la galería en Productos y el
  Escáner (cambiar fotos: quien puede editar el producto).
- **Herramientas de Brian (2):** `movimiento_de_productos`, `fotos_que_faltan`.
- **Apagado de fábrica:** no.

## `dcasa_envios` — Envíos (la calculadora)

- **Para qué:** cuánto cuesta un envío desde la tienda. La calculadora busca el lugar como lo dice el cliente (sin
  tildes, abreviaturas, frases, errores de dedo, lugares conocidos) y da el precio con su desglose, «Copiar el precio»,
  la ruta en Google Maps, «¿Quisiste decir…?», «Agregar este lugar» y «Calcular por kilómetros» con la tabla por tramos.
  Reemplaza el «En desarrollo» del menú Envíos (lo apaga; al desinstalar vuelve).
- **Motor:** `motor/` en Python puro (sin Odoo), puerto fiel del HTML de la propuesta: la única fuente de verdad del
  precio (pantalla por RPC, Brian y, mañana, la web y Juan).
- **Depende de (Odoo):** `mail` (historial de la tarifa).
- **Modelos:** `dcasa.envio.lugar` (los lugares; del archivo o agregados en Odoo con quién y cuándo; precio calculado
  para la lista y Excel), `dcasa.envio.tarifa` (una sola; aprobada con quién y cuándo, chatter) con
  `dcasa.envio.cargo` (cargos aparte), `dcasa.envio.importar` (cargar el archivo).
- **Pantallas y menús:** Envíos › **Calculadora** (todos), **Lugares** (todos; edita Gerencia), **Tarifa** (Gerencia y
  administradores).
- **Herramientas de Brian (1):** `cotizar_envio`.
- **Apagado de fábrica:** sin lugares ni tarifa hasta que Gerencia carga el archivo (no están en el repositorio); la
  tarifa nace en revisión; la web no cotiza (ver [ENVIOS.md](ENVIOS.md), «Cómo se encendería en el sitio»). La única
  ruta pública es el **enlace para choferes** (`/envios/choferes/<secreto>`, 2026-11-09), apagado de fábrica: lo
  enciende y lo cambia Gerencia en Envíos › Tarifa (ver [ENVIOS.md](ENVIOS.md), «Enlace para choferes»).

## `dcasa_conversaciones` — Conversaciones (la bandeja de Juan)

- **Para qué:** la bandeja de conversaciones con los clientes (WhatsApp, Telegram, Messenger, Instagram), el traspaso a
  una vendedora, el reparto, el CRM que se ajusta solo y la API privada que usa el Worker de Juan
  (`/dcasa/juan/v1/*`, solo por el service binding del borde). La base de conocimiento de Juan y sus ajustes
  (horario, canales, proveedor de IA, nombre público) viven aquí.
- **Depende de (Odoo):** `crm`, `sale_crm`, `mail`, `bus`.
- **Modelos:** `dcasa.conversacion`, `dcasa.mensaje` (nadie lo escribe por RPC), `dcasa.conversacion.etiqueta`,
  `dcasa.conversacion.lectura`, `dcasa.conocimiento`, `dcasa.pregunta_pendiente`, `dcasa.respuesta.rapida`,
  `dcasa.reparto`, `dcasa.presencia`, `dcasa.juan.ajustes`, `dcasa.juan.panel`, `dcasa.juan.cliente` (llama al Worker),
  `dcasa.juan.costo.dia`, `dcasa.telegram_borrador`.
- **Seguridad:** grupo **Juan (asistente de clientes)** (`group_juan`) para el usuario técnico `juan`, sin permisos
  internos.
- **Pantallas y menús:** app **Conversaciones** (Conversaciones, Resumen, Reparto, Bandeja, Mensajes por enviar,
  Oportunidades, Preguntas sin respuesta (desde 2026-11-09 también vendedoras: «Contestar»); para gerentes de ventas:
  Costos de IA, Conexiones, Conocimiento del bot,
  Configuración › Etiquetas, Respuestas rápidas, Ajustes de Juan).
- **Rutas web:** `/dcasa/juan/v1/mensaje`, `/estado`, `/config`, `/herramientas`, `/herramienta`,
  `/seguimiento/hecho`, `/escribiendo`, `/foto-perfil`, y enlaces firmados de adjuntos.
- **Herramientas:** de Brian, `oportunidades_abiertas`, `resumen_del_crm` y (2026-11-06) `resumen_de_conversaciones`,
  `reparto_de_conversaciones` y `cotizaciones_que_vencen`; (2026-12-02) `ver_conversacion_cliente` y
  `devolver_conversacion_al_asistente` (también el botón «Que siga Caleb» de los avisos) e `importar_contactos` (el CRM
  viejo por MCP, sin duplicar); de Juan (prefijo `juan_`), 13: buscar y ver
  productos, categorías, reglas y saldo de Socios, horario y tienda, buscar en el conocimiento, registrar pregunta sin
  respuesta, crear oportunidad, anotar, etiquetar, pasar a una vendedora y cotizar.
- **Crons:** ajustar el CRM y pedir seguimientos (cada 15 min), reintentar envíos (cada 5 min), foto diaria del gasto
  de IA, limpiar archivos, buscar respuestas de vendedoras, «Disponible» cada mañana, huella de significado del
  conocimiento.
- **Apagado de fábrica:** sin `JUAN_ODOO_TOKEN`/`JUAN_WORKER_TOKEN` la API responde 503 y Odoo arranca igual. Canales de
  fábrica: WhatsApp QR y Telegram encendidos, WhatsApp API oficial, Messenger e Instagram apagados (`models/ajustes.py`;
  en producción, la API oficial está encendida desde el 2026-11-02: [JUAN_CANALES.md](JUAN_CANALES.md)).
  El conocimiento del bot y las preguntas sin respuesta arrancan vacíos (2026-11-18): ninguna ficha de fábrica.

## `dcasa_sofia` — Sofía, la asistente del CRM

- **Para qué:** revisa el CRM con el botón «Organizar con Sofía» y cada mañana, y deja propuestas que una persona aprueba
  o descarta: contestar a quien espera, recordar la cotización que vence, escribirle a tibios y calientes que nadie
  atendió, pedir y guardar el nombre, el correo y el cumpleaños, llamar cuando pasaron las 24 horas de Meta, y repartir
  las oportunidades (Gerencia). No cambia nada por su cuenta y no toca el proceso de Juan ([SOFIA.md](SOFIA.md)).
- **Depende de (Odoo):** `sale_crm`.
- **Modelos:** `dcasa.sofia` (el motor), `dcasa.sofia.propuesta`, `dcasa.sofia.corrida` (historial de revisiones),
  `dcasa.sofia.plantilla` (los mensajes).
- **Seguridad:** cada vendedora ve solo sus propuestas; Gerencia de ventas, todas, y edita los mensajes
  (`security/sofia_security.xml`). Nadie crea ni borra propuestas a mano.
- **Pantallas y menús:** *CRM › Sofía* (y el botón del tablero y la lista del CRM); *CRM › Configuración › Sofía* (Mensajes
  de Sofía, Historial de Sofía); su grupo en *Ajustes de Juan*.
- **Herramientas de Brian (en `dcasa_brian`, 2026-11-06):** `propuestas_de_sofia` y `revisar_con_sofia` (el «Revisar
  ahora»; aprobar sigue siendo de la pantalla).
- **Crons:** «Sofía: revisión del CRM de cada mañana» (mira cada 30 minutos si ya toca).
- **Apagado de fábrica:** no; la revisión de la mañana y el resumen por Telegram se apagan en *Ajustes de Juan*.

## `dcasa_brian_tienda` — Brian, el chat de ventas de la tienda web

- **Para qué:** el chat «Brian de la tienda» de dcasapty.com (aprobado por la dueña el 2026-11-13): la burbuja con el
  robot reemplaza la de WhatsApp, el chat busca muebles, deja el carrito listo, calcula el envío y abre WhatsApp para
  atención personal ([BRIAN_TIENDA.md](BRIAN_TIENDA.md)).
- **Depende de:** `website_dcasa`, `dcasa_conversaciones`.
- **Modelos:** `dcasa.brian.tienda` (abstracto: pase, ajustes, topes), `dcasa.brian.tienda.cupo` (contadores del tope
  de pases, con huella), `dcasa.brian.tienda.calificacion` (estrellas y fecha), `dcasa.brian.tienda.ajustes`
  (pantalla). Hereda `dcasa.juan.ajustes` (`como_json` → `brian_tienda`), `dcasa.juan.panel` (`_costos_extra` →
  `tienda`) y `website`.
- **Rutas:** `/dcasa/brian/v1/pase`, `/carrito`, `/carrito/agregar`, `/carrito/cantidad`, `/carrito/cotizacion.pdf`,
  `/calificar` (públicas, sesión del visitante, CSRF en cabecera).
- **Crons:** «Brian de la tienda: borrar contadores viejos» (diario).
- **Apagado de fábrica:** no (encendido). Sitio web › Brian de la tienda lo apaga; apagado vuelve la burbuja de WhatsApp.

## `dcasa_pago_tilopay` — Pagos con tarjeta y Yappy (Tilopay)

- **Para qué:** cobrar el pedido completo de la tienda y del portal (`/my/orders`) en la página alojada de Tilopay. Odoo nunca
  ve una tarjeta y solo marca pagado lo que Tilopay confirma en una consulta de servidor a servidor ([TILOPAY.md](TILOPAY.md)).
- **Depende de:** `payment`, `account_payment`, `website_sale`, `dcasa_base`.
- **Modelos:** hereda `payment.provider` (código `tilopay`; sin campos de claves: «Claves cargadas», «Entorno» y «Probar conexión», que abre sesión pero no comprueba la llave)
  y `payment.transaction` (`dcasa_tilopay_orden`, `…_consulta`, `…_entorno_visto`, `…_veredicto`). Sin modelos nuevos.
- **Rutas públicas:** `/payment/tilopay/return` (el cliente vuelve) y `/payment/tilopay/webhook` (el aviso del servidor); las
  dos solo sirven para saber qué orden revisar. El reloj de «Estado del pago» (`/payment/status/poll`) también consulta.
- **Crons:** «Tilopay: preguntar por los pagos sin confirmar» (cada 10 minutos; sin proveedor encendido no llama a nadie; lo
  reciente cada 8 minutos, lo viejo cada hora, lo rechazado o cancelado cada 3 horas durante 3 días).
- **Variables (Cloudflare):** `TILOPAY_API_KEY`, `TILOPAY_API_USER`, `TILOPAY_API_PASSWORD` (secretos) y `TILOPAY_ENTORNO`
  (`produccion` solo vale con `DCASA_ENTORNO=produccion`).
- **Apagado de fábrica:** sí. Se ofrece solo con el interruptor de Odoo encendido, las claves cargadas y el interruptor de acuerdo
  con `TILOPAY_ENTORNO` (Habilitado ↔ `produccion`, Modo de prueba ↔ `prueba`).

## `dcasa_comision_web` — La comisión por las ventas del sitio web

- **Para qué:** decisión de Gerencia del 2026-11-19: medir las ventas por internet como una sucursal, calcular el
  porcentaje fijo y la tarifa fija de quienes reciben (empleados de Nómina) y liquidarlos por el periodo que se elija
  ([COMISION_WEB.md](COMISION_WEB.md); diseño y decisiones en [PLAN_COMISION_WEB.md](PLAN_COMISION_WEB.md)).
- **Depende de:** `dcasa_base`, `dcasa_nomina`, `dcasa_invoice`, `dcasa_conversaciones`, `website_sale`, `delivery`.
- **La definición de «venta online» vive en `dcasa_base`** (`models/venta_online.py`: `dcasa_nacio_en_web`,
  `dcasa_via_andres`, `dcasa_llevada_por_vendedora`, `dcasa_creada_por_id`, `dcasa_venta_online`, y
  `account.move._dcasa_factor_online` / `_dcasa_dias_de_cobro_de`), no aquí. Las marcas solo las escribe el código del
  sitio con una llave interna (`website._create_cart` en `website_dcasa`; la herramienta de cotizar de Juan en
  `dcasa_conversaciones`; Andrés marca el suyo, que solo dice por dónde llegó); tener `website_id` no basta y el campo calculado tampoco se escribe a mano: el bono por meta (`dcasa_nomina`), el Inicio (`dcasa_interfaz`) y el programa de vendedores (`dcasa_socios`) la
  usan sin depender de este módulo. Este módulo da el día desde el que rige para las vendedoras
  (`sale.order._dcasa_online_desde`: el «Rige desde» de su primera versión) y decide, al confirmar un pedido de la web, si
  una vendedora lo llevó por el chat de Juan.
- **Modelos:** `dcasa.web.reglas` + `dcasa.web.reparto` (versiones, no se editan ni se borran), `dcasa.web.venta` (una
  fila por factura), `dcasa.web.movimiento` (el libro, en centavos), `dcasa.web.liquidacion` + `…linea`,
  `dcasa.web.ajuste` (asistente para anotar un ajuste con motivo) y `dcasa.web.candado` (dos filas que se escriben para
  serializar la numeración de versiones y la aprobación de liquidaciones; sin acceso para nadie). Hereda `sale.order`,
  `account.move` (ganchos de pago, de notas de crédito, de volver a borrador, anular y borrar, con savepoint),
  `hr.employee` (el usuario y el contacto de la ficha quedan en el chatter) y `payment.transaction`
  (`dcasa_comision_pasarela`). El corte entre el sitio y las vendedoras es **por día de cobro** (hora de Panamá):
  `dcasa.web.reglas._vigente_el`.
- **Crons:** «Comisión web: anotar lo que falte, comparar el libro con la verdad y anotar la tarifa» (diario).
- **Menús:** Nómina › Comisión del sitio web (Ventas del sitio, Liquidaciones, Quiénes reciben, Libro, Reglas), solo
  para «Administra la nómina» (Gerencia lo incluye); y **Pedidos de la página para revisar**, solo para Gerencia (la
  vigilancia de los pedidos que una vendedora llevó o que abrió alguien del equipo).
- **Apagado de fábrica:** nace sin versión de reglas, sin porcentaje y sin tarifa: solo mide.

## `dcasa_camila` — Camila, la asistente del mail marketing

- **Para qué:** el **permiso** del cliente para recibir novedades por correo (cuándo, por dónde y con quién: la casilla
  de la ficha, el enlace firmado «¿Te avisamos de lo nuevo? Sí, quiero» al pie de la factura y de la bienvenida, y el
  correo que dio cuando Sofía se lo pidió para avisarle de promociones) y la **campaña** de cada 15 días: productos en
  tienda, con foto y publicados (lo nuevo, lo más vendido y lo quieto de Marketing), el precio de la tienda en línea, el
  texto de la IA de Brian con revisión de marca (o un texto fijo), la vista previa, la prueba y el envío por **Resend
  Broadcasts** con su propia clave. Los resultados: chats con la marca de la campaña, sus ventas y lo que da Resend
  ([CAMILA.md](CAMILA.md)).
- **Depende de (Odoo):** los de sus módulos propios (`website_sale`, `mail`, `crm`…).
- **Modelos:** `dcasa.camila` (abstracto: la pantalla, el armado, Resend y los crones), `dcasa.camila.campana`,
  `dcasa.camila.linea`, `dcasa.camila.llegada` (chats que llegaron con la marca), `dcasa.camila.destinatario` (quién
  recibió qué campaña y cuándo: el tope de 15 días por cliente, etapa 2); campos `dcasa_promos_*` en `res.partner`
  (permiso y baja, con historial) y `dcasa_camila_correo` en `sale.order` («Vino del correo»). Hereda `dcasa.correo`
  (la línea del pie), `dcasa.conversacion` (la marca en el mensaje del cliente, la etiqueta «Vino del correo» y
  `campana_correo` para Juan), el tablero de Marketing («Crear campaña con estos») y la fusión de fichas.
- **Seguridad:** las campañas son de solo lectura por RPC para el rol Marketing, Gerencia y administradores; todo pasa
  por los métodos de `dcasa.camila`, que exigen el grupo en el servidor. El permiso no se escribe a mano.
- **Pantallas y menús:** *Marketing › Camila* (y *Marketing › Tablero*, lo de siempre); la casilla «Novedades por
  correo» en la ficha del cliente; la página pública `/novedades/si`.
- **Herramientas de Brian:** `estado_campanas`.
- **Crons:** «Camila: preparar el borrador de la campaña» (diario; nunca envía) y «Camila: bajas y contactos con Resend»
  (cada hora).
- **Apagado de fábrica:** **sí** para enviar: sin `RESEND_CAMPANAS_API_KEY` (secreto del panel de Cloudflare, Full
  access) no sale ninguna campaña, y fuera de producción tampoco. El permiso y los borradores funcionan desde el día uno.

## `dcasa_buscar_foto` — Busca con una foto (2026-11-13)

- **Para qué:** en la tienda web, un ícono de cámara dentro de cada caja de búsqueda de productos (la de la cabecera, la
  del menú del celular y la barra de `/shop`, en el sitio `website_dcasa.buscador_botones_extra`). El navegador achica la
  foto (lado mayor de 1024 px, JPEG) y la manda a `POST /shop/foto` (con CSRF); Odoo la valida por sus bytes (JPEG, PNG o
  WebP, hasta 1,5 MB), no atiende más de 3 a la vez por proceso, reserva el cupo de los topes en una transacción corta
  aparte (bajo un cerrojo de PostgreSQL, confirmada antes de seguir) y le pide la lectura al Worker de Juan
  (`POST /odoo/buscar-foto`), que devuelve solo el registro cerrado del lector de imágenes. Con eso busca **solo entre lo
  publicado**: por código leído (el `DC-…` o la referencia exacta) o por categoría y medida. Un comprobante o una cédula
  no se buscan. La foto nunca se guarda (ni en la base, ni en R2, ni en registros, ni en el Worker).
- **Depende de (Odoo):** `website_sale` (por `website_dcasa`).
- **Modelos:** `dcasa.buscar.foto` (la lógica, abstracto), `dcasa.buscar.foto.uso` (una fila por búsqueda: hora,
  resultado y dos huellas, de la sesión y de la conexión (la IPv4 entera o la /64 de la IPv6), que se borran al día siguiente; la fila, a
  los 90 días), `dcasa.buscar.foto.sal` (la sal al azar de cada día para esas huellas; vive dos días) y
  `dcasa.buscar.foto.ajustes` (la pantalla). El interruptor, los topes y el techo del gasto de IA de la foto en el mes
  (5 USD de fábrica) viven en `ir.config_parameter` (`dcasa_buscar_foto.*`).
- **Pantallas y menús:** *Sitio web › Busca con una foto* (Gerencia y administradores): encender o apagar, los topes, el
  techo del gasto de IA de la foto en el mes y cuántas búsquedas hubo. Al cambiar el interruptor avisa al borde para rehacer las páginas guardadas.
- **Rutas:** `/shop/foto` (GET: la página para empezar; `?espera=1`: el aviso cuando el borde frenó una ráfaga; POST:
  los resultados). La política de privacidad (`/privacidad`) gana el párrafo «Busca con una foto».
- **Crons:** borrar las huellas de más de un día, las sales de antes de ayer y las búsquedas de más de 90 (diario).
- **Apagado de fábrica:** **no**: nace encendido. Sin `JUAN_URL`/`JUAN_WORKER_TOKEN`, o con la lectura de imágenes
  apagada en el Worker, la tienda dice «Ahora no podemos buscar por foto» ([CATALOGO.md](CATALOGO.md#busca-con-una-foto)).

## `dcasa_meta_catalogo` — Catálogo para Meta

- **Para qué:** el catálogo de la tienda en línea por una dirección secreta (`/dcasa/meta/catalogo.csv`) que Meta lee
  para los anuncios de catálogo: una fila por variante publicada, precio de la página sin ITBMS, enlace y fotos; etiquetas
  para armar conjuntos (categoría, campaña, existencias, franja de precio, código DC). Nunca la referencia del proveedor,
  el código de barras ni el costo.
- **Depende de (Odoo):** `website_sale_stock`.
- **Modelos:** `dcasa.meta.campana` (campañas para anuncios); campos en `product.template` (p. ej. «No anunciar»).
- **Pantallas y menús:** *Sitio web › Configuración › Anuncios en Meta* (Catálogo para Meta, Campañas para anuncios),
  para Gerencia de ventas y administradores.
- **Apagado de fábrica:** **sí**: la dirección no entrega nada hasta que Gerencia lo enciende ([META_CATALOGO.md](META_CATALOGO.md)).

## `dcasa_meta_eventos` — Meta: píxel y ventas (Conversions API)

- **Para qué:** el píxel de Meta, que el navegador carga solo después de que la persona acepta las cookies, y las
  facturas pagadas hacia la Conversions API por una cola con reintentos (un fallo de Meta nunca hace fallar un cobro).
  Correo y celular solo viajan cifrados (SHA-256) y con el consentimiento de la persona.
- **Depende de (Odoo):** `website_sale`, `account`.
- **Modelos:** `dcasa.meta.evento` (la cola, solo lectura para Gerencia y administradores); campos de consentimiento en
  `res.partner`.
- **Pantallas y menús:** *Sitio web › eCommerce › Eventos enviados a Meta* (Gerencia) y *Sitio web › Configuración ›
  Meta: píxel y ventas* (administradores, con «Enviar evento de prueba»).
- **Crons:** enviar las ventas pagadas (cada 10 min) y borrar lo que ya no hace falta (diario).
- **Apagado de fábrica:** **sí**: nada sale hacia Meta sin el interruptor, la sección de Meta en la política de privacidad,
  `META_CAPI_TOKEN` en el servidor y el consentimiento de la persona ([META_EVENTOS.md](META_EVENTOS.md)).

## `dcasa_correo` — Correo a clientes (Resend)

- **Para qué:** la factura en PDF al registrar un pago (o el abono con lo que falta), la bienvenida a clientes nuevos y
  «Enviar por correo» con la marca, por la API de Resend. El remitente y la dirección de respuesta de fábrica están en
  `models/correo.py` (líneas 34-37) y se cambian en Ajustes.
- **Depende de (Odoo):** `mail`, `account`, `sale`, `sale_management`.
- **Modelos:** `dcasa.correo` (abstracto, sin superficie RPC), `dcasa.correo.envio` (registro de envíos).
- **Pantallas y menús:** *Ventas › Configuración › Correo a clientes* (administradores) y *Correos a clientes
  (enviados)* (Gerencia y administradores).
- **Herramientas de Brian:** `enviar_factura_por_correo`, `enviar_cotizacion_por_correo` y `estado_del_correo`.
- **Crons:** armar pendientes (10 min) y reintentar (15 min).
- **Apagado de fábrica:** **sí**: sin `RESEND_API_KEY` no sale nada, y aun con la clave hay que encender
  `dcasa_correo.enviar_a_clientes` (y `al_pagar`) en Ajustes.

## `dcasa_enlace_pago` — Enlace de pago

- **Para qué:** el botón de la cadena en la caja de respuesta de Conversaciones le saca a la clienta el enlace para pagar su
  cotización: se copia o se le manda por el chat. Con una pasarela publicada (Yappy directo, Tilopay) es la página del
  pedido de Odoo: paga el total sin crear cuenta y la venta se confirma sola. Sin pasarela, el enlace fijo de Yappy de
  Ajustes de Juan con el total exacto, y la captura se revisa en «Pagos por validar».
- **Reloj:** sacar el enlace fija `sale.order.dcasa_enlace_vence`; vencido, la página lo dice y no deja pagar. Antes de
  abrir el pago se revisa la existencia: si ya no alcanza, no cobra y avisa a quien la atiende. Las ventas sin reloj (la
  tienda, el enlace de tarjeta del asistente) siguen como siempre.
- **Reglas en un solo lugar:** `dcasa.enlace.pago` (`models/reglas.py`). Brian: `sacar_enlace_de_pago_en_linea`.
- **Ajustes de Juan:** `enlace_linea_activo`, `enlace_linea_horas` (1 a 72; 8), `enlace_linea_frenar_agotados`.

## `dcasa_compra` — Un solo enlace para completar los datos y pagar

- **Para qué:** con «Un solo enlace para completar los datos y pagar» encendido (de fábrica), el enlace de pago de una
  cotización es `/mi-compra/<id>/<firma>`: pide lo que falta, pregunta a dónde va y lleva a pagar. Una venta ya confirmada
  sigue con la página del pedido.
- **Modelo:** `dcasa.compra.enlace`. **La puerta:** `sale.order._dcasa_compra_por_que_no_paga`.
- **Ajustes de Juan:** `un_solo_enlace`, `aviso_hora_corte`, `hora_corte` (13:00), `hora_corte_sabado` (12:00), `dias_sin_envios` (fechas). Todo en
  [ENLACE_DE_COMPRA.md](ENLACE_DE_COMPRA.md).

## `dcasa_fe_pa` — Factura electrónica DGI (preparación)

- **Para qué:** el terreno para la factura electrónica de la DGI: datos fiscales, documento rFE con CUFE, cola con
  reintentos y contingencia, PAC simulado y el adaptador de **Factura Fácil** (el PAC de Baby Caleb, 2026-12-18).
- **Depende de (Odoo):** `account`, `l10n_pa`.
- **Modelos:** `dcasa.fe.documento`, `dcasa.fe.intento`, `dcasa.fe.anular.wizard`; abstractos `dcasa.fe.pac` y
  `dcasa.fe.pac.simulado` y `dcasa.fe.pac.facturafacil`.
- **Pantallas y menús:** *Contabilidad › Clientes › Factura electrónica (DGI)*.
- **Herramientas de Brian (en `dcasa_brian`):** `estado_factura_electronica`.
- **Crons:** cola de factura electrónica (cada 5 min; no hace nada con la FE apagada).
- **Apagado de fábrica:** **sí** (`l10n_pa_fe_activo` en falso). Se instala (en `ODOO_MODULES` desde el 2026-12-18).

## `dcasa_seguridad` — Seguridad de acceso

- **Para qué:** doble factor (app de códigos y llaves de acceso), obligatoriedad por variable, bloqueo progresivo,
  registro y avisos por Telegram de inicios de sesión, sesiones de administrador con vencimiento, la página
  «Acceso del equipo» (`/master`) que trabaja con la puerta del borde, Turnstile y robots.txt para rastreadores de IA.
- **Depende de (Odoo):** `base`, `web`, `website`, `auth_totp`, `auth_totp_mail`, `auth_passkey`, `auth_timeout`,
  `website_cf_turnstile`.
- **Modelos:** `dcasa.seguridad.acceso` (Accesos al panel, 180 días).
- **Pantallas y menús:** *Ajustes › Usuarios › Accesos al panel* (administradores).
- **Rutas web:** `/master`, la de enrolar el doble factor y `/robots.txt`.
- **Crons:** purgar el registro de accesos (semanal).
- **Apagado de fábrica:** la obligatoriedad (`DCASA_2FA_OBLIGATORIO`), la puerta (`DCASA_PUERTA_*`) y Turnstile
  dependen de variables; ver [PERMISOS.md › Interruptores](PERMISOS.md#interruptores).

## `dcasa_sesiones` — Sesiones en la base

- **Para qué:** las sesiones HTTP de Odoo en PostgreSQL (tabla `dcasa_http_session`), porque el contenedor no tiene
  disco permanente: así sobreviven a reinicios y despliegues. Y la ruta de salud `GET /dcasa/salud` (`ok`, `version`,
  `base_al_dia`, `humo`), que lee el borde para `/__edge/health`.
- **Apagado de fábrica:** no.

## `dcasa_tienda_borde` — Tienda en el borde

- **Para qué:** avisa al Worker qué páginas del sitio cambiaron, para la caché del HTML de visitantes anónimos en
  Workers KV, y certifica qué página se dibujó para un anónimo (`TIENDA_FEED_TOKEN`).
- **Depende de (Odoo):** `website_sale_stock`, `sale`, `account`.
- **Modelos:** `dcasa.tienda.pendiente` (avisos por mandar).
- **Rutas web:** `/dcasa/borde/csrf`.
- **Crons:** avisar a la tienda del borde (15 min) y encender/apagar Black Weekend (horario).
- **Apagado de fábrica:** la caché la decide `TIENDA_ESTATICA` del Worker (en este commit: `off` en producción, `on` en
  staging).

## `dcasa_adjuntos_r2` — Adjuntos en R2

- **Para qué:** guarda el contenido de los adjuntos (fotos, PDF, estilos compilados) en R2, en `adjuntos/<sha1[:2]>/<sha1>`
  del bucket del entorno, en vez de la base (`ir_attachment.location = r2`; con `db` vuelve a la base, sin credenciales).
  **Nunca borra un objeto de R2 al desvincular un adjunto:** un cron lo hace a los 45 días, para que una restauración a un
  momento anterior encuentre sus archivos.
- **Modelos:** `dcasa.adjunto.r2.huerfano`.
- **Crons:** mover según `ir_attachment.location` (30 min) y recolectar objetos sin uso (diario).
- **Apagado de fábrica:** no (con las credenciales `R2_*`).
