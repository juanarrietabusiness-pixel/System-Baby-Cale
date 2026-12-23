# Factura electrónica DGI (Panamá): preparación

Módulo: `addons/dcasa_fe_pa`. Estado al 18 de diciembre de 2026: **conectado a Factura Fácil, el PAC que eligió el
dueño de Baby Caleb, y probado de punta a punta en su ambiente de pruebas** (factura, nota de crédito, reintento,
descarga del CAFE y anulación: ver «Factura Fácil» abajo). Sigue **apagado por defecto**: mientras no se active y no
haya un PAC configurado, Odoo factura exactamente igual que hoy.

## Factura Fácil (el PAC de Baby Caleb, 2026-12-18)

Fuentes: el swagger del ambiente de pruebas (https://qa-api.facturafacil.com.pa/swagger/), su repositorio público de
ejemplos (https://github.com/Factura-Facil/ejemplos: `detailed/CONTEXT.md`, `detailed/AGENTS.md` y las respuestas de
`detailed/respuestas/`) y su guía de activación
(https://docs.facturafacil.com.pa/books/proceso-de-inscripcion-del-cliente/page/como-funciona-el-proceso-de-activacion).
El dominio `backend-qa-api.facturafacil.com.pa` que llega en el correo de credenciales está **deprecado**: se usa
`qa-api.facturafacil.com.pa` (pruebas) y `api.facturafacil.com.pa` (producción).

**Cómo trabaja** (adaptador `models/pac_facturafacil.py`):

- No recibe el XML rFE: recibe **su propio JSON** en `POST /api/pac/reception_fe/detailed/` (cabeceras `X-FF-Company`,
  `X-FF-API-Key` y `X-FF-Branch`). **Ellos firman** con el certificado de la empresa y transmiten a la DGI. El XML que
  arma el módulo queda como control; el `xsd/` no hace falta con este PAC.
- Contesta **en la misma llamada**. HTTP 201 no es «autorizado»: manda `rejected`. Autorizado trae `cufe`,
  `authorization_number` (protocolo), `qr_code_data`, `pdf_url` (el CAFE), `document_uuid` y `process_date`; el módulo
  los guarda (el CUFE del PAC manda sobre el calculado). Rechazo de la DGI: `rejected: true` con `messages[]`; 400:
  validación de la API; 429/503: caja ocupada (un reintento en línea si pide ≤ 5 s; si no, la cola); 401/403:
  credenciales.
- **Número fiscal propio** (`fd_number` = el número DGI de Odoo, sin huecos): un reintento tras un corte devuelve
  `duplicated` con el original en vez de emitir dos veces. El original se adopta solo si es este mismo documento: con
  CUFE, el mismo total, el mismo cliente (RUC o cédula y nombre) y emitido después de que naciera el documento en Odoo.
  Si no (ese número lo usó otra caja, p. ej. su app de punto de venta), se rechaza con el motivo: **Odoo debe tener su
  propio punto de facturación**.
- `_consultar` reenvía el mismo número (seguro por lo anterior). Anular: `POST /api/pac/event/issue/` con
  `type: "AN"`, el CUFE y el motivo (15 a 500 letras). CAFE en PDF: `GET /api/pac/reception_fe/{uuid}/download_cafe/`.
- **Sin el correo de la clienta** en el JSON (si va, Factura Fácil le manda su propio correo): el correo sale por Resend.
  Se enciende con el parámetro de sistema `dcasa_fe_pa.facturafacil_correo` = `1`.
- Los montos se calculan como la API (en `Decimal`; `subtotal = (precio − descuento) × cantidad`, ITBMS redondeado a 2
  por línea, mitad hacia arriba). Si el total no da el de la factura de Odoo, no se envía (queda rechazado con el motivo).
  Un regalo va con precio 0, no con descuento del 100 %. Una forma de pago 99 lleva su descripción (10 a 100 letras).
- **Nunca se imprime un CUFE que no sea el de Factura Fácil**: ellos arman su documento y ponen su propio CUFE, así que
  el que calcula Odoo no vale. Un documento en contingencia (Factura Fácil caída) no imprime bloque fiscal hasta que
  quede autorizado (`dcasa.fe.pac._cufe_propio`).
- **Credenciales solo del entorno**: `FACTURAFACIL_COMPANY`, `FACTURAFACIL_API_KEY` y `FACTURAFACIL_BRANCH`
  (opcional), como secretos en el panel de Cloudflare del Worker (staging con las de pruebas, producción con las de
  producción; no pasan por GitHub). `FACTURAFACIL_URL` (opcional) cambia la dirección. Nunca en git, en la base ni en el
  chat.

**El comprobante espera la autorización** (`account.move._dcasa_fe_retenido`, definido en `dcasa_invoice` y cambiado
aquí): con la FE operando, el comprobante por WhatsApp (el mantenimiento, «Pago correcto» y Brian) y el correo por
Resend esperan a que la DGI autorice, para salir con el CUFE y el QR. Al publicar, la cola se dispara sola (no espera la
vuelta de 5 minutos). Espera solo mientras el documento va camino de autorizarse (por enviar, enviado o contingencia) y
como mucho `dcasa_fe_pa.minutos_espera_comprobante` (30 por defecto) desde que se publicó: después sale igual, sin el
bloque fiscal. Un documento **rechazado** no hace esperar (necesita que alguien lo corrija). Los correos y comprobantes
que esperan no ocupan lugar en la tanda de su cola: si la DGI tarda, no frenan a los demás. «Pago correcto» dice «el comprobante sale solo en unos minutos». Si «Mandar
solo el comprobante de pago por WhatsApp» está apagado, el de «Pago correcto» que esperó se manda con Brian o desde la
pantalla.

**Baby Caleb vende sin ITBMS** (`DCASA_COBRA_ITBMS=0`: sus líneas no llevan impuesto) y la DGI pide el ITBMS de cada
línea. Con **«Líneas sin impuesto como exentas (ITBMS 0 %)»** (`res.company.l10n_pa_fe_sin_impuesto_exento`, Ajustes ›
Facturación y Ajustes › Empresas; MCP `cambiar_factura_electronica`) cada línea sin impuesto va como `00` exento con
ITBMS 0; sin marcar (de fábrica) el documento queda «Rechazado» con el motivo. **Lo decide la contadora** (2026-12-22).
Una línea con su impuesto sigue con el suyo (`account.move.line._l10n_pa_fe_tasa`).

**Por MCP (Brian), 2026-12-22 («Todo lleva MCP»):** `ver_factura_electronica` (configuración, si están las
credenciales —nunca sus valores— y lo que falta), `cambiar_factura_electronica` (sensible: encender o apagar, pruebas o
producción, persona natural o jurídica, punto de facturación de Odoo, líneas sin impuesto como exentas; encender sin
PAC deja Factura Fácil), `poner_ubicacion_dgi` (dirección y ubicación DGI del emisor), `poner_forma_de_pago_dgi`
(código DGI de un diario de cobro), `enviar_a_la_dgi_ahora` (el botón «Enviar a la DGI ahora»; un rechazado ya
corregido se regenera) y `anular_factura_electronica` (sensible). Pruebas: `tests/test_sin_itbms.py` y
`tests/test_brian.py`.

**Auditoría de peores casos (2026-12-22, pedido del dueño: «cada documento emitido lo cobran»).** Fuente del
comportamiento del PAC: su repositorio público de ejemplos (`detailed/CONTEXT.md` y `detailed/respuestas/`). La
respuesta es síncrona (201 autorizado, rechazado o duplicado; 400 validación; 401/403 credenciales; 429/503 «caja
ocupada, NO se emitió»). Con número fiscal propio, reenviar el mismo número devuelve `duplicated` con el original: los
reintentos no emiten dos veces. Pruebas: `tests/test_peores_casos.py`.

| Peor caso | Qué pasa ahora |
|---|---|
| Mala señal o el PAC tarda (> 60 s) después de emitir | Queda «por enviar»; el reintento con el mismo número recibe «duplicado» y se adopta el original (mismo total, cliente y fecha). El nombre se compara sin tildes, signos ni mayúsculas. |
| Botón «Enviar a la DGI ahora» y la cola a la vez (o la pantalla abierta dos veces) | `_tomar_turno` bloquea la fila (`FOR UPDATE NOWAIT`): el segundo no llama al PAC y dice «ya se está enviando». |
| Se toma el número y la transacción se deshace después de emitir | Regla: la llamada al PAC nunca va en la transacción que tomó el número (secuencia sin huecos: el número volvería a la secuencia con la factura ya emitida). `enviar_a_la_dgi_ahora` regenera y deja que la cola mande tras confirmar. |
| Probar en el servidor de producción con credenciales de pruebas | Solo van a la DGI de pruebas las facturas de clientes cuyo nombre empieza por «ZZ» (`_l10n_pa_fe_solo_clientes_prueba`). Ninguna clienta recibe un CUFE de pruebas. |
| Cambiar de pruebas a producción con documentos de prueba pendientes o rechazados | No salen con las credenciales nuevas (`_de_otro_ambiente`): la cola no los toca, el botón lo explica, una prueba rechazada no se regenera y `estado_factura_electronica` los marca. |
| Nota de crédito de una factura que aún no se autoriza | Espera (nace rechazada con el motivo); al regenerar, pasa de «genérica» a «referida» a la original. |
| Un agente repite «haz la nota de crédito» | La segunda se niega: ya tiene nota. |
| Anular sin respuesta clara | Avisa que pudo quedar anulada y que se revise en el panel de Factura Fácil antes de repetir. |
| Documento por enviar o enviado más de 1 hora | Aparece en «piden atención». |
| 429/503 caja ocupada | Un reintento corto en línea; si no, la cola con espera creciente (5, 10, 20… min; a los 6 fallos, contingencia cada 60 min). |

**Lo que queda por confirmar con Factura Fácil (no lo dicen sus fuentes):** si cobran un «duplicado» (reintento); si un
número rechazado por la DGI queda usado (se prueba en QA: un documento que la DGI rechace, corregido y reenviado con
el mismo número); qué contesta anular dos veces y el plazo para anular; si notas de crédito y anulaciones se cobran.

**Paso a producción (cuando lleguen las credenciales reales), en este orden y a una hora tranquila:**
1. `estado_factura_electronica`: ningún documento de prueba por enviar, enviado o en contingencia; las facturas ZZ
   rechazadas, canceladas.
2. `cambiar_factura_electronica encendida=false`.
3. El dueño reemplaza en el Worker `sistemabk` los secretos `FACTURAFACIL_COMPANY`, `FACTURAFACIL_API_KEY` y
   `FACTURAFACIL_BRANCH` por los de producción (nunca en el chat).
4. Subir una **imagen nueva** (un commit nuevo en `main` y Actions › CI/CD › Run workflow con `desplegar_en =
   produccion`, con respaldo): el contenedor lee los secretos solo al arrancar, y «Desplegar» con la misma imagen
   **no** lo reinicia (el log dice «no changes»; comprobado dos veces el 2026-12-23). Avisar al dueño la hora del corte.
5. `cambiar_factura_electronica ambiente=produccion punto_de_facturacion=<el real>`: con un punto distinto del de las
   pruebas, la numeración de producción empieza en 0000000001.
6. `cambiar_factura_electronica encendida=true` y vigilar la primera venta con `estado_factura_electronica`.
**Desde ahí TODA factura de venta (también consumidor final) va a la DGI y Factura Fácil la cobra.**

**Lo que Factura Fácil pide probar en QA antes de dar las credenciales de producción** (su correo, 2026-12-22), y
cómo se cubre aquí (por MCP; pruebas en `tests/test_brian.py`, clase `TestBrianEscenariosDelPac`):

| Escenario del PAC | Cómo se arma |
|---|---|
| Factura a **consumidor final** | Cliente sin RUC (o con cédula). |
| Factura a **contribuyente** | `actualizar_cliente` (RUC y DV) + `poner_datos_fiscales_cliente` (contribuyente, natural o jurídica, ubicación DGI). |
| Factura al **Gobierno** | Igual que contribuyente con `tipo_receptor=gobierno`; cada producto con su CPBS (`poner_codigo_cpbs`). |
| Factura a **extranjero** | Su pasaporte en el RUC (`actualizar_cliente`) + `poner_datos_fiscales_cliente` (extranjero, país). |
| **Nota de crédito** | `crear_nota_de_credito` (borrador por el total, referida a la factura autorizada) → `publicar_factura`. |
| **Descuento de línea** | `agregar_linea_factura` con `descuento` (%). |
| **Descuento global** | `agregar_descuento_global` (monto): línea negativa; la FE lo reparte como descuento de las líneas. |
| **CUFE** | Usamos el de Factura Fácil (`_cufe_propio` = False): no hay CUFE propio que revisar. |

**Probado contra el ambiente de pruebas** (2026-12-18, base local con el adaptador real): una factura de consumidor
final con descuento del 10 % quedó autorizada por la DGI de pruebas (código 0260) con su CUFE, protocolo, QR y CAFE; el
reintento con el mismo número devolvió el original (mismo CUFE); una nota de crédito 04 referida por CUFE quedó
autorizada; una segunda factura se anuló. El CAFE de Factura Fácil muestra a la empresa como la registró en su panel.

**Auditoría del 2026-12-18 (los peores casos, ya corregidos y con pruebas en `tests/test_auditoria.py`):**

- *Un cobro frenado por la DGI.* Antes, si a la factura le faltaba un dato fiscal (dirección o ubicación del cliente
  empresa, un ITBMS) o llevaba una línea negativa, **no se publicaba**, y con ella fallaban «Pago correcto», el pago en
  línea de la tienda y Brian. Ahora se publica igual y su documento queda «Rechazado» con la lista de lo que falta, sin
  gastar número DGI, con una nota en la factura; se corrige y se usa «Regenerar». Quien prefiera frenar la publicación
  marca «Exigir los datos fiscales antes de publicar» (Ajustes › Facturación). Si el documento no se puede armar por
  cualquier otra razón, tampoco frena: queda rechazado con el motivo.
- *Rebajas.* El premio de Socios y la promoción del envío son líneas negativas, que la DGI no admite como ítem. Ahora
  van como **descuento** de las líneas vendidas con su mismo ITBMS (la promoción, del mismo envío; el premio, de lo más
  grande), con el ITBMS recalculado por línea. Si por un centavo de redondeo no cuadra con el total de Odoo, prueba
  otro reparto; si ninguno cuadra, el documento queda rechazado con el motivo antes de enviarse.
- *La cola.* Cada documento se confirma aparte (si el cron se corta, lo ya autorizado no se pierde); uno que revienta
  cuenta como falla de comunicación y no frena a los demás; si se acaba el tiempo del cron, sigue en una vuelta que se
  pide enseguida.
- *La forma de pago.* Una factura de contado recién publicada y sin pago espera hasta 10 minutos
  (`dcasa_fe_pa.minutos_gracia_sin_pago`) a que se registre el cobro, para informar Yappy, tarjeta, etc. y no la forma
  por defecto. Un abono informa lo pagado por su diario y lo que falta con la forma por defecto de la empresa (antes
  iba todo con la de por defecto). El botón «Enviar a la DGI ahora» no espera.
- *Fechas.* Un documento rechazado nunca existió ante la DGI: al regenerarse se emite con la fecha de ese momento, no
  con la del primer intento.

**Por confirmar con Factura Fácil:** si conviene mandar `issue_type` 02 en contingencia (hoy siempre va 01, como
recomiendan); el plazo máximo para anular; el catálogo de unidades (`mu`, hoy no se manda); y qué punto de
facturación reservarle a Odoo si también se usa su app.

**Activación (lo hace el dueño, guía de Factura Fácil):** (1) firma electrónica (Aviso de Operación, cédula y solicitud
de apoderado en eTax; 48 a 72 horas hábiles), (2) Declaración Jurada de adopción en eTax, (3) aceptar a Factura Fácil
como PAC en eTax. Si piden el «QR de seguridad» y no se viene de otro PAC: «Anular el QR». Con eso llegan las
credenciales de producción.

## Cómo leer este documento

Cada dato lleva una etiqueta:

| Etiqueta | Qué significa |
|---|---|
| **VERIFICADO** | Comprobado contra un dato real de la DGI (p. ej. un CUFE publicado por su portal). |
| **SEGÚN FUENTE OFICIAL** | Lo dice una página de la DGI o del MEF (leída en el resultado de búsqueda, no completa). |
| **SEGÚN FUENTE SECUNDARIA** | Lo dicen implementaciones abiertas o guías de terceros que citan la Ficha Técnica. |
| **NO VERIFICADO** | No se pudo confirmar. Hay que preguntarlo al PAC o leerlo en la Ficha Técnica. |

**Limitación de esta investigación:** desde el entorno de desarrollo el acceso a
`dgi.mef.gob.pa` (y a la mayoría de los sitios de terceros) estaba bloqueado por la red. La
Ficha Técnica y el XSD oficiales **no se pudieron descargar ni leer completos**. Lo
oficial se tomó de los resultados de búsqueda (título, fragmento y URL) y la estructura del
XML de tres repositorios públicos en GitHub. Antes de encender en producción, hay que
contrastarlo con la Ficha vigente y validarlo contra el XSD (ver «Qué falta»).

## Fuentes (consultadas el 2026-10-02)

Oficiales (DGI / MEF):

1. Ficha Técnica de la FE para los PAC, V1.00, revisión de abril de 2025 (PDF):
   https://dgi.mef.gob.pa/_7facturaelectronica/source/F-T%C3%A9cnica%20de%20Factura%20Electr%C3%B3nica%20para%20los%20Proveedores%20de%20Autorizaci%C3%B3n%20Calificados%20V1.00-Abril2025.pdf
2. Página «Ficha Técnica PAC» (esquemas, paquete `PS_FE_1.00.zip` con `FE_v1.00.xsd`):
   https://dgi.mef.gob.pa/_7facturaelectronica/ftPAC
3. Listado de Proveedores Autorizados Calificados (PAC): https://dgi.mef.gob.pa/_7FacturaElectronica/Proveedorespac
4. Base legal de la factura electrónica: https://dgi.mef.gob.pa/_7FacturaElectronica/Blegales
5. Modalidad Facturador Gratuito: https://dgi.mef.gob.pa/_7FacturaElectronica/f-Gratuito
6. Preguntas frecuentes FE: https://dgi.mef.gob.pa/_7FacturaElectronica/fpreguntas
7. MEF, «La DGI establece normas para la adopción de la factura electrónica» (Decreto Ejecutivo 766):
   https://www.mef.gob.pa/2021/01/la-dgi-establece-normas-para-la-adopcion-de-la-factura-electronica/
8. Portal de consultas (CUFE y QR reales usados para verificar el algoritmo):
   - https://dgi-fep.mef.gob.pa/Consultas/FacturasPorCUFE/FE01200000045400-2-299934-0900002022050500000000389990117686690628
   - https://dgi-fep.mef.gob.pa/Consultas/FacturasPorQR?chFE=FE0120000000138-289-35920-0489172020090301000861280010117979798825&iAmb=1&digestValue=…&jwt=…

Secundarias:

9. `Electronic-Signatures-Industries/dgi-fe` (TypeScript; CUFE, catálogos, modelos del XSD):
   https://github.com/Electronic-Signatures-Industries/dgi-fe
10. `nomadic-coding/dgi` (Odoo 18, `l10n_pa_edi` para el PAC The Factory HKA; catálogos y reglas):
    https://github.com/nomadic-coding/dgi
11. `Factura-Facil/estandar-fe-retail-fer` (ejemplo de rFE con el orden de `gDGen` y `gItem`):
    https://github.com/Factura-Facil/estandar-fe-retail-fer
12. Cambios a la Ficha Técnica vigentes desde el 22-04-2025: https://www.prospectiva.com.mx/?p=17823
13. Resolución 201-6299 de 2025 (umbral del Facturador Gratuito):
    https://enlaceglobal.com.pa/resolucion-201-6299-en-panama/ ·
    https://www.gosocket.net/centro-de-recursos/nuevos-obligados-a-implementar-sistema-pac-2026/ ·
    https://blog.alegra.com/panama/facturador-gratuito-dgi/
14. Contingencia (72 h): https://cuenti.com.pa/factura-contingencia-panama/
15. Validar FE (CUFE, CAFE, QR): https://blog.alegra.com/panama/validar-factura-electronica-en-panama/

## Marco legal y el papel del PAC

- **Ley 256 de 26 de noviembre de 2021**: crea el Sistema de Factura Electrónica de Panamá
  (SFEP) y su obligatoriedad progresiva. SEGÚN FUENTE SECUNDARIA (13, 7).
- **Decreto Ejecutivo 766 de 29 de diciembre de 2020**: normas de adopción y figura del
  Proveedor Autorizado Calificado (PAC). SEGÚN FUENTE OFICIAL (7).
- **Resolución 201-6299 de 2025**, vigente desde el **1 de enero de 2026**: el Facturador
  Gratuito de la DGI solo puede usarlo quien tenga ingresos brutos anuales de hasta
  B/.36,000 **y** emita como máximo 100 documentos al mes; quien supere cualquiera de los dos
  debe contratar un PAC. SEGÚN FUENTE SECUNDARIA (13).
- **PAC vs. Facturador Gratuito**: el PAC recibe el documento del sistema del contribuyente
  (este módulo), lo valida, lo transmite a la DGI y devuelve la **autorización de uso**
  (protocolo) con el CUFE y el QR. El Facturador Gratuito es la aplicación web/móvil de la
  DGI para pequeños contribuyentes y no se integra con Odoo. SEGÚN FUENTE OFICIAL (5) y
  SECUNDARIA (13). Por volumen, D'CASA casi seguro necesita PAC (NO VERIFICADO: depende de
  sus ingresos declarados; confirmarlo con el contador).
- El PAC guarda copia del documento y su autorización por 60 días continuos a disposición
  del emisor y de la DGI. SEGÚN FUENTE SECUNDARIA (búsqueda sobre el DE 766).

### PAC autorizados (listado DGI, fuente 3; leído en el resultado de búsqueda)

| PAC | Resolución |
|---|---|
| Sistema de Producción Desarrollo y Administración STK Panamá, S.A. | 201-9718 |
| The Factory HKA Corp | 201-9719 |
| Electronic Business Intelligence, Corp (EBI) | 201-9721 |
| Hypernova Labs, S.A. | 201-0039 |
| Satcomla S.A. | 201-0040 |
| Gurusoft, S.A. | 201-0528 |
| eMagic S.A. | 201-1305 |
| Infile, S.A. | 201-3670 |
| Digifact Servicios, S.A. | 201-4219 |

También aparecen Soluciones de Punto de Venta S.A., TopManage de Panamá S.A. e Ideati S.A.
(sin número de resolución en el fragmento). **El listado cambia: confirmarlo en la página de la
DGI el día que se contrate.**

## El documento electrónico (rFE)

- Formato **rFE versión 1.00** (`dVerForm = 1.00`), Ficha Técnica V1.00 con la revisión
  vigente desde el 22-04-2025 (nombres de emisor/receptor hasta 200 caracteres, campo de
  «otros gastos», formato de teléfonos B309/B408, correo del receptor hasta 100). SEGÚN
  FUENTE SECUNDARIA (12).
- Esquema: `FE_v1.00.xsd`, dentro de `PS_FE_1.00.zip`. SEGÚN FUENTE OFICIAL (2). **No
  descargado.** Lugar previsto: `addons/dcasa_fe_pa/xsd/FE_v1.00.xsd`; al copiarlo ahí, cada
  documento se valida al generarse (`validacion_xsd`) y se activa el test `test_xsd`.
- Espacio de nombres: `http://dgi-fep.mef.gob.pa`. NO VERIFICADO contra el XSD (un ejemplo
  de terceros usa `http://dgi-fep.mef.gob.pa/wsdl/FeSimple`).
- Firma XMLDSig: la exige el formato; no la hace este módulo. Según el PAC, firma el PAC o
  el emisor con su certificado. Pregunta abierta para el PAC.

Estructura que genera `models/generador.py`:

```
rFE
├─ dVerForm, dId (= CUFE)
├─ gDGen: iAmb, iTpEmis, [dFechaCont, dMotCont], iDoc, dNroDF, dPtoFacDF, dSeg, dFechaEm,
│         iNatOp, iTipoOp, iDest, iFormCAFE, iEntCAFE, dEnvFE, iProGen, [iTipoTranVenta], [dInfEmFE]
│  ├─ gEmis: gRucEmi(dTipoRuc, dRuc, dDV), dNombEm, dSucEm, [dCoordEm], dDirecEm,
│  │         gUbiEm(dCodUbi, dCorreg, dDistr, dProv), dTfnEm*, dCorElectEmi*
│  ├─ gDatRec: iTipoRec, [gRucRec], [dNombRec], [dDirecRec], [gUbiRec], [gIdExt(dIdExt, dPaisExt)],
│  │           dTfnRec*, dCorElectRec*, cPaisRec
│  └─ gDFRef* (notas de crédito 04): gRucEmDFRef, dNombEmRef, dFechaDFRef, gDFRefNum/gDFRefFE/dCUFERef
├─ gItem*: dSecItem, dDescProd, [dCodProd], dCantCodInt, [dCodCPBSabr, dCodCPBScmp],
│          gPrecios(dPrUnit, [dPrUnitDesc], dPrItem, dValTotItem), gITBMSItem(dTasaITBMS, dValITBMS)
└─ gTot: dTotNeto, dTotITBMS, dTotGravado, [dTotDesc], dVTot, dTotRec, dVuelto, iPzPag, dNroItems,
         dVTotItems, gFormaPago*(iFormaPago, [dFormaPagoDesc], dVlrCuota), [gPagPlazo*]
```

- El orden de `gDGen` (salvo `dSeg` e `iTipoTranVenta`) y de los primeros campos de `gItem`
  y `gTot` coincide en dos fuentes independientes (9, 11). SEGÚN FUENTE SECUNDARIA.
- El resto del orden, los nombres de `gDFRef`, `gIdExt`, `gFormaPago` y `gPagPlazo`, y los
  formatos (decimales, teléfonos, fechas) son NO VERIFICADOS hasta validar contra el XSD.
- Fechas: `AAAA-MM-DDThh:mm:ss-05:00` (Panamá no tiene horario de verano). SEGÚN FUENTE
  SECUNDARIA (9, 10, 11).

### CUFE — VERIFICADO

66 caracteres. Se comprobó contra los dos CUFE reales de la fuente 8; el test
`test_cufe_reconstruye_los_reales` arma ambos desde sus campos y obtiene exactamente el mismo
texto, dígito incluido.

```
'FE' + iDoc(2) + dTipoRuc(1) + dRuc rellenado con ceros a la izquierda a 20 + '-' + dDV(2)
     + dSucEm(4) + fecha de emisión AAAAMMDD(8) + dNroDF(10) + dPtoFacDF(3) + iTpEmis(2)
     + iAmb(1) + dSeg(9) + dígito verificador(1)
```

Dígito verificador: Luhn (módulo 10) sobre todo lo anterior **sin** «FE», cambiando cada
carácter no numérico por el segundo dígito de su código ASCII (`-` = 45 → `5`). El emisor
puede calcularlo; si el PAC devuelve otro, manda el del PAC.

### QR — formato VERIFICADO, contenido lo da el PAC

`https://dgi-fep.mef.gob.pa/Consultas/FacturasPorQR?chFE=<CUFE>&iAmb=<1|2>&digestValue=<…>&jwt=<…>`
(producción; en pruebas `dgi-fepst.mef.gob.pa`). `digestValue` sale de la firma y `jwt` de la
DGI: el QR completo lo devuelve el PAC y el módulo lo guarda tal cual. El CAFE (comprobante
auxiliar impreso) lleva CUFE y QR.

### Catálogos (en `models/catalogos.py`)

| Campo | Valores | Estado |
|---|---|---|
| iAmb (ambiente) | 1 producción, 2 pruebas | SEGÚN FUENTE SECUNDARIA; el QR real lleva iAmb=1 |
| iTpEmis (emisión) | 01 previa normal, 02 previa contingencia, 03 posterior normal, 04 posterior contingencia | SEGÚN FUENTE SECUNDARIA |
| iDoc (documento) | 01 factura interna, 02 importación, 03 exportación, 04 NC referente a FE, 05 ND referente a FE, 06 NC genérica, 07 ND genérica, 08 zona franca, 09 reembolso | SEGÚN FUENTE SECUNDARIA (9, 10 coinciden; 10 agrega «10 operación extranjera») |
| iNatOp | 01 venta, 02 exportación, 11 devolución (NC) … | SEGÚN FUENTE SECUNDARIA |
| iTipoRec (receptor) | 01 contribuyente, 02 consumidor final, 03 gobierno, 04 extranjero | SEGÚN FUENTE SECUNDARIA (9, 10) |
| dTipoRuc | 1 natural, 2 jurídico | VERIFICADO (posición en el CUFE) |
| dTasaITBMS | 00 exento, 01 7 %, 02 10 %, 03 15 % | SEGÚN FUENTE SECUNDARIA (9, 10) |
| iFormaPago | 01 crédito, 02 contado/efectivo, 03 tarjeta crédito, 04 tarjeta débito, 05 fidelización, 06 vale, 07 tarjeta regalo, 08 transferencia/ACH, 09 cheque, 99 otro | 01–08 y 99 SEGÚN FUENTE SECUNDARIA; 09 solo en una fuente |
| iPzPag | 1 inmediato, 2 a plazo, 3 mixto | SEGÚN FUENTE SECUNDARIA |
| iFormCAFE / iEntCAFE | 1 sin CAFE, 2 cinta/papel, 3 carta/electrónico | SEGÚN FUENTE SECUNDARIA |
| CPBS (Codificación Panameña de Bienes y Servicios) | 4 dígitos (abreviado: 2) | obligatorio con receptor Gobierno: SEGÚN FUENTE SECUNDARIA (10) |
| Ubicación (dCodUbi) | catálogo de provincia-distrito-corregimiento de la DGI | NO VERIFICADO el formato exacto |

### Contingencia y anulación

- Contingencia: se emite con `iTpEmis = 02`, `dFechaCont` (inicio) y `dMotCont` (15 a 150
  caracteres) y se transmite al volver la conexión. Plazo de **72 horas**: SEGÚN FUENTE
  SECUNDARIA (14), NO VERIFICADO en la norma. El módulo solo **avisa** pasado ese plazo.
- Anulación: evento sobre una FE autorizada, solo si la operación no ocurrió; no se puede
  revertir; anular una venta real puede ser sancionado. SEGÚN FUENTE SECUNDARIA (búsqueda
  sobre la Ficha). Plazo máximo para anular: NO VERIFICADO.
- Notas de crédito: la 04 referencia el CUFE de la FE original; la 06 es genérica.

## Qué hace el módulo `dcasa_fe_pa`

**Apagado por defecto.** Se enciende en Ajustes → Facturación → «Factura electrónica DGI»
(o Ajustes → Empresas → pestaña «Factura electrónica (DGI)»): `l10n_pa_fe_activo` y un PAC en
`l10n_pa_fe_adaptador`. Sin las dos cosas no se valida, no se crea nada y no se imprime nada
nuevo (tests `TestApagado`).

Datos fiscales (todos opcionales mientras esté apagado):

| Dónde | Campos |
|---|---|
| Empresa | tipo de contribuyente, sucursal (4 dígitos, 0000), coordenadas, ubicación DGI, formato y entrega del CAFE, forma de pago por defecto, reintentos, modo contingencia (inicio y motivo), ambiente (pruebas/producción). RUC y DV: los de `dcasa_base`. |
| Cliente | tipo de receptor y de contribuyente (si están vacíos se deducen: extranjero si el país no es Panamá; contribuyente si tiene RUC con DV; si no, consumidor final), ubicación DGI. RUC/cédula y DV: los de `dcasa_base`. |
| Producto | código CPBS (4 dígitos). |
| Impuesto | código DGI de la tasa ITBMS (vacío: se deduce de 0/7/10/15 %). |
| Diario de ventas | punto de facturación (001–999). La numeración DGI (10 dígitos) es propia por punto y tipo de documento, sin huecos y sin reinicio anual (`ir.sequence` *no_gap*). |
| Diario de banco/caja | forma de pago DGI con que se informa un pago hecho por ese diario. |

Flujo:

1. Al **publicar** una factura o nota de crédito de un diario de ventas, se revisan los datos. Si falta algo (RUC, DV,
   dirección, ubicación, ITBMS por línea, CPBS para Gobierno, moneda USD…), la factura **se publica igual** y su
   documento nace «Rechazado» con la lista en español y una nota en la factura (con «Exigir los datos fiscales antes de
   publicar», `l10n_pa_fe_exigir_datos`, no se publica). Las líneas negativas (premio, promoción del envío) van como
   descuento de lo vendido con el mismo ITBMS.
2. Nace su `dcasa.fe.documento` (número, CUFE, XML) en `por_enviar`, o en `contingencia` si la
   empresa está en modo contingencia. El número DGI se toma solo cuando el documento se puede armar.
3. El cron «cola de factura electrónica» (cada 5 min, y en cuanto se publica una factura) envía lo pendiente y consulta
   lo que el PAC recibió (`enviado`), cada documento confirmado aparte. Fallo de comunicación: espera creciente (5, 10, 20… hasta 120 min);
   tras N fallos seguidos (6 por defecto) pasa a **contingencia**, se reemite con `iTpEmis=02`
   y se sigue intentando cada hora.
4. `autorizado`: guarda CUFE, QR, protocolo y fecha; la factura impresa de `dcasa_invoice`
   agrega un bloque con QR, número DGI, CUFE, protocolo y la URL de consulta. En contingencia
   imprime el CUFE con la leyenda «pendiente de autorización», solo si el PAC usa el CUFE de Odoo (Factura Fácil no).
5. `rechazado`: se muestra el error y queda una nota en la factura; la factura puede volver a borrador, corregirse y
   publicarse de nuevo (o botón «Regenerar»): se reemite con **el mismo número** y la fecha de ese momento.
6. Una factura con documento vivo no vuelve a borrador ni se cancela: se corrige con nota de
   crédito (04, referencia el CUFE) o se **anula ante la DGI** (asistente con motivo); ya
   anulada, Odoo permite cancelarla.

Inmutabilidad: el documento no se borra; número, punto, tipo y factura no cambian; un
autorizado solo pasa a anulado. Cada operación con el PAC queda en `dcasa.fe.intento`, que no
se edita ni se borra.

Seguridad: Facturación y el lector contable solo **leen**; los botones exigen
`account.group_account_invoice` antes de trabajar con sudo (lista blanca en
`dcasa_base/tests/test_superficie_rpc.py`). Los adaptadores de PAC no exponen nada por RPC.

Combos (cama + colchón, tipo «Combo» de Odoo): la factura lleva el combo como un **título** sin importe y debajo sus
piezas (la cama y el colchón), cada una con su precio repartido y su ITBMS. A la DGI van **dos ítems** (las piezas), con
la tasa de cada una; el título no viaja, no hay ítems en cero y el total es el mismo (`dcasa_fe_pa/tests/test_combos.py`).

Brian: herramienta de solo lectura `estado_factura_electronica` (en
`dcasa_brian/models/herramientas_fe.py`): conteo por estado y lo que pide atención
(rechazados y contingencias de más de 72 h).

### PAC simulado (pruebas y staging)

`l10n_pa_fe_adaptador = simulado` no sale a internet. Comprueba que el XML se lea y que el
CUFE cuadre, y responde según el parámetro de sistema `dcasa_fe_pa.simulado_modo`:
`autorizar` (por defecto), `rechazar`, `caido` o `pendiente`. Su QR apunta al ambiente de
pruebas de la DGI y dice `SIMULADO`.

### Cómo enchufar un PAC real

```python
# addons/dcasa_fe_pa/models/pac_hka.py   (ejemplo de nombre)
class DcasaFePacHka(models.AbstractModel):
    _name = 'dcasa.fe.pac.hka'
    _inherit = 'dcasa.fe.pac'
    _description = 'PAC The Factory HKA'

    def _enviar(self, documento):      # documento.payload = rFE sin firmar
        ...  # firmar si el contrato lo pide, POST al PAC con timeout
        return {'resultado': 'autorizado', 'cufe': ..., 'qr': ..., 'protocolo': ..., 'fecha': ...,
                'respuesta': texto_crudo}
        # o {'resultado': 'recibido'} (asíncrono), {'resultado': 'rechazado', 'mensaje': ...},
        #   {'resultado': 'error_comunicacion', 'mensaje': ...} (la cola reintenta)
    def _consultar(self, documento): ...
    def _anular(self, documento, motivo): ...   # → {'resultado': 'anulado', 'fecha': ...}
    def _descargar(self, documento, tipo): ...  # 'xml' | 'cafe' → bytes

# y en res.company:
l10n_pa_fe_adaptador = fields.Selection(selection_add=[('hka', 'The Factory HKA')],
                                        ondelete={'hka': 'set null'})
```

- Credenciales del PAC en variables de entorno del contenedor (`DCASA_FE_PAC_USUARIO`,
  `DCASA_FE_PAC_CLAVE`, …), nunca en git ni en la base sin cifrar.
- Si el PAC no recibe el rFE en XML sino su propio JSON (HKA usa su API `Enviar`), el
  adaptador traduce desde el XML o desde `account.move._l10n_pa_fe_datos()`.
- Errores de red o tiempo de espera: cualquier excepción del adaptador se trata como falla de
  comunicación y no tumba la cola.

## Qué falta para encender (con PAC)

1. ~~Contratar el PAC~~: Factura Fácil (2026-12-18). Falta su activación (ver arriba).
2. ~~XSD oficial~~: no hace falta con Factura Fácil (ellos arman y firman el XML).
3. ~~Adaptador real~~: `models/pac_facturafacil.py`, con sus pruebas (`tests/test_facturafacil.py`).
4. Cargar los datos fiscales: ubicación DGI de la empresa (código, corregimiento, distrito,
   provincia), sucursal y punto de facturación; tipo de receptor y ubicación de los clientes
   empresa; forma de pago DGI en cada diario de cobro (Efectivo, Yappy, Tarjeta, y desde el 23 oct Visa, Mastercard
   y American Express → tarjeta de crédito, Clave → tarjeta de débito; KrediYa, Crediviva y Tafi → la contadora).
5. ~~Agregar `dcasa_fe_pa` a `ODOO_MODULES`~~ (2026-12-18; queda apagado al instalarse). Probar en staging con el
   ambiente de pruebas (iAmb=2) y las credenciales de pruebas como secretos del Worker de staging; luego producción.
6. Revisar con el PAC/contador si la factura impresa de D'CASA sirve como CAFE o si hay que
   imprimir el CAFE del PAC (`_descargar(..., 'cafe')`).

## Preguntas para la dueña y el contador

1. ¿Los ingresos brutos de D'CASA superan B/.36,000 al año o se emiten más de 100 documentos al
   mes? (Si sí, el PAC es obligatorio desde el 1-1-2026 según la Res. 201-6299.) ¿Hoy se usa
   impresora fiscal o el Facturador Gratuito? ¿Desde qué fecha debe estar emitiendo FE?
2. ¿Qué PAC prefieren (precio por documento, soporte, integración con Odoo)?
3. Código de ubicación DGI del local (provincia-distrito-corregimiento) y si hay más de una
   sucursal o caja (cada caja puede ser un punto de facturación).
4. Forma de pago DGI de **Yappy** (¿08 transferencia o 99 otro?) y de los abonos/apartados.
5. ¿Las facturas a plazo/crédito existen? ¿Se venden productos exentos o al Gobierno (CPBS)?
6. ¿El cliente recibe el comprobante en papel, por correo o por WhatsApp? (iEntCAFE)
7. ¿Se factura en dólares siempre? (El módulo solo emite en USD.)

## Qué pedirle al PAC al contratarlo

- Resolución vigente de la DGI que lo autoriza y SLA (disponibilidad, tiempos de respuesta).
- API (REST/SOAP) con ambiente de pruebas, credenciales, límites y ejemplos; si acepta el rFE
  en XML de la Ficha o solo su formato propio.
- Quién firma el documento (certificado del emisor o del PAC) y cómo se gestiona el certificado.
- Cómo devuelve CUFE, QR, protocolo y fecha de autorización; consulta de estado; anulación
  (plazo máximo); notas de crédito/débito; descarga del XML autorizado y del CAFE en PDF.
- Reglas de contingencia que aplica (plazo, iTpEmis 02 vs 04) y qué hace si su servicio cae.
- Catálogos que valida (ubicaciones, CPBS, formas de pago, unidades) y su versión de la Ficha.
- Conservación de documentos (la norma pide 60 días al PAC; D'CASA debe guardar más tiempo).
- Precio por documento, mínimos y costo de anulaciones/reenvíos.
