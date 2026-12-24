/* Service worker de «Mis entregas» (docs/CHOFERES.md › «Avisos en el celular»).
 *
 * Se sirve en /choferes/sw.js (controllers/push.py) para que su alcance sea /choferes. Hace solo dos cosas:
 *   1. «push»: muestra el aviso que mandó el servidor («Hay un pedido nuevo en <zona>…»). SIEMPRE muestra algo, aunque el
 *      mensaje llegue vacío o dañado: Safari retira el permiso a quien recibe un aviso y no lo muestra.
 *   2. «notificationclick»: al tocar el aviso abre /choferes/disponibles (la pestaña de los pedidos por tomar; sin
 *      sesión, el servidor lleva a entrar), nunca otra dirección: lo que llegue en el mensaje no decide a dónde se va.
 * No guarda nada en caché y no contesta peticiones: la lista de pedidos tiene que ser siempre la de ahora.
 */
'use strict';

const RUTA = '/choferes';                    // el alcance: toda ventana de la app
const DESTINO = '/choferes/disponibles';     // adónde lleva el aviso: los pedidos por tomar
const ICONO = '/dcasa_choferes/static/src/img/chofer-192.png';
const INSIGNIA = '/dcasa_choferes/static/src/img/chofer-badge-96.png';
const TITULO_DE_RESPALDO = "Baby Caleb · Pedido nuevo";
const CUERPO_DE_RESPALDO = 'Hay un pedido nuevo. Ábrelo y tómalo si puedes llevarlo.';

self.addEventListener('install', () => self.skipWaiting());
self.addEventListener('activate', (evento) => evento.waitUntil(self.clients.claim()));

// Un manejador de «fetch» que no hace nada: no contesta por su cuenta, así que el navegador sigue de largo a la red.
// Algunas versiones de Chrome para Android lo piden para ofrecer «Instalar aplicación».
self.addEventListener('fetch', () => {});

function texto(valor, respaldo, maximo) {
  return typeof valor === 'string' && valor.trim() ? valor.trim().slice(0, maximo) : respaldo;
}

self.addEventListener('push', (evento) => {
  let datos = {};
  try {
    datos = evento.data ? evento.data.json() : {};
  } catch (error) {
    datos = {};
  }
  if (!datos || typeof datos !== 'object') {
    datos = {};
  }
  const opciones = {
    body: texto(datos.cuerpo, CUERPO_DE_RESPALDO, 200),
    icon: ICONO,
    badge: INSIGNIA,
    lang: 'es',
    vibrate: [200, 100, 200],
    data: { url: DESTINO },
  };
  const etiqueta = texto(datos.tag, '', 64);
  if (etiqueta) {
    opciones.tag = etiqueta;       // una por oferta: dos pedidos nuevos son dos avisos
  }
  evento.waitUntil(self.registration.showNotification(texto(datos.titulo, TITULO_DE_RESPALDO, 80), opciones));
});

self.addEventListener('notificationclick', (evento) => {
  evento.notification.close();
  evento.waitUntil((async () => {
    const ventanas = await self.clients.matchAll({ type: 'window', includeUncontrolled: true });
    for (const ventana of ventanas) {
      let enlace;
      try {
        enlace = new URL(ventana.url);
      } catch (error) {
        continue;
      }
      if (enlace.origin === self.location.origin && (enlace.pathname === RUTA || enlace.pathname.startsWith(RUTA + '/'))) {
        const enfocada = await ventana.focus();
        try {
          await (enfocada || ventana).navigate(DESTINO);  // los disponibles de ahora, no lo que había quedado abierto
        } catch (error) {
          // si no se puede navegar, basta con haberla traído al frente
        }
        return enfocada;
      }
    }
    return self.clients.openWindow(DESTINO);
  })());
});
