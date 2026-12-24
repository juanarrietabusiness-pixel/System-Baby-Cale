/* La pantalla «Avisos de pedidos nuevos» de /choferes/avisos (docs/CHOFERES.md › «Avisos en el celular»).
 *
 * Es el ÚNICO script de «Mis entregas» (el resto de las pantallas sigue sin script). Registra el service worker, le pide
 * permiso al chofer (solo cuando toca «Activar avisos»), se suscribe al servicio de aviso del navegador con la clave
 * pública de la tienda (data-clave) y le manda la suscripción al servidor, que la liga a la ficha del chofer de la sesión.
 * Sin CSRF no hay registro: el token va en data-csrf. Cada vez que se abre esta pantalla se vuelve a mandar la
 * suscripción de este celular (así, si el navegador la cambió, el servidor se entera). */
(function () {
  'use strict';

  var raiz = document.getElementById('avisos');
  if (!raiz) {
    return;
  }
  var clave = raiz.getAttribute('data-clave') || '';
  var csrf = raiz.getAttribute('data-csrf') || '';
  var estado = document.getElementById('av-estado');
  var botonActivar = document.getElementById('av-activar');
  var botonQuitar = document.getElementById('av-desactivar');
  var botonInstalar = document.getElementById('av-instalar');
  var registro = null;
  var ofertaDeInstalar = null;

  function mostrar(texto, tipo, visibles) {
    estado.textContent = texto;
    estado.className = tipo === 'error' ? 'aviso error' : 'aviso';
    botonActivar.hidden = visibles.indexOf('activar') === -1;
    botonQuitar.hidden = visibles.indexOf('quitar') === -1;
  }

  function aBytes(base64url) {
    var relleno = '='.repeat((4 - (base64url.length % 4)) % 4);
    var base64 = (base64url + relleno).replace(/-/g, '+').replace(/_/g, '/');
    var crudo = atob(base64);
    var bytes = new Uint8Array(crudo.length);
    for (var i = 0; i < crudo.length; i += 1) {
      bytes[i] = crudo.charCodeAt(i);
    }
    return bytes;
  }

  function igualesLasClaves(suscripcion) {
    var guardada = suscripcion.options && suscripcion.options.applicationServerKey;
    if (!guardada) {
      return true;
    }
    var a = new Uint8Array(guardada);
    var b = aBytes(clave);
    if (a.length !== b.length) {
      return false;
    }
    for (var i = 0; i < a.length; i += 1) {
      if (a[i] !== b[i]) {
        return false;
      }
    }
    return true;
  }

  function mandar(ruta, datos) {
    var cuerpo = new URLSearchParams();
    cuerpo.set('csrf_token', csrf);
    Object.keys(datos).forEach(function (nombre) {
      cuerpo.set(nombre, datos[nombre]);
    });
    return fetch(ruta, { method: 'POST', body: cuerpo, credentials: 'same-origin', cache: 'no-store' })
      .then(function (respuesta) {
        if (!respuesta.ok) {
          throw new Error('servidor ' + respuesta.status);
        }
        return respuesta;
      });
  }

  function guardarEnElServidor(suscripcion) {
    var datos = suscripcion.toJSON();
    var llaves = datos.keys || {};
    return mandar('/choferes/avisos/suscribir', {
      endpoint: datos.endpoint || '', p256dh: llaves.p256dh || '', auth: llaves.auth || '',
    });
  }

  function mostrarActivo() {
    mostrar('Listo: este celular recibe los avisos de pedidos nuevos. Te avisamos aunque no tengas la app abierta.', 'ok', ['quitar']);
  }

  function mostrarParaActivar() {
    mostrar('Los avisos no están activados en este celular.', 'ok', ['activar']);
  }

  function revisar() {
    if (Notification.permission === 'denied') {
      mostrar('Bloqueaste los avisos en este celular. Para recibirlos, permítelos en los ajustes del navegador o de la app y vuelve aquí.', 'error', []);
      return Promise.resolve();
    }
    return registro.pushManager.getSubscription().then(function (suscripcion) {
      if (suscripcion && !igualesLasClaves(suscripcion)) {
        return suscripcion.unsubscribe().then(function () {
          mostrarParaActivar();
        });
      }
      if (suscripcion && Notification.permission === 'granted') {
        return guardarEnElServidor(suscripcion).then(mostrarActivo, function () {
          mostrar('Este celular ya tiene los avisos, pero no pudimos avisarle a Baby Caleb. Toca «Activar avisos» para intentarlo otra vez.', 'error', ['activar']);
        });
      }
      mostrarParaActivar();
      return null;
    });
  }

  function suscribir() {
    var opciones = { userVisibleOnly: true, applicationServerKey: aBytes(clave) };
    return registro.pushManager.subscribe(opciones).catch(function (error) {
      if (error && error.name === 'InvalidStateError') {      // había una con otra clave: se cambia por la de ahora
        return registro.pushManager.getSubscription().then(function (vieja) {
          return (vieja ? vieja.unsubscribe() : null);
        }).then(function () {
          return registro.pushManager.subscribe(opciones);
        });
      }
      throw error;
    });
  }

  function activar() {
    botonActivar.disabled = true;
    Notification.requestPermission().then(function (permiso) {
      if (permiso !== 'granted') {
        return revisar();
      }
      return suscribir().then(guardarEnElServidor).then(function () {
        mostrarActivo();
        return registro.showNotification("Baby Caleb · Avisos activados", {
          body: 'Así te va a llegar cada pedido nuevo.', icon: '/dcasa_choferes/static/src/img/chofer-192.png',
          badge: '/dcasa_choferes/static/src/img/chofer-badge-96.png', lang: 'es', data: { url: '/choferes' },
        });
      });
    }).catch(function () {
      mostrar('No pudimos activar los avisos. Intenta otra vez y, si sigue igual, avísale a Baby Caleb.', 'error', ['activar']);
    }).then(function () {
      botonActivar.disabled = false;
    });
  }

  function quitar() {
    botonQuitar.disabled = true;
    registro.pushManager.getSubscription().then(function (suscripcion) {
      if (!suscripcion) {
        return null;
      }
      var direccion = suscripcion.endpoint;
      return suscripcion.unsubscribe().then(function () {
        return mandar('/choferes/avisos/quitar', { endpoint: direccion });
      });
    }).then(function () {
      mostrarParaActivar();
    }).catch(function () {
      mostrar('No pudimos quitar los avisos. Intenta otra vez.', 'error', ['quitar']);
    }).then(function () {
      botonQuitar.disabled = false;
    });
  }

  function sinSoporte() {
    var enIphone = /iphone|ipad|ipod/i.test(navigator.userAgent);
    var instalada = window.navigator.standalone === true ||
      (window.matchMedia && window.matchMedia('(display-mode: standalone)').matches);
    if (enIphone && !instalada) {
      mostrar('En iPhone los avisos funcionan con la app instalada: sigue los pasos de abajo («iPhone»), abre la app desde su ícono y vuelve a esta pantalla.', 'ok', []);
    } else {
      mostrar('Este celular o este navegador no permite avisos. No pasa nada: la lista de pedidos se actualiza sola cada minuto.', 'ok', []);
    }
  }

  window.addEventListener('beforeinstallprompt', function (evento) {
    evento.preventDefault();
    ofertaDeInstalar = evento;
    botonInstalar.hidden = false;
  });
  botonInstalar.addEventListener('click', function () {
    if (!ofertaDeInstalar) {
      return;
    }
    ofertaDeInstalar.prompt();
    ofertaDeInstalar = null;
    botonInstalar.hidden = true;
  });
  botonActivar.addEventListener('click', activar);
  botonQuitar.addEventListener('click', quitar);

  if (!clave || !('serviceWorker' in navigator) || !('PushManager' in window) || !('Notification' in window)) {
    sinSoporte();
    return;
  }
  navigator.serviceWorker.register('/choferes/sw.js', { scope: '/choferes' })
    .then(function () {
      return navigator.serviceWorker.ready;
    })
    .then(function (listo) {
      registro = listo;
      return revisar();
    })
    .catch(function () {
      mostrar('No pudimos preparar los avisos en este celular. Intenta otra vez más tarde.', 'error', []);
    });
}());
