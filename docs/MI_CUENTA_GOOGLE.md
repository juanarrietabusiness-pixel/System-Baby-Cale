# Entrar a Mi cuenta con Google (`dcasa_google`)

Que un cliente, sea socio o no, pueda entrar a **Mi cuenta** con su cuenta de Google y ver lo suyo: sus compras, sus facturas,
sus direcciones y cómo va su entrega. El celular y el PIN siguen funcionando igual.

> **Estado (2026-12-30):** el módulo se instala solo con el despliegue y queda **APAGADO**. Sin ID y secreto de Google no sale
> ningún botón, ni la pestaña «Google» de la ficha, ni el párrafo de Google en la política de privacidad. Lo enciende el dueño
> con los pasos de abajo.

## Qué ve el cliente (encendido)

1. En `babycaleb.com/mi-cuenta` sale un botón grande **«Ingresa con Google»**. El celular y el PIN quedan debajo, plegados. El
   mismo botón sale en «¿Ya tienes cuenta?» al pagar y en `/web/login`.
2. Google le pide elegir su cuenta. Al volver:
   - Si ese Google ya está ligado, entra directo.
   - Si el correo que Google comprobó es el de **una sola** ficha y esa ficha no tiene usuario, se liga y entra. **No** si la ficha
     tiene PIN y nadie comprobó su correo: en `/socios/registro` cualquiera escribe cualquier correo.
   - Si no, ve **«Crear mi cuenta»** (es nuevo) y, plegado, **«¿Ya compraste antes? Une tus compras»**: escribe su celular y un
     código de 6 números.
3. **Puede hacerse socio sin haber comprado:** en «Mis datos» toca «Hazte socio», escribe su celular, elige su PIN y acepta los
   términos. También después de comprar. Mientras las cifras del programa sigan en PENDIENTE (`puntos.json`), la página no
   promete puntos.
4. En **Mis datos › Tu acceso** liga o quita su Google. No lo puede quitar si es su única forma de entrar (sin PIN que abra ni
   contraseña). Gerencia sí puede.

**Si su correo ya está en una cuenta con PIN y nadie lo comprobó:** al tocar «Crear mi cuenta» se le avisa. Si esa cuenta es suya, abre
«¿Ya compraste antes?» y el código se lo da el equipo por WhatsApp (por correo no sale). Si no es suya, toca «Crear una cuenta aparte»:
la otra ficha no se toca y queda una nota para el equipo.

## Encenderlo: los pasos en Google (una sola vez)

> **Nunca pegues el ID ni el secreto en un chat ni en un archivo del repositorio.** Van solo en Odoo (paso 6). Google cambia a
> veces los nombres de sus menús: si algo no coincide, busca la palabra entre comillas.

1. Entra a <https://console.cloud.google.com> con la cuenta de Google **de la empresa**. Arriba, en «Select a project», escoge el
   proyecto del negocio (sirve el mismo de los mapas) o crea uno en «New project».
2. Menú ☰ › **«Google Auth Platform»** › **«Get started»** o **«Branding»**:
   - App name: `Baby Caleb`. User support email: el correo de la tienda.
   - Application home page: `https://babycaleb.com`
   - Privacy policy link: `https://babycaleb.com/privacidad`
   - Terms of service link: `https://babycaleb.com/terminos`
   - Authorized domains: `babycaleb.com`
   - Developer contact: el correo de la tienda.
3. **«Audience»:** External. Después toca **«Publish app»** (pasa de *Testing* a *In production*). En *Testing* solo entran las
   cuentas que se anoten como de prueba.
4. **«Data access»:** solo `openid`, `.../auth/userinfo.email` y `.../auth/userinfo.profile`. Es lo único que pide el código.
5. **«Clients» › «Create client»:**
   - Application type: **Web application**. Name: `Mi cuenta (web)`.
   - **Authorized redirect URIs › Add URI**, tal cual y sin barra al final:
     - Tienda: `https://babycaleb.com/mi-cuenta/google/vuelta`
     - Solo si se va a probar en la tienda de prueba, además:
       `https://sistemabk-staging.juanarrietabusiness.workers.dev/mi-cuenta/google/vuelta`
   - Authorized JavaScript origins: vacío.
   - **«Create».** Copia en ese momento el **Client ID** (termina en `.apps.googleusercontent.com`) y el **Client secret**: el
     secreto puede no volver a mostrarse.
6. En Odoo, con un administrador: **Ajustes › Ajustes generales › «Google Authentication»**:

   | En Odoo | Qué va |
   |---|---|
   | «Allow users to sign in with Google» | Encendido |
   | Client ID | El Client ID de Google |
   | Secreto | El Client secret (después no se vuelve a mostrar) |
   | Dirección de regreso | Solo se lee: tiene que ser igual a la del paso 5 |
   | Solo Gerencia da el código | Opcional: encendido, Ventas no puede usar «Vincular Google» |

   **Guardar.** El botón sale cuando están los tres: encendido, ID y secreto.
7. Prueba en una ventana privada: `babycaleb.com/mi-cuenta` › «Ingresa con Google».
8. **Opcional, verificar la marca.** Con Google ya encendido, para que `/privacidad` tenga su párrafo (puede tardar unos minutos en
   verse: la página se guarda en caché). Mientras no se haga, Google puede enseñar el dominio en vez del nombre. En
   <https://search.google.com/search-console> comprueba que el dominio es tuyo (registro `TXT` en Cloudflare › DNS) y luego en
   «Branding» toca «Verify branding».

La dirección de regreso la arma el sistema con el dominio público (`res.company._dcasa_url_publica`: el dominio del sitio web y, si
no hay, `web.base.url`, que el arranque fija con `CANONICAL_HOST` de `edge/wrangler.jsonc`). Nunca con lo que mande el navegador.

**Apagarlo de golpe:** quita la marca «Allow users to sign in with Google» y guarda. Es al instante, sin desplegar. Si se filtró el
secreto, crea otro en Google, borra el viejo y pega el nuevo.

## El cliente que no tiene correo en su ficha: «Vincular Google»

El código sale al **correo de la ficha**. Si no tiene (o los correos a clientes están apagados), escribe por WhatsApp y el equipo lo
hace en Odoo: ficha del cliente › pestaña **Google** › **«Vincular Google»**.

- La tienda es 100 % en línea: el código se manda por WhatsApp **solo al celular de esa ficha, nunca a otro número**. Que la
  persona tenga ese WhatsApp es la prueba de que es ella.
- Son 6 números: salen **una vez** en pantalla, valen 10 minutos y sirven una vez. No quedan en ninguna nota.
- Queda anotado quién lo generó y, al usarse, cuándo y desde qué conexión.
- Si la pantalla avisa «esta ficha ya tiene un PIN», pregúntale si lo puso ella. Si no, Gerencia lo reinicia **antes** de mandar el
  código: quien puso ese PIN seguiría entrando.
- Gerencia puede **«Quitar Google»** si el cliente perdió esa cuenta.

En la tienda de prueba no salen correos a clientes: allí se prueba con este código.

## Cómo funciona por dentro

```
Mi cuenta ──POST /mi-cuenta/google/entrar──▶ guarda state, nonce y verificador PKCE en la sesión del servidor
        ◀──303── a Google (flujo de código + PKCE; permisos: openid email profile)
Google ──GET /mi-cuenta/google/vuelta?code&state──▶ el servidor
        1) gasta el viaje (un state sirve una vez) y compara el state
        2) cambia el code por los datos, en el servidor, con el secreto y el verificador
        3) revisa el id_token: emisor, aud, vencimiento, nonce y email_verified == true
        4) pregunta a userinfo: mismo sub y mismo correo
        5) ¿ya ligada? entra · si no → /mi-cuenta/google/vincular
```

- **Se apoya en `auth_oauth` de Odoo, pero su puerta queda cerrada** (`/auth_oauth/signin` y `/auth_oauth/oea` dan 404): no compara
  el `state` con la sesión, redirige a donde diga el `state` y crea usuarios sola. «Odoo.com» y Facebook quedan apagados.
- **Solo usuarios del portal.** Un usuario del equipo nunca entra ni se liga por aquí.
- **Una ficha, un Google; un Google, una ficha.** Nunca se fusionan fichas con historia. Una cuenta nueva y vacía sí se puede unir
  a la ficha de antes, con el código.
- **El código:** al azar, guardado como sello (HMAC con `DCASA_PIN_PEPPER`), 10 minutos, un uso, 5 intentos, atado a la cuenta de
  Google que lo pidió. Topes por hora: 3 por celular, 8 por conexión, 5 por cuenta de Google, 40 en todo el sitio. Los errores
  hacen esperar cada vez más (15 min a 24 h).
- **No se puede averiguar quién es cliente:** la página contesta lo mismo exista o no el celular.
- **Una ficha con Google ligado no se reclama** en `/socios/registro` solo con el celular
  (`res.partner._dcasa_reclamar_exige_codigo`).
- **El correo comprobado** (`dcasa_correo_verificado`) no se escribe a mano y se pierde si cambia el correo de la ficha.
- **Correos:** el código y el aviso «Cambió el acceso con Google» salen por la política de `dcasa_correo`, clase `acceso`.
- **El borde:** los POST llevan el freno de `acceso`; nada de `/mi-cuenta/google` se guarda en caché ni se repite.

## Qué se guarda (política de privacidad)

El correo de Google, el nombre si crea la cuenta con Google, el identificador de esa cuenta y, en el registro, la fecha, la conexión
(IP) y el navegador de cuando la ligó, cambió o quitó. No se guardan la foto, la contraseña ni los tokens de Google. La sección «Si
entras con tu cuenta de Google» (`/privacidad#privacidad-google`) la pone este módulo y **sale solo con Google encendido**, igual que
el botón y la pestaña de la ficha.

## Riesgos conocidos

1. **Ligar por el correo confía en el correo de la ficha.** Si alguien dictó el correo de otra persona, la dueña de ese correo
   entraría a esa ficha. Defensas: solo si la ficha no tiene usuario ni un PIN con el correo sin comprobar, y nadie más usa ese correo, el aviso, el registro y «Quitar
   Google».
2. **Quien reciba el código por WhatsApp entra a esa ficha.** Por eso va solo al celular de la ficha. Se puede dejar solo a Gerencia.
3. **El celular que alguien escribe para hacerse socio no se comprueba**, igual que en `/socios/registro`. Si ya es de otra ficha, pide
   el código. Quien compra como invitada con ese celular queda dentro de esa ficha, pero el usuario de la ficha no ve esa compra
   (reglas del portal en `dcasa_contactos/security/portal_compra_sin_cuenta.xml`, que valen también con Google apagado). Los puntos
   de esa compra sí van a la ficha del celular.
4. **El secreto de Google queda en la base** (campo solo de administradores, no sale en pantalla).
5. **Entrar con Google cierra las otras sesiones** de esa cuenta.
6. No se revisa la firma del `id_token`: llega directo de Google por HTTPS y se compara con una segunda llamada (`userinfo`).

## Quitarlo

Un cliente: ficha › Google › «Quitar Google», o él mismo en Mis datos. Todo: desinstalar `dcasa_google` y quitarlo de `ODOO_MODULES`
(`docker/entrypoint.sh`) y del `Makefile`.

## Pruebas

`addons/dcasa_google/tests/`: `scripts/test.sh dcasa_google`. Google se reemplaza con respuestas inventadas: ninguna prueba sale a
internet ni lleva un ID o un secreto de verdad.
