# Envíos: la calculadora (`dcasa_envios`)

Pedido de la dueña (2026-11-06): «vamos a poner este sistema en el menú donde están los envíos [el HTML de la propuesta
del 4 nov] … recuerda el problema del scroll … y refactoriza bien este código para que el día de mañana, si tenemos
nuestra propia flota de envíos, el cliente pueda calcular cuánto se le cobrará por envío desde la página web».

## En palabras sencillas

- **Envíos › Calculadora** (todo el equipo): se escribe a dónde va el envío como lo dice el cliente («Villa Lucre»,
  «urb. Costa Verde», «cerca del hospital de Chorrera», «sanmiguelito», con errores de dedo) y sale cada lugar con su
  **precio**, los km desde la tienda, el **desglose**, «**Copiar el precio**» (el texto listo para mandarle al cliente)
  y «**Ver la ruta en Google Maps**» desde la tienda. Filtros por tipo (barrios, edificios y PH, lugares conocidos,
  corregimientos) y por distrito o provincia. Si no lo encuentra: «¿Quisiste decir…?» y «**Agregar este lugar**» (queda
  el nombre de quien lo agregó y la fecha). Abajo, «**Calcular por kilómetros**» (con casilla de peaje) para una
  dirección exacta medida en Google Maps, y la **tabla por tramos**.
- Mientras Gerencia no apruebe la tarifa, arriba dice **«Tarifa en revisión: estos precios todavía no se usan con
  clientes»**. Brian dice lo mismo.
- **Envíos › Lugares** (todo el equipo puede verla; solo Gerencia edita o archiva): la lista completa con el precio de
  hoy. Se exporta a Excel con «Exportar» de Odoo (columna «Precio del envío») solo los administradores: Gerencia trae el
  permiso «Exportar», pero desde el 2026-11-20 solo baja facturas y ventas (`dcasa_base/models/exportar.py`), no esta
  lista.
- **Envíos › Tarifa** (Gerencia y administradores): el mínimo, los dos precios de referencia («a A km cuesta $X» y «a
  B km cuesta $Y»), el redondeo, «cotizar aparte desde», los **cargos aparte** (viático, honorarios, peaje u otros),
  **subir o bajar todo en %** (±5 % con un toque), **Aprobar la tarifa** (queda quién y cuándo), el historial de cada
  cambio y «**Cargar lugares y tarifa desde el archivo**».
- La pantalla **baja con la rueda y con el dedo** y en el celular deja 16 px de margen, sin scroll de lado.
- **Enlace para choferes** (Envíos › Tarifa, abajo; Gerencia y administradores): un solo enlace para todos los
  choferes, sin usuario ni clave. Buscan el lugar y ven **solo** el nombre, la zona, el precio **desde D'CASA** y la
  ruta en Google Maps; nunca los km ni la tabla. «Usar mi ubicación» viene **apagado** y solo Gerencia lo enciende.
  Ver [Enlace para choferes](#enlace-para-choferes).
- **Los datos no están en el repositorio** (es público y la dueña no dio su «sí» para subir la matriz ni los precios):
  Gerencia sube el archivo.
- **El punto de salida** (Envíos › Tarifa, «Punto de salida (pin)», o `ajustes.origen` del archivo, «lat,lon» como lo
  copia Google Maps): de ahí salen la ruta de «Ver en Google Maps» y la de los choferes. No hay uno fijo en el código
  (el repositorio es público y cada negocio sale de un lugar distinto: Baby Caleb no sale de La Chorrera). Los km de
  cada lugar se miden desde ese punto: si cambia, se carga un archivo medido desde el nuevo. Un archivo sin
  `origen` no borra el que ya tiene Odoo; sin punto de salida, Google Maps sale de donde esté quien abre la ruta.

## Cargar los datos

1. Envíos › **Tarifa** › «**Cargar lugares y tarifa desde el archivo**» (o, si la calculadora está vacía, el botón que
   sale ahí mismo para Gerencia).
2. Subir el mismo **`envios-dcasa.html`** de la propuesta (o un JSON `{"lugares": [...], "ajustes": {...},
   "agregados": [...]}`; también sirve solo la lista de lugares). Se leen sus tres bloques `<script
   type="application/json">`: `lugares`, `ajustes` (la tarifa) y `agregados-datos` (lo que se agregó a mano en el HTML).
3. Elegir si se cargan los lugares, la tarifa o los dos, y tocar **Cargar**. Al terminar sale un resumen (y queda en el
   historial de la tarifa): nuevos, actualizados, sin cambios, archivados, respetados y omitidos con su motivo.

Volver a cargar es seguro:

- **No duplica.** Cada lugar del archivo tiene una llave: nombre + tipo + distrito + corregimiento, sin tildes ni
  mayúsculas. Si dos lugares distintos comparten la llave (el archivo real tiene 140 casos, p. ej. dos «El Cigual» en
  Los Díaz), se emparejan por sus coordenadas.
- **No toca lo de Odoo:** ni los lugares que el equipo agregó en Odoo, ni los del archivo que Gerencia cambió o archivó
  en Odoo (quedan marcados «Cambiado en Odoo»; para que el archivo vuelva a mandar en uno, su ficha tiene «Que mande el
  archivo otra vez»).
- **Archiva** (no borra) los que ya no vienen en el archivo; si vuelven, vuelven a la lista.
- **La tarifa** del archivo reemplaza a la de Odoo solo si se marca. Si cambia algo, vuelve a revisión. El «aprobada»
  del archivo no cuenta: se aprueba en Odoo.
- Si la tarifa del archivo trae un número que no sirve, no se cambia nada (ni los lugares).
- Medido con el archivo real (11 299 lugares): la primera carga tarda unos 2 s y volver a cargarlo, menos de 1 s.
- **El punto de salida del archivo** (`ajustes.origen`) se guarda aunque no se marque la tarifa: va con los lugares,
  porque sus km se midieron desde ahí. No cambia precios, así que la tarifa no vuelve a revisión.

### Medir el archivo para otro punto de salida (como se hizo para Baby Caleb, 2026-11-26)

Los lugares, sus nombres y sus coordenadas sirven para cualquier negocio; los **km y el peaje** son de un punto de
salida. Para otro punto se miden otra vez con el mismo método del archivo de D'CASA. Ni el archivo ni el pin van al
repositorio: el archivo se entrega a quien lo carga.

1. **Corregimientos con punto: Google** (Routes API, `distanceMatrix/v2:computeRouteMatrix`, `TRAFFIC_UNAWARE`, en
   tandas de 100). La clave **no pasa por el chat ni por el código**: va como secreto de red del entorno de la sesión
   (host `routes.googleapis.com`, encabezado `X-Goog-Api-Key`, **«Prefijo» vacío**) y el proxy la pone. Clave temporal,
   solo con «Routes API», y se borra al terminar.
2. **Peaje**: en Panamá `travelAdvisory.tollInfo` viene **siempre vacío**. Se pide cada ruta otra vez con
   `routeModifiers: {"avoidTolls": true}` **en el waypoint de origen** (arriba, en el cuerpo, da HTTP 400): si la
   distancia cambia más de 0,2 km o el tiempo más de 60 s, la ruta pasa por peaje. Visto paso a paso
   (`computeRoutes` con `navigationInstruction`): sale «Carretera con peajes» en los ramales del Corredor Norte.
3. **Lo demás (barrios, edificios, referencias): OSRM** (`router.project-osrm.org/table/v1/driving`, hasta 90 puntos
   por pedido y 1 s de pausa) **más la mediana de (Google − OSRM) de sus 3 corregimientos más cercanos**. Probado
   rehaciendo el archivo de D'CASA desde su propio pin: 0,25 km de diferencia típica. El peaje, el de su corregimiento.
   El OSRM público no acepta `exclude=toll` (HTTP 400).
4. **Las notas que dependen de la ruta** («más de 300 km», «Otra ruta sin peaje de…», «queda más allá de Yaviza, que
   ya pasa de 300 km») se rehacen o se quitan: eran desde el pin de D'CASA. Los corregimientos sin punto quedan con su
   estado, como en D'CASA.
5. **El HTML**: se copia el de D'CASA y se cambian sus tres bloques JSON, `TIENDA`, el enlace fijo «Abrir Google Maps
   desde la tienda», la llave del borrador en el navegador (`localStorage` es el mismo para todos los archivos abiertos
   desde el disco: con la misma llave, el borrador de un negocio aparece en el del otro), el nombre del archivo que
   descarga, los textos con el nombre y el lugar del negocio y los ejemplos del % (como en Odoo).
6. Antes de entregarlo: `archivo.leer_archivo` + `normalizar_ajustes` sobre el archivo, y abrirlo en un navegador
   (buscar, precio, ruta que sale del pin nuevo, sin errores en la consola).

**¿Carro o moto?** La ruta que recomienda Google es la del carro: en la ciudad entra al Corredor Norte hasta para 2,6 km.
Las motos de reparto, por cilindrada, en general no pueden usar los corredores (la regla exacta la confirma el negocio),
así que para un negocio que reparte en moto los km salen de la ruta **evitando peajes** (paso 2), sin peaje en ningún
lugar. No siempre es más larga: Google prefiere la más rápida, y sin corredor a veces hay una más corta.

## La fórmula (`motor/tarifa.py`)

Se define con tres precios que Gerencia conoce: el **mínimo** y dos puntos, «a A km cuesta $X» y «a B km cuesta $Y»:

```
por_km = (Y − X) / (B − A)          salida = X − A × por_km          f = 1 + ajuste % / 100
base(km) = máx( redondear(mínimo × f), redondear( máx(mínimo, salida + por_km × km) × f ) )
total = base + cargos aparte
```

- `redondear` lleva al múltiplo de $1, $5 o $10, hacia arriba o al más cercano; «No redondear» deja los centavos.
- Cargos aparte, cada uno con su forma: fijo por viaje, por cada km, fijo si el viaje llega a cierto km, por km después
  de cierto km, o solo si la ruta pasa por peaje. Cuentan si están marcados «Se cobra» y el monto es mayor que cero;
  con «Sube con el %», también los mueve el ajuste.
- Sin precio (se **cotiza aparte**): más lejos que «cotizar aparte desde», sin carretera, no encontrado o sin medir.
  Con lancha sí tiene precio (y la etiqueta «+ lancha»).
- Nada de cifras de fábrica: una tarifa nueva nace vacía (sin precios) hasta que se carga el archivo o se escriben.

## El buscador (`motor/buscador.py`)

El mismo del HTML: sin tildes ni mayúsculas, abreviaturas («urb.», «res.», «bda.», «hosp», «sanmi»), palabras que
sobran («cuánto cuesta», «llevar», «cerca», «hola»), errores de dedo (Damerau-Levenshtein), nombres escritos juntos o
separados distinto, sinónimos de los tipos de lugar («mall», «super», «policlínica», «metro») y de las zonas
(«chorrera», «la ciudad», «oeste»). Pesa más el nombre que el tipo de lugar y este más que la zona; buscar un distrito o
una provincia trae primero sus corregimientos; a igual puntaje sale el más cercano. Sin resultados, «¿Quisiste
decir…?» por trigramas.

El índice se arma una vez por base de datos y por proceso, en memoria (unos 30 MB y menos de medio segundo con los
11 299 lugares), y se vuelve a armar cuando cambia el parámetro `dcasa_envios.version_lugares`, que sube (con un valor
al azar, no un contador) en cada alta, cambio o baja de un lugar o de la tarifa. Funciona con varios procesos: cada uno
compara su versión con la de la base en cada búsqueda. Buscar no recorre los 11 000 lugares, solo los que comparten
alguna palabra (el resultado es el mismo); con el índice armado, una búsqueda tarda de 5 a 70 ms.

## Una sola fuente de verdad: el motor

`addons/dcasa_envios/motor/` es Python puro, **sin imports de Odoo**: la fórmula (`tarifa.py`), el buscador
(`buscador.py`), lo que se muestra de cada lugar (`tarjeta.py`: chips, zona, precio, desglose, texto para el cliente y
la ruta en Google Maps), los redondeos de JavaScript (`texto.py`) y la lectura del archivo (`archivo.py`). Lo usan la
pantalla (por RPC: no repite la fórmula en JavaScript), Brian (`cotizar_envio`), Juan y la web (el checkout, por el
punto de entrega: `dcasa_ubicacion`).

### Paridad con el HTML

El motor es un puerto fiel: mismos pesos, mismo orden de las operaciones y los mismos redondeos de JavaScript
(`Math.round`, `toFixed`, `toLocaleString('es-PA')`, la suma de izquierda a derecha).

- `scripts/envios/paridad.mjs` saca el JavaScript del propio HTML y lo corre en node sobre los datos; escribe los
  esperados (los primeros 10 lugares de cada búsqueda con su tarjeta, las sugerencias, una tabla de km → precio con 8
  tarifas distintas, los tramos y los textos de la regla).
- `scripts/envios/comparar.py` compara con el motor y da el porcentaje.
- En el repositorio solo va un **fixture sintético** (`addons/dcasa_envios/tests/datos/fixture_envios.json`: 39 lugares
  inventados, precios de juguete) con sus esperados sacados del JavaScript en node; `tests/test_motor.py` los compara
  sin base de datos. Para regenerarlos (hace falta el HTML de la dueña, que no está en el repositorio):

```
node scripts/envios/paridad.mjs envios-dcasa.html addons/dcasa_envios/tests/datos/consultas_motor.json \
     addons/dcasa_envios/tests/datos/esperados_motor.json addons/dcasa_envios/tests/datos/fixture_envios.json
```

Resultado el 2026-11-06 con los **datos reales** (en local, sin subirlos): 945 de 946 comparaciones iguales (99.9 %): 54
de 55 búsquedas (con sus 427 tarjetas), 448 precios, 8 tablas de tramos y 8 textos de la regla. La única diferencia es
a propósito: buscar «constructor» rompía el HTML (lee `ABREV['constructor']`, que en JavaScript es una función del
prototipo, y falla); el motor busca normal. Con el fixture: 486 de 486.

## El punto de entrada para la web (mañana)

Datos puros, iguales para cualquier usuario (no dependen de las reglas de quien pregunta):

```python
Lugar = env['dcasa.envio.lugar'].sudo()          # la web llamará con sudo; el equipo, como sí mismo
Lugar.buscar_para_cotizar('villa lucre', tipo=None, distrito=None, limite=20)
# {'texto', 'total', 'resultados': [{id, nombre, tipo, zona, chips, km, km_txt, con_precio, base, extras,
#   total, total_txt, desglose, texto_cliente, url_mapa, dist, prov, corr, cat, ...}], 'sugerencias': [{id, nombre}],
#   'tarifa': {configurada, aprobada, aviso}}

Tarifa = env['dcasa.envio.tarifa'].sudo()
Tarifa.cotizar_lugar(lugar)       # un registro, un id o un dict con la forma del HTML
Tarifa.cotizar_km(34.1, peaje=True)
# {'con_precio', 'km', 'base', 'extras': [{nombre, monto}], 'total', 'total_txt', 'desglose', 'tarifa', ...}
```

Sin `sudo` los puede llamar quien ve los lugares (todo el equipo); un usuario del portal recibe «acceso denegado».

### Lo que la web ya cotiza: el punto de entrega (desde el 2026-11-25)

**Al día (revisión de la pasarela de envíos, 2026-12-01):** la web **sí da precio**, pero por el punto que se marca en
el mapa, no con un buscador de texto. `dcasa_ubicacion` ([UBICACION.md](UBICACION.md)) muestra el precio en el checkout
con `POST /tienda/ubicacion/zona` (pública: la zona y el precio de la tabla para cualquier punto de Panamá) y lo cobra en
la línea del envío (`fixed_rate_shipment` de la entrega a domicilio). Solo hay precio con la tarifa aprobada y un lugar
revisado y con precio; el único freno de esa ruta es el tope de 60 peticiones por minuto por IP (en la memoria del
proceso): no tiene interruptor propio ni Turnstile, y «Cotizar envíos» de Juan no la apaga. Lo que sigue (buscar el
lugar por texto con su precio en el sitio) **no está hecho**.

### Cómo se encendería el buscador en el sitio (NO está hecho)

Todavía **no hay ninguna ruta pública que busque lugares por texto con su precio** (sería superficie de abuso). Las
públicas de envíos son el [enlace para choferes](#enlace-para-choferes), que exige su secreto, y las del punto de entrega
(arriba). El día que Gerencia lo pida:

1. **Interruptor apagado de fábrica:** un parámetro (p. ej. `dcasa_envios.web_activa`, en Ajustes del sitio, solo
   Gerencia) que por defecto es «no». Apagado, la ruta responde 404.
2. **Solo con la tarifa aprobada:** si `tarifa.aprobada` es falso, la ruta no da precios (responde «escríbenos por
   WhatsApp»), aunque el interruptor esté encendido. Un cambio de precios la devuelve a revisión y la web deja de
   cotizar sola.
3. **La ruta:** `POST /envios/cotizar` (JSON, `auth='public'`, con CSRF del sitio), que recibe `texto` (máx. 120
   letras) o `km`, y devuelve solo los primeros 5 lugares con su `total_txt`, `zona` y `texto_cliente` (sin ids ni
   coordenadas). Por dentro: `buscar_para_cotizar(...)` con `sudo()`.
4. **Límite de peticiones:** en el borde (`edge/`, Worker de Cloudflare) y en Odoo, p. ej. 20 por minuto por IP, con
   Turnstile si se pasa; caché corta de respuestas iguales.
5. **Atribución:** donde se muestren resultados, «Datos de mapas © colaboradores de OpenStreetMap (ODbL) y GeoNames
   (CC BY 4.0)» (los barrios, edificios y lugares conocidos salieron de ahí).
6. **CTA único:** al lado del precio, «Escríbenos por WhatsApp» (+507 6026-1919), como manda la marca.
7. Capturas a la dueña, pruebas (incluida la del límite) y su «sí» antes de staging.

**Juan** tampoco cotiza todavía: espera a que Gerencia apruebe la tarifa. Cuando se encienda, usaría las mismas dos
funciones (y diría «en revisión» si no está aprobada, como Brian).

## Enlace para choferes

Pedido de la dueña (2026-11-09): «generarle un link de calculadora a los choferes … que no vean la tabla de
kilometraje, solamente busquen el lugar y confirmen si ese es el precio, o vean el precio y la dirección en Google Maps
… que la persona desde donde está dé clic y se ponga su ubicación y a partir de ahí se calcule». Decidido: **un solo
enlace secreto para todos** (sin usuario de Odoo) y «Usar mi ubicación» = **el lugar de la tabla más cercano** por sus
coordenadas (gratis, sin API de mapas).

Después (2026-11-09): «quiero que la ubicación por defecto sea nuestra ubicación de D'CASA … por defecto inamovible,
que solamente ellos puedan calcular desde D'CASA hasta el punto … Y si nosotros queremos que ellos desde cualquier
punto de su ubicación puedan medir, que nosotros lo decidamos». Por eso **«Usar mi ubicación» viene apagado** y solo
Gerencia lo enciende (Envíos › Tarifa › «Permitir "Usar mi ubicación"»). El precio siempre es desde la tienda.

### Lo que ve el chofer

- Arriba (en azul): «¿Cuánto cuesta el envío?», la caja **«Busca el barrio, edificio o lugar»** (el mismo buscador de
  la calculadora: sin tildes, abreviaturas, errores de dedo) y la línea «El precio es desde D'CASA hasta el lugar que
  busques». Solo si Gerencia lo permitió: el botón naranja **«Usar mi ubicación»**, con la línea «Tu ubicación solo se
  usa para buscar el lugar más cercano; no se guarda» (apagado, el botón no sale y `…/cerca` responde 404).
- Cada lugar (hasta 8): el **nombre**, la **zona** («corregimiento · distrito»), el **precio** (el mismo `total_txt` de la
  calculadora, p. ej. «$15»; con lancha, «$70 + lancha») y el botón **«Ver en Google Maps»** (la ruta en carro desde la
  tienda, como la calculadora). Sin resultados: «No encontramos…» y «¿Quisiste decir…?».
- **Sin precio** cuando no toca: si la tarifa no está aprobada, ningún lugar trae precio y arriba dice **«Tarifa en
  revisión: confirma el precio con la tienda»** (el aviso sigue al servidor en cada búsqueda); lo que se cotiza aparte
  (lejos, sin carretera, sin medir) dice **«Se cotiza aparte: confirma con la tienda»**.
- **«Usar mi ubicación»** (solo encendido por Gerencia): el navegador pide permiso; con él, los **3 lugares de la tabla más cercanos a no más de
  3 km**, con su distancia **en metros** («a 300 m de ti»), su precio y la ruta. Si no hay ninguno: «No hay un lugar de
  la tabla cerca de ti: búscalo por nombre o confirma con la tienda». Sin permiso, sin GPS o si tarda, lo dice en
  palabras sencillas y sugiere buscar por nombre.
- **Nunca** ve en la página: los km, la tabla por tramos, el desglose, la fórmula, «Calcular por kilómetros»,
  «Agregar este lugar», ni ids. En la página no aparece la palabra «km». (Ojo: la ruta de «Ver en Google Maps» lleva
  las coordenadas del lugar y Google Maps muestra los km por carretera; ver «Lo que no se puede impedir» abajo.)
- Una página sola (sin el sitio ni el panel), para el celular, con la marca de Baby Caleb (crema, letra navy, el naranja
  de relleno con letra navy, Montserrat, plana; `docs/MARCA_BABY_CALEB.md`). **Baja con scroll** (el documento entero, sin `overflow: hidden`): probado con el dedo y la
  rueda de verdad.

### Encenderlo, copiarlo y cambiarlo (Gerencia)

Envíos › **Tarifa**, sección **«Enlace para choferes»** (solo Gerencia y administradores la ven):

1. **Encendido** (apagado de fábrica). Encenderlo la primera vez crea el enlace.
2. **Permitir «Usar mi ubicación»** (apagado de fábrica): apagado, los choferes solo buscan el lugar y ven el precio
   desde D'CASA; encendido, también pueden ver el lugar de la tabla más cercano a donde están.
3. **Enlace para choferes**: la dirección completa con su botón de copiar, para mandarla por WhatsApp a los choferes.
4. **Búsquedas de hoy**: cuántas lleva el enlace hoy, de un tope de 1 500 por día (se cuenta desde que arrancó el
   servidor). Al llegar al tope, el enlace responde «llegó a su límite de hoy» hasta el día siguiente y a quien lo creó
   le llega una nota: es mucho más de lo que buscan los choferes, así que puede que el enlace se haya filtrado.
5. **«Crear un enlace nuevo»**: el anterior deja de funcionar al instante (por ejemplo, si se perdió un teléfono, alguien
   dejó de trabajar con la tienda o llegó la nota del tope). Hay que mandarles el nuevo; empieza de 0 búsquedas.

Queda en el historial de la tarifa quién lo encendió o apagó, quién creó cada enlace y cuándo (nunca el secreto: el
historial lo lee todo el equipo). En la Guía: «Darle a los choferes el enlace de la calculadora».

### Seguridad

- **El secreto es la llave:** `secrets.token_urlsafe(24)` (192 bits al azar) en un campo de la tarifa que solo leen
  Gerencia y los administradores (`groups`), también por RPC; `write` ignora el secreto, quién y cuándo si llegan en los
  valores, y también `create`; quien no puede escribir en la tarifa recibe «sin permiso» antes de tocar nada (ni la
  versión del buscador). Se compara en tiempo constante (`hmac.compare_digest`).
- **Rutas** (`controllers/choferes.py`, `auth='public'`, sin sesión: `save_session=False`):
  `GET /envios/choferes/<enlace>` (la página), `POST …/buscar` `{"texto"}` (hasta 60 letras y 6 palabras) y
  `POST …/cerca` `{"lat", "lon"}` (números dentro de Panamá con margen; 404 si Gerencia no permitió la ubicación).
  **Apagado o con otro secreto, las tres responden el mismo 404** de texto plano. Sin CSRF porque el secreto autentica
  (no hay cookie que otra página pueda usar). Cuerpo de a lo sumo 2 KB (`max_content_length`: más grande, 413); un
  JSON roto, anidado mil veces o con un número gigante es un 400, nunca un error del servidor.
- **Solo lo que ve el chofer:** `motor/choferes.py` arma una lista blanca (`nombre`, `zona`, `precio`, `aviso`, `mapa`
  y, cerca, `distancia`). Los lugares se leen con `sudo()` por los métodos privados `_choferes_buscar` y
  `_choferes_cerca` (no se llaman por RPC) **después** de comprobar el enlace; el ACL del portal y del público no cambió.
- **Límites** (en la memoria del proceso de Odoo, como el de Brian; se reinician si el servidor se reinicia):
  60 peticiones por minuto por IP entre las tres rutas (una IPv6 cuenta por su red /64); 300 por minuto entre todas las
  IP (cuenta solo a quien tiene el enlace: sin él nadie se lo gasta a los choferes); **a lo sumo 2 búsquedas a la vez**
  (la tercera recibe «ocupada» al instante, así nadie con el enlace frena el resto de Odoo, que en producción es un
  solo proceso); y **1 500 búsquedas por día** por enlace (ver arriba). Después, 429 con `Retry-After`. Búsqueda: a lo
  sumo 8 lugares; cerca, 3.
- **Nada se guarda ni se indexa:** `Cache-Control: no-store`, `X-Robots-Tag: noindex, nofollow`,
  `Referrer-Policy: no-referrer` (Google Maps no recibe el enlace al tocar «Ver en Google Maps») y CSP con nonce
  (`default-src 'none'`). El borde (`edge/src/routing.ts`) nunca guarda `/envios/choferes/` en caché y escribe
  `/envios/choferes/:token` en su registro (también con idioma delante, `/es/envios/…`, o con letras codificadas). El
  registro de Odoo no guarda las peticiones en producción (`werkzeug` en WARNING, `docker/entrypoint.sh`). La
  ubicación del chofer no se guarda en ningún lado. **Los registros propios de Cloudflare** (Workers Logs, encendidos
  en `edge/wrangler.jsonc`) sí guardan la dirección completa de cada petición, con el secreto, durante su retención:
  los ve solo quien entra al panel de Cloudflare de D'CASA (la dueña y quien ella autorice).
- **Quien tenga el enlace puede abrirlo** (es como una llave compartida): por eso se puede apagar y cambiar en un toque.

#### Lo que no se puede impedir (revisión de seguridad, 2026-11-09)

Quien tenga el enlace ve el precio de cada lugar que busque, y «Ver en Google Maps» lleva las coordenadas del lugar y de
la tienda: Google Maps le muestra los km por carretera. Con mucha paciencia, alguien con el enlace podría ir copiando
lugares y precios y, de ahí, adivinar la fórmula. Una prueba con el índice real: copiar la mitad de los lugares pide
unas 3 900 búsquedas. Con el tope de 1 500 por día eso tarda varios días, y el primer día ya le llega la nota a
Gerencia, que lo corta con «Crear un enlace nuevo». Es lo que se paga por darles el precio sin usuario: el enlace se
manda solo a choferes de confianza.


| | Equipo (vendedora, Caja…) | Gerencia | Administrador |
|---|:---:|:---:|:---:|
| Usar la calculadora, ver la lista de lugares, cotizar por km | Sí | Sí | Sí |
| Agregar un lugar que falta (barrio, edificio o PH, lugar conocido; queda su nombre) | Sí | Sí (también corregimientos) | Sí |
| Editar o archivar un lugar | No | Sí | Sí |
| Borrar un lugar | No | No (se archiva) | Sí |
| Ver, cambiar y aprobar la tarifa; cargar el archivo | No | Sí | Sí |
| Exportar la lista a Excel | No | No (Gerencia solo baja facturas y ventas; 2026-11-20) | Sí |
| Ver, encender, copiar y cambiar el enlace para choferes | No | Sí | Sí |

El servidor lo exige en cada llamada (no solo el menú): `_exigir_gerencia`, los permisos del modelo y, al agregar un
lugar, solo los campos que la persona puede escribir (el origen, quién lo agregó y cuándo los pone el servidor). «Quién
aprobó» lo pone siempre el servidor, aunque alguien mande otra cosa por RPC. Los métodos públicos están en la lista
blanca de `dcasa_base/tests/test_superficie_rpc.py`.

## Brian

`cotizar_envio(lugar? | km? + peaje?, distrito?, limite?)` (lectura, todo el equipo): busca el lugar como lo dice el
cliente o recibe los km; devuelve el precio con su desglose y el texto para el cliente, y dice «en revisión: estos
precios todavía no se usan con clientes» mientras Gerencia no apruebe. Ver [BRIAN.md](BRIAN.md).

## Pruebas

`addons/dcasa_envios/tests/`: el motor sin base de datos (paridad con el HTML y los redondeos de JavaScript), la carga
del archivo (idempotente, respeta lo de Odoo, la tarifa vuelve a revisión), los permisos (también por RPC), cotizar
(el índice se reusa y se rearma con otra versión), el menú y la pantalla en el navegador (buscar, copiar el precio,
«¿Quisiste decir…?», agregar un lugar, calcular por km, el celular sin scroll de lado y **que la pantalla baja con
scroll**: `overflow-y: auto` y `scrollTop` que de verdad se mueve). `dcasa_interfaz/tests/test_scroll.py` también
vigila su regla fuerte.

El enlace para choferes: `tests/test_choferes.py` (el motor sin base de datos: la distancia, los más cercanos y el corte
de 3 km, qué ubicación vale, la lista blanca de claves; las rutas: el mismo 404 apagado u otro secreto, el enlace nuevo
deja sin efecto el anterior, nunca km ni ids, sin tarifa aprobada no hay precios, coordenadas y textos que no sirven,
los límites (por IP y por red IPv6, entre todas las IP, 2 a la vez, el tope del día con su nota a Gerencia), cuerpos
rotos o gigantes sin error del servidor, las cabeceras, «Usar mi ubicación» apagado de fábrica; quién lo ve y lo
cambia, también por RPC, y que nadie elige el secreto al crear la tarifa; la Guía) y `tests/test_choferes_navegador.py`
(a 390 px: busca, ve el precio sin «km», 16 px de margen, **baja con el dedo de verdad**; en la computadora con la
rueda; «Usar mi ubicación» con y sin permiso).

```
PGPASSWORD=odoo TEST_TAGS=/dcasa_envios,/dcasa_interfaz:TestInicioScroll scripts/test.sh dcasa_envios,dcasa_interfaz
```

## Juan cotiza el envío y la promoción del mes

Con el «sí» de la dueña (2026-11-12: «tienes mi sí»; Juan pregunta, como un vendedor, «¿quieres que te lo sume a la
cotización?»). Lo de Juan está en [JUAN.md](JUAN.md) › Reglas (3); aquí, lo de Envíos.

* **Cuándo da precio:** tarifa **aprobada**, el interruptor «Cotizar envíos» de Ajustes de Juan encendido (de fábrica) y un
  lugar claro y **revisado**. Si el lugar es dudoso (varios con el mismo nombre y distinto precio, o más coincidencias de
  las que se muestran), pide un punto de referencia; si es «Cotizar aparte», está «Por revisar» o la tarifa no está
  aprobada, «te lo confirma una vendedora». La dirección exacta del cliente se quita antes de buscar y de la auditoría.
* **Elegir y confirmar el lugar (incidente del 2026-12-14: la clienta copió una opción de la lista y le cotizaron otro
  lugar).** En una conversación el servidor recuerda lo que mostró (`dcasa.conversacion.envio_eleccion`: la lista de
  «varios», numerada, 2 horas o hasta otra búsqueda) y resuelve la elección del cliente contra eso —«1», «la 2», «el
  segundo», el nombre o la opción copiada, sin importar mayúsculas, tildes ni espacios— sin buscar de nuevo; un
  `lugar_id` que no se mostró se rechaza (`lugar_no_ofrecido`). Antes del precio devuelve `confirmar_lugar` («¿El envío
  es para …?», con el lugar y su zona, sin cifras) y el precio sale solo con `lugar_confirmado=true` y ese mismo
  lugar. Si no lo encuentra o el cliente dice que no es ninguno (`no_es_ninguno=true`): por WhatsApp (y Telegram), «¿Me
  comparte su ubicación? Toque 📎 › Ubicación.»; en Instagram y Messenger, un punto de referencia. El punto que compartió
  o la ubicación guardada que confirmó (`dcasa_ubicacion`) no pasan por la pregunta, y el chat de la tienda (sin
  conversación) sigue como antes. Las frases son de usted.
* **El precio por el corregimiento (pedido del dueño, 2026-12-23; `herramientas_envio_corregimiento.py`).** Si escribió su
  corregimiento aparte («PH tal, corregimiento») y su edificio no está en la tabla, el precio es el del corregimiento, sin
  otra pregunta; pegado a otra palabra, primero `confirmar_lugar`. También si contesta que no es ninguno de la lista. Si
  todos los parecidos son del mismo corregimiento y cuestan lo mismo que él, no se le hace escoger. Un lugar fuera de las
  listas que pasa del máximo de km va primero por la agencia (`motivo: lejos`).
* **`agregar_envio`** pone la línea del envío (transportista «Entrega a domicilio», producto `DCASA-ENTREGA`, con los
  impuestos que diga la posición fiscal de la venta) en la cotización abierta de **esa** conversación y manda el PDF nuevo.
  Solo suma un lugar que `cotizar_envio` cotizó en esa misma conversación; con más de una cotización abierta, pregunta a
  cuál. Nunca toca una venta confirmada ni la de otro cliente.
* **Frente a los premios de Socios** (la dueña, 2026-11-17): como el premio baja la compra medida (M6), podía
  hacerle perder la promoción y salirle más caro que su descuento. `_dcasa_promocion_si_la_compra_cambia(sin_itbms,
  con_itbms)` contesta «¿cómo quedaría la promoción si la compra fuera otra?» sin tocar nada, y devuelve lo que el
  cliente **deja de pagar** (con los impuestos que lleve la línea, no la base). Van las dos cifras porque la
  promoción puede medir con ITBMS o sin él y una misma línea no mueve igual las dos. Socios la usa para avisar y no
  dejar canjear; el detalle está en [SOCIOS.md](SOCIOS.md).
* **`_dcasa_promocion_volver_a_ofrecer`:** `_dcasa_promocion_sincronizar` solo **quita** o pone al día la línea de la
  promoción; **nunca repone** una que quitó, porque la promoción se ofrece al sumar el envío y no se regala sola. Este
  método la vuelve a poner (con la promoción de **hoy** y la compra de ahora) en una cotización abierta que volvió a
  dar para ella, y es solo para quien sabe que la bajada se deshizo: hoy, Socios al devolver un premio. No toca ventas
  confirmadas ni bloqueadas, no duplica la línea y deja su nota.
* **Promoción de envío** (Envíos › Promoción de envío, Gerencia; modelo `dcasa.envio.promocion`, cuentas en
  `motor/promocion.py`): fechas (inclusive, hora de Panamá), compra mínima **sin ITBMS y después de descuentos y premios
  de Socios** (más de, no igual), provincias con envío gratis, abono fijo para las demás y «no aplica con colchón». La de
  noviembre de 2026 viene cargada (del 1 al 30; más de $200; Panamá y Panamá Oeste gratis; $20 de abono en Colón y el
  interior; no con colchón). En la cotización sale como una línea aparte («Promoción de envío: abono de $20»), exenta del
  tope de descuento de la vendedora **solo mientras siga valiendo**: al cambiar las líneas y antes de confirmar se vuelve a
  revisar (`_dcasa_promocion_sincronizar`); si la compra bajó del mínimo, lleva colchón, se quitó el envío o quedó en $0,
  la línea se quita con una nota en la cotización. **Lo prometido se respeta** (la dueña, 2026-11-12: una cotización de
  noviembre que se confirma en diciembre conserva su envío gratis): la línea guarda el día en que se sumó y los términos
  con que se sumó (`dcasa_promocion_terminos`: promoción, mínimo, zona, gratis o abono y su monto, regla del colchón), y
  la revisión mide la compra contra esos términos, no contra la promoción de hoy, hasta el «Vence el» que tenía la
  cotización cuando se sumó, **nunca más de 30 días** después (si no tenía, 30 días; `vale_hasta`, hora de Panamá).
  Cambiar «Vence el» después no lo alarga ni lo revive; pasado ese día, se vuelve a mirar con la promoción de hoy. Sumar el envío después de que
  terminó la promoción no la da. Si Gerencia cambia o archiva la promoción, vale solo para las cotizaciones nuevas (la
  ficha dice cuántas abiertas la tienen) y una venta confirmada nunca cambia. La marca del lugar de la línea del envío
  solo la escribe el servidor. Al duplicar, la promoción se calcula otra vez con la copia.
* **La frase** (la dueña, 2026-11-12: que no se preste a pensar que no hay descuento) dice el precio normal, lo que D'CASA
  regala o abona, las condiciones y hasta cuándo: «El envío a [lugar] cuesta normalmente $105. Con la promoción de
  noviembre, en compras de más de $200 sin ITBMS, D'CASA te abona $20 del envío: te queda en $85. La promoción es hasta el
  30 de noviembre; después, el envío vuelve a su precio normal. No aplica si la compra lleva colchón.» (cifras de ejemplo).
* **La entrada del Conocimiento** de la promoción no tiene fecha de fin: se borra o archiva al terminar (el precio que da
  Juan sí se apaga solo).

### Lugares «Por revisar»

Un lugar que agrega alguien que no es Gerencia ni administrador nace **«Por revisar»** (la dueña, 2026-11-12). La
calculadora lo usa como siempre, pero Juan no le da ese precio a un cliente («te lo confirma una vendedora») hasta que
Gerencia toque **«Marcar revisado»** en su ficha (queda quién y cuándo; filtro «Por revisar (Gerencia)» en la lista). Los
kilómetros y la provincia de un lugar solo los cambian Gerencia y los administradores. La migración `19.0.1.2.0` dejó
«Por revisar» los lugares que ya había agregado el equipo; los de la tabla cargada nacen revisados.

## Lugares a donde no enviamos (el dueño, 2026-12-30)

**Envíos › Lugares a donde no enviamos.** Gerencia y los administradores vetan una provincia, un distrito, un
corregimiento o un lugar puntual, con un motivo interno (la clienta nunca lo ve). También con **«No enviar aquí»** /
**«Ya enviamos aquí»** en la ficha y en la lista de Lugares. Un veto no se borra, se apaga; cada cambio queda en su
historial con quién y cuándo.

* **Dos alcances.** «No enviamos de ninguna forma» o «A domicilio no, por la agencia sí» (el interior con Ferguson). Con
  la agencia apagada en Ajustes de Juan, el segundo tampoco se envía.
* **Una sola lista.** «A donde no enviamos» de Ajustes de Juan y `lugares_sin_envio` de `cambiar_envio_por_agencia` leen
  y escriben estos mismos vetos (los de «ninguna forma»). Un veto manda sobre las listas de la agencia y de Panamá Oeste.
  La migración `19.0.1.11.0` de `dcasa_conversaciones` pasa lo que cada negocio tenga en su lista, ni uno más ni uno menos;
  la columna vieja queda en la base sin usarse, por si hay que volver atrás.
* **De fábrica, solo los cuatro que ya estaban**: Darién, Metetí, Yaviza y La Palma (de Darién). Chepo sigue por la
  agencia. Los demás los decide el dueño en la pantalla, no el código.
* **Cómo se reconoce** (`motor/vetos.py`): sin tildes ni mayúsculas y por palabras enteras; «Calle Colón», «Plaza
  Herrera» o «Barrio Colón» no son la provincia; con distrito o provincia, «La Palma» de Darién no veta otra La Palma.
* **Dónde se exige, en el servidor**: calculadora y `cotizar_envio`, poner el envío en una cotización, el asistente, la
  página del mapa (`/u`: no guarda el punto), el pago de la tienda y la página del pedido (enlace de pago: ni pagar ni
  firmar). Todo sale de `sale.order._dcasa_lugar_vetado()` (`models/venta_veto.py`): el nombre del lugar o `''`.
* **Qué no frena**: el retiro en tienda, una venta confirmada, y una venta con un pago en proceso, autorizado o hecho.
* **La excepción**: en la venta, Gerencia toca «Enviar de todas formas» y escribe por qué. Vale para esa venta y ese lugar.
* **Brian/MCP**: `ver_lugares_sin_envio`, `vetar_lugar_de_envio` y `quitar_veto_de_envio` (las dos últimas, solo una
  persona de Gerencia y con confirmación; un agente de IA no cambia vetos). Pruebas: `tests/test_vetos.py`,
  `dcasa_conversaciones/tests/test_envio_vetado.py` y `dcasa_ubicacion/tests/test_vetados.py`.

## El envío no es venta: se le paga al motorizado (2026-12-08)

Pedido del dueño: lo que la clienta paga por el envío es del motorizado, no es venta. Archivos:
`models/motorizado.py` y `models/herramientas_motorizado.py`; pruebas: `tests/test_motorizado.py`.

* **Tres ajustes de la empresa**, vacíos de fábrica (Envíos › Ajustes del motorizado; solo Gerencia y contabilidad,
  `account.group_account_user`; cada cambio deja una nota con quién lo hizo en la ficha de la empresa):
  - **Cuenta de los envíos por pagar al motorizado**: solo de pasivo (corriente o no corriente; «por pagar» no, porque
    Odoo la usa para el saldo de los proveedores). **El número lo escoge la contadora: PENDIENTE.**
  - **Contacto del motorizado**: a nombre de quién sale la factura del proveedor.
  - **Diario con que se le paga**: banco o efectivo.
* **La factura sigue llevando el envío** (la clienta paga y ve productos y envío). Con la cuenta puesta, las líneas de
  envío (las de `_dcasa_es_envio()`: el envío y, si la hay, la línea de la promoción) van a esa cuenta y no a ventas
  (`sale.order.line._prepare_invoice_line`, heredado). El estado de resultados ya no lo cuenta como venta. **Con la
  cuenta vacía, el envío se factura como venta, como siempre.**
* **Al despachar:** cuando Bodega valida la salida de una venta (`stock.picking._action_done`) y están los tres
  ajustes, queda un **envío por pagar** (`dcasa.envio.motorizado`) por lo que las facturas publicadas de la venta
  llevaron a esa cuenta. Un error aquí **nunca** hace fallar la entrega (savepoint propio). A quienes pueden pagar y
  tienen Telegram vinculado les llega la tarjeta de la acción sensible `pagar_envio_al_motorizado` con «Permitir» y
  «Rechazar» (canal `sistema` de `brian.accion`).
* **Pagar** (Envíos › Pagos al motorizado, botón «Pagar al motorizado»; o «Permitir» en Telegram; o Brian y el MCP):
  la factura del proveedor al motorizado (una línea contra la misma cuenta de pasivo, que queda en cero) y su pago con
  el diario del ajuste. Corre como la persona, **sin `sudo` en la contabilidad**. **Una sola vez por venta**: un solo
  envío por pagar por venta (índice único) y la fila se bloquea antes de pagar; repetir dice «ya se le pagó» y no
  duplica nada. Al pagar, las tarjetas de Telegram de los demás se cierran.
* **«Pagar solo al motorizado»** (el dueño, 2026-12-14: «hoy apruebo por Telegram cada pago; que se haga solo cuando
  se valide, que se pueda apagar»). Interruptor de la empresa en Envíos › Ajustes del motorizado
  (`res.company.dcasa_motorizado_auto`), **apagado de fábrica**. Lo encienden o apagan Gerencia y contabilidad (la misma
  regla que pagar, `puede_pagar`; además una persona activa de la empresa, no un agente de IA). Al encenderlo queda a
  nombre de quien lo enciende (`dcasa_motorizado_auto_por`, desde `dcasa_motorizado_auto_desde`); guardar otra vez sin
  cambiarlo no lo pasa a otro nombre (para eso: apagar y volver a encender). Cada cambio deja una nota con antes y
  ahora en la ficha de la empresa.
  - **Encendido:** al validar la entrega se corre la misma acción sensible `pagar_envio_al_motorizado`, ya confirmada,
    como esa persona y por el canal `sistema` (queda **hecha** en la bitácora de Brian), en su propio savepoint. No
    llegan tarjetas. La nota del pago dice «Lo pagó el sistema (automático, autorizado por …)» y el envío queda con
    «Pagado solo».
  - **Si algo falla** (esa persona ya no está activa o ya no es de contabilidad, el periodo está cerrado, cualquier
    error): llegan las tarjetas de siempre y la venta y la entrega dicen por qué. La entrega nunca falla.
  - **Si la entrega salió antes de «Pago correcto»** (al despachar aún no había factura con el envío): «Pago correcto»
    (`dcasa_conversaciones`, `_pagar_solo_al_motorizado` → `dcasa.envio.motorizado._pagar_solo_tras_el_cobro`) lo
    prepara y lo paga al terminar de facturar y cobrar; su resumen lo dice. Se paga con lo que pase de segundo. Un
    fallo aquí nunca deshace «Pago correcto».
  - **Una sola vez:** el índice único por venta, el bloqueo de la fila y la revisión de «ya pagado» valen igual.
  - **Lo que no cubre:** una factura publicada por otro camino (no «Pago correcto») después de despachar: ese envío se
    paga como antes, con `pagar_envio_al_motorizado` o el botón.
* **Brian y el MCP:** `envios_por_pagar` (lectura), `pagar_envio_al_motorizado` (sensible), `ver_ajustes_del_motorizado`
  (lectura; también dice si «Pagar solo» está encendido, quién lo autorizó y desde cuándo) y
  `cambiar_ajustes_del_motorizado` (sensible; con `pagar_solo=true` o `false` lo enciende a tu nombre o lo apaga). Ver
  [BRIAN.md](BRIAN.md).
* **Lo que no se paga por aquí:** una venta facturada antes de poner la cuenta (su envío quedó como venta), una venta
  sin factura cuando se despacha (se paga después con `pagar_envio_al_motorizado`, que lo prepara si falta) y un envío
  gratis por promoción (la factura no le llevó nada a la cuenta).

## Decisiones pendientes de la dueña / Gerencia

- **Aprobar la tarifa** (y decidir el redondeo, el viático, los honorarios y el peaje): hasta entonces, «en revisión».
- **Hasta dónde se envía:** decidido (2026-11-06): **«Cotizar aparte desde» = 100 km**. Hasta Colón son unos 90 km
  y cuesta alrededor de $90 (el segundo precio de la tarifa), y es lo más lejos que D'CASA envía; los 100 km dejan un
  margen sobre Colón. Más allá, la calculadora (y Brian) dicen «Cotizar aparte». Lo cambió la dueña en Envíos › Tarifa;
  como todo cambio de la fórmula, la tarifa vuelve a «en revisión» hasta aprobarla otra vez.
- **Bajar la lista a Excel:** decidido (2026-11-06): «es innecesario». La lista se ve en Envíos › Lugares; el «Exportar»
  de Odoo queda solo para los administradores (Gerencia lo trae desde el 2026-11-19, pero limitado a facturas y ventas:
  esta lista no) y no se agrega un botón propio.
- **La web:** ya cotiza por el punto de entrega (`dcasa_ubicacion`, desde el 2026-11-25); el buscador por texto con
  precio en el sitio (pasos de arriba) sigue esperando su «sí».
- **Enlace para choferes:** hecho (2026-11-09), apagado de fábrica. Falta que Gerencia lo encienda y lo mande a los
  choferes; los precios salen cuando la tarifa esté aprobada.
- ~~**Juan:** que cotice cuando la tarifa esté aprobada~~: hecho (2026-11-12, arriba). Falta saber de la contadora si el
  envío lleva ITBMS (hoy `DCASA-ENTREGA` no lo lleva).
- **La cuenta de los envíos por pagar al motorizado** (2026-12-08): la escoge la contadora (PENDIENTE); hasta
  entonces el envío se sigue facturando como venta. También falta decidir, con la contadora: qué se le paga al
  motorizado cuando hay promoción de envío (hoy, lo que pagó la clienta por el envío: con envío gratis, nada) y, si el
  envío llegara a llevar ITBMS, que se le paga sin el impuesto.
