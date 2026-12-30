/*
 * El mapa para marcar el punto de entrega (docs/UBICACION.md). JavaScript simple, sin Odoo: lo usan la página del
 * enlace de un solo uso (/u/<secreto>) y el checkout de la tienda.
 *
 * Cómo funciona (la idea de Nébula, con lo que le faltaba):
 *   - El pin está FIJO en el centro y la clienta mueve el mapa debajo. El centro, cuando el mapa se detiene, es el
 *     punto. En el teléfono, con DOS dedos (gestureHandling «cooperative»): con uno baja la página. Con «greedy» un
 *     dedo que solo quería bajar la página arrastraba el mapa y cambiaba la casa sin que ella lo notara (auditoría 2).
 *     En la computadora, con el ratón como siempre. Un «idle» sin movimiento (cambiar a Satélite, el teclado, las
 *     teselas) no avisa nada: no es un punto nuevo. Donde el mapa ocupa la pantalla y no hay página que bajar (la
 *     capa del checkout y, desde el 2026-12-28, la página /u), se mueve con UN dedo: la opción ``capa``.
 *   - «Usar mi ubicación» pide el GPS (alta precisión). Si el error es de más de 100 m, se le pide mover el mapa hasta
 *     su puerta (el mapa abre a zoom 16, no 18: se ve el barrio para encontrarla): hasta entonces el punto no cuenta
 *     como bueno. Sin mapa, ese GPS no sirve: que lo intente en su puerta con la ubicación precisa o que busque su
 *     barriada (y la página no le muestra precio). En una computadora el «GPS» sale de la conexión a internet: se le
 *     dice que busque su barriada o use su celular. Sin permiso (o si falla), ``alFallarGps(código)`` (1 = sin permiso)
 *     y, en ``permiso``, una línea de cómo permitirla.
 *   - Buscar: la tabla de lugares de la tienda (barriadas, PH, lugares conocidos), con «buscar(texto)» que pone quien
 *     monta el mapa. Elegir uno centra el mapa ahí (origen «busqueda»), pero eso es la barriada, no su puerta: con
 *     mapa, el punto no es bueno hasta que lo MUEVA (auditoría 1); sin mapa vale, avisándole que es aproximado.
 *   - Sin clave de Google, si Google no carga o si RECHAZA la clave (``gm_authFailure``, o un mapa que no da su
 *     centro) no hay mapa: queda el modo «sin mapa» (GPS y búsqueda) y se avisa con ``alSinMapa``. Antes, con una
 *     clave mala, «Mi ubicación» se quedaba en «Buscando…» para siempre (auditoría 1).
 *
 * window.DcasaMapaEntrega.montar(opciones) → { punto(), conMapa(), centrar(lat, lon, zoom, origen, precision),
 *                                              alMostrar(), alCambiarElTamano(), destruir() }
 *   opciones: { mapa: Element|null, clave: string, nonce: string, botonGps: Element, aviso: Element,
 *               permiso: Element|null, alCambiar(estado), alSinMapa(motivo), alFallarGps(codigo),
 *               buscadorArriba: bool (el aviso va debajo del buscador: las flechas de «busque su barriada» apuntan 👆),
 *               capa: bool (el mapa llena una capa a pantalla completa, la del checkout: ahí la página no se desplaza
 *                     debajo, así que el mapa se mueve con UN dedo, y los botones de acercar de Google van arriba a la
 *                     derecha y solo en la computadora, para no chocar con el botón redondo de «Mi ubicación») }
 *   alMostrar(): la capa se acaba de abrir. El mapa se creó escondido (sin tamaño): que Google lo mida y vuelva al punto.
 *   alCambiarElTamano(): la caja del mapa cambió de tamaño sola (la hoja de /u creció, salió el teclado). El pin va al
 *     centro de la caja: si el centro se corre, la casa marcada cambiaría sin que nadie moviera el mapa. Se vuelve a
 *     poner el punto que había y, por un momento, un «idle» que traiga otro centro se devuelve a ese punto sin avisar.
 *     Con el dedo en el mapa no hace nada. La página de /u también usa ``capa`` (ocupa la pantalla y no se desplaza).
 * window.DcasaMapaEntrega.distanciaM(a, b): los metros entre dos puntos {lat, lon}. tactil(): ¿es un teléfono?
 *   estado: { lat, lon, origen, precision, zoom, bueno, motivo, aproximado }
 *   motivo (si no es bueno): sin_punto, lejos, buscado, impreciso, impreciso_sin_mapa.
 */
(function () {
  "use strict";

  var PANAMA = { lat: 8.9824, lng: -79.5199 };
  var PRECISION_MAX_M = 100;
  var ZOOM_MINIMO = 16; // con el mapa, para confirmar hay que estar a nivel de calle
  var ESPERA_GOOGLE_MS = 15000;
  var ZOOM_CASA = 18;
  var ZOOM_BARRIO = 16; // GPS impreciso con mapa: se ve el barrio para mover el pin hasta la puerta
  var PERMISO = "🔓 Para usar «Mi ubicación», permita la ubicación en los ajustes de su navegador.";
  var cargando = null;
  var claveRechazada = false;
  var alRechazarClave = [];

  // Google llama a window.gm_authFailure cuando la clave no sirve (otro dominio, sin facturación, API apagada). El
  // mapa ya se creó y se ve gris con «algo salió mal»: hay que pasar al modo sin mapa.
  function escucharClaveRechazada() {
    if (window.gm_authFailure && window.gm_authFailure.dcasa) return;
    var anterior = window.gm_authFailure;
    var alFallar = function () {
      claveRechazada = true;
      alRechazarClave.slice().forEach(function (fn) {
        try {
          fn();
        } catch (e) {
          // una página ya cerrada no detiene a las demás
        }
      });
      if (typeof anterior === "function") anterior();
    };
    alFallar.dcasa = true;
    window.gm_authFailure = alFallar;
  }

  function cargarGoogle(clave, nonce) {
    escucharClaveRechazada();
    if (claveRechazada) return Promise.reject(new Error("clave"));
    if (window.google && window.google.maps && window.google.maps.Map) return Promise.resolve(window.google.maps);
    if (cargando) return cargando;
    cargando = new Promise(function (resolver, rechazar) {
      var nombre = "dcasaMapaListo" + Math.random().toString(36).slice(2);
      var reloj = setTimeout(function () {
        rechazar(new Error("teselas"));
      }, ESPERA_GOOGLE_MS);
      window[nombre] = function () {
        clearTimeout(reloj);
        try {
          delete window[nombre];
        } catch (e) {
          window[nombre] = undefined;
        }
        if (claveRechazada) rechazar(new Error("clave"));
        else resolver(window.google.maps);
      };
      var s = document.createElement("script");
      s.src =
        "https://maps.googleapis.com/maps/api/js?key=" + encodeURIComponent(clave) +
        "&v=weekly&language=es&region=PA&loading=async&callback=" + nombre;
      s.async = true;
      if (nonce) s.nonce = nonce;
      s.onerror = function () {
        clearTimeout(reloj);
        rechazar(new Error("libreria"));
      };
      document.head.appendChild(s);
    });
    cargando.catch(function () {
      cargando = null;
    });
    return cargando;
  }

  function texto(el, valor) {
    if (el) el.textContent = valor || "";
  }

  function redondo(n) {
    return Math.round(n * 1e7) / 1e7;
  }

  // ¿Un teléfono o una tableta (el dedo es el puntero principal)? En la computadora el «GPS» sale de la conexión a
  // internet (no del aparato) y el mapa se mueve con el ratón.
  function tactil() {
    try {
      return !!(window.matchMedia && window.matchMedia("(pointer: coarse)").matches);
    } catch (e) {
      return false;
    }
  }

  function distanciaM(a, b) {
    if (!a || !b || a.lat === null || b.lat === null) return Infinity;
    var r = 6371000, rad = Math.PI / 180;
    var dLat = (b.lat - a.lat) * rad, dLon = (b.lon - a.lon) * rad;
    var h = Math.sin(dLat / 2) * Math.sin(dLat / 2) +
      Math.cos(a.lat * rad) * Math.cos(b.lat * rad) * Math.sin(dLon / 2) * Math.sin(dLon / 2);
    return 2 * r * Math.asin(Math.min(1, Math.sqrt(h)));
  }

  function montar(op) {
    var estado = { lat: null, lon: null, origen: null, precision: null, zoom: null };
    var mapa = null;
    var porCodigo = false; // el próximo «idle» lo provocó el código (GPS, búsqueda), no la clienta
    var marcado = false; // hasta que haya GPS, búsqueda o la clienta mueva el mapa, no hay punto
    var vivo = true;
    var sinMapaYa = false;
    var ultimoPuesto = null; // el último punto que dio el GPS o la búsqueda (por si Google no da el centro)
    var avisado = null; // lo último que se le avisó a la página (un «idle» igual no es un punto nuevo)
    var arrastrando = false; // la clienta tiene el dedo (o el ratón) moviendo el mapa
    var fijo = null; // tras un cambio de tamaño: el punto que tiene que seguir bajo el pin
    var relojFijo = null;
    // ¿Hacia dónde queda el buscador desde el aviso? En /u y en el checkout el aviso vive en la
    // hoja, DEBAJO del buscador (👆); sin ``buscadorArriba``, encima (👇). Una flecha al revés manda a buscar donde no es.
    var FLECHA = op.buscadorArriba ? "👆" : "👇";
    var AQUI = op.buscadorArriba ? "aquí arriba 👆" : "aquí abajo 👇";

    function bueno() {
      if (estado.lat === null) return { bueno: false, motivo: "sin_punto" };
      if (mapa && (estado.zoom || 0) < ZOOM_MINIMO) return { bueno: false, motivo: "lejos" };
      // Lo buscado es la barriada, no la puerta: con el mapa, hay que moverlo hasta la casa.
      if (mapa && estado.origen === "busqueda") return { bueno: false, motivo: "buscado" };
      if (estado.origen === "gps" && estado.precision !== null && estado.precision > PRECISION_MAX_M) {
        // Con mapa se corrige moviéndolo; sin mapa no hay cómo: en una computadora el «GPS» sale de la conexión a
        // internet y puede errar por kilómetros. Que lo intente en su puerta o busque su barriada.
        return { bueno: false, motivo: mapa ? "impreciso" : "impreciso_sin_mapa" };
      }
      return { bueno: true, motivo: "" };
    }

    function estadoParaFuera() {
      var b = bueno();
      return {
        lat: estado.lat, lon: estado.lon, origen: estado.origen, precision: estado.precision, zoom: estado.zoom,
        bueno: b.bueno, motivo: b.motivo, aproximado: b.bueno && estado.origen === "busqueda",
      };
    }

    function avisar() {
      if (!vivo) return;
      var p = estadoParaFuera();
      // Avisos cortos y con ícono: la gente no lee párrafos (el dueño, 2026-11-25).
      if (p.motivo === "lejos") texto(op.aviso, "🔍 Acérquese más y ponga el pin en su puerta");
      else if (p.motivo === "buscado") texto(op.aviso, "👆 Ahora mueva el mapa hasta su puerta");
      else if (p.motivo === "impreciso") texto(op.aviso, "👆 Mueva el mapa: ponga el pin en su puerta");
      else if (p.motivo === "impreciso_sin_mapa")
        texto(op.aviso, tactil()
          ? "📍 Su teléfono no da la ubicación exacta. Active la ubicación precisa y toque «Mi ubicación» en su " +
            "puerta, o busque su barriada " + FLECHA
          : "📍 La computadora no da la ubicación exacta: busque su barriada " + FLECHA + " o use su celular");
      else if (p.aproximado)
        texto(op.aviso, "📍 Es aproximado (su barriada). En su puerta, toque «Mi ubicación» para que sea exacto");
      else texto(op.aviso, "");
      avisado = { lat: estado.lat, lon: estado.lon, zoom: estado.zoom, origen: estado.origen };
      if (op.alCambiar) op.alCambiar(p);
    }

    // Sin mapa de aquí en adelante (no cargó, Google rechazó la clave o el mapa no da su centro). El punto que ya
    // había (GPS o búsqueda) se queda; la página lo sabe por ``alSinMapa`` y esconde el marco.
    function sinMapa(motivo) {
      if (!vivo || sinMapaYa) return;
      sinMapaYa = true;
      mapa = null;
      if (op.mapa) op.mapa.classList.add("o_dcasa_mapa_sin_mapa");
      if (op.alSinMapa) op.alSinMapa(motivo);
      if (estado.lat === null) {
        texto(op.aviso, "🗺️ El mapa no cargó. Toque «Mi ubicación» o busque su barriada " + FLECHA);
        if (op.alCambiar) op.alCambiar(estadoParaFuera());
      } else {
        estado.zoom = null;
        avisar();
      }
    }

    function alFallarLaClave() {
      sinMapa("clave");
    }
    alRechazarClave.push(alFallarLaClave);

    function tomarCentro() {
      var c = null;
      try {
        c = mapa && mapa.getCenter();
      } catch (e) {
        c = null;
      }
      if (!c || typeof c.lat !== "function") {
        // Google no da el centro (clave rechazada o mapa roto): vale el último punto del GPS o de la búsqueda.
        if (ultimoPuesto) {
          estado.lat = ultimoPuesto.lat;
          estado.lon = ultimoPuesto.lon;
        }
        sinMapa("centro");
        return;
      }
      estado.lat = redondo(c.lat());
      estado.lon = redondo(c.lng());
      estado.zoom = mapa.getZoom();
    }

    // Tras un cambio de tamaño de la caja: ¿el centro ya no es el punto que había? Entonces se devuelve (a lo sumo
    // tres veces: un mapa que no lo acepta no se queda dando vueltas) y ese «idle» no cuenta como un punto nuevo.
    function seCorrio() {
      var c = null;
      try {
        c = mapa.getCenter();
      } catch (e) {
        c = null;
      }
      if (!c || typeof c.lat !== "function") return false; // sin centro: lo resuelve tomarCentro (pasa a sin mapa)
      if (redondo(c.lat()) === fijo.lat && redondo(c.lng()) === fijo.lon) return false;
      if (fijo.veces >= 3) {
        fijo = null;
        return false;
      }
      fijo.veces++;
      porCodigo = true;
      try {
        mapa.setCenter({ lat: fijo.lat, lng: fijo.lon });
      } catch (e) {
        fijo = null;
        return false;
      }
      return true;
    }

    function alCambiarElTamano() {
      if (!mapa || arrastrando) return;
      try {
        var eventos = window.google && window.google.maps && window.google.maps.event;
        if (eventos && eventos.trigger) eventos.trigger(mapa, "resize");
      } catch (e) {
        // sin «resize» el mapa se mide solo
      }
      if (estado.lat === null) return; // todavía no hay punto que sostener
      fijo = { lat: estado.lat, lon: estado.lon, veces: 0 };
      clearTimeout(relojFijo);
      relojFijo = setTimeout(function () {
        fijo = null;
      }, 800);
      porCodigo = true;
      try {
        mapa.setCenter({ lat: fijo.lat, lng: fijo.lon });
      } catch (e) {
        fijo = null;
      }
    }

    function centrar(lat, lon, zoom, origen, precision) {
      estado.origen = origen;
      estado.precision = precision === undefined ? null : precision;
      marcado = true;
      fijo = null; // un punto nuevo (GPS, búsqueda): ya no hay nada que sostener
      ultimoPuesto = { lat: redondo(lat), lon: redondo(lon) };
      texto(op.permiso, "");
      if (mapa) {
        porCodigo = true;
        try {
          mapa.setCenter({ lat: lat, lng: lon });
          mapa.setZoom(zoom || ZOOM_CASA);
        } catch (e) {
          // el mapa se rompió: tomarCentro (aquí abajo) pasa al modo sin mapa con este mismo punto
        }
        // El «idle» de Google llega después; por si no llega (mismo centro y zoom), se toma ya.
        tomarCentro();
        if (!mapa) return; // pasó al modo sin mapa: ya avisó
      } else {
        estado.lat = ultimoPuesto.lat;
        estado.lon = ultimoPuesto.lon;
        estado.zoom = null;
      }
      avisar();
    }

    if (op.mapa && op.clave) {
      cargarGoogle(op.clave, op.nonce).then(function (maps) {
        if (!vivo || sinMapaYa) return;
        var opciones = {
          center: PANAMA, zoom: 12, gestureHandling: tactil() && !op.capa ? "cooperative" : "greedy",
          clickableIcons: false, disableDefaultUI: true, zoomControl: true, mapTypeControl: true,
          mapTypeControlOptions: { mapTypeIds: ["roadmap", "hybrid"] },
        };
        if (op.capa) {
          // En la capa, abajo a la derecha va «Mi ubicación»: los botones de acercar suben (en el teléfono sobran: se
          // acerca con dos dedos).
          opciones.zoomControl = !tactil();
          if (maps.ControlPosition) opciones.zoomControlOptions = { position: maps.ControlPosition.RIGHT_TOP };
        }
        mapa = new maps.Map(op.mapa, opciones);
        op.mapa.classList.add("o_dcasa_mapa_listo");
        mapa.addListener("dragstart", function () {
          porCodigo = false;
          marcado = true;
          arrastrando = true;
          fijo = null;
          estado.origen = "pin";
          estado.precision = null;
        });
        mapa.addListener("zoom_changed", function () {
          if (!porCodigo) fijo = null; // acercó o alejó a mano: eso sí es suyo
          if (!porCodigo && marcado && estado.origen !== "gps") estado.origen = estado.origen || "pin";
        });
        mapa.addListener("idle", function () {
          var deCodigo = porCodigo;
          porCodigo = false;
          arrastrando = false;
          if (!marcado || !mapa) return;
          if (fijo && seCorrio()) return; // el cambio de tamaño corrió el centro: se devolvió al punto, sin avisar
          tomarCentro();
          if (!mapa) return;
          if (!deCodigo && !estado.origen) estado.origen = "pin";
          // Sin movimiento de verdad (Satélite, el teclado del teléfono, las teselas que terminan de cargar): nada que
          // avisar. Antes cada «idle» des-confirmaba el «sí» (auditoría 2).
          if (avisado && avisado.lat === estado.lat && avisado.lon === estado.lon && avisado.zoom === estado.zoom &&
            avisado.origen === estado.origen) return;
          avisar();
        });
        if (claveRechazada) {
          sinMapa("clave");
          return;
        }
        if (estado.lat !== null) {
          var impreciso = estado.origen === "gps" && estado.precision !== null && estado.precision > PRECISION_MAX_M;
          centrar(estado.lat, estado.lon, impreciso ? ZOOM_BARRIO : ZOOM_CASA, estado.origen, estado.precision);
        }
      }).catch(function (error) {
        sinMapa((error && error.message) || "libreria");
      });
    } else if (op.mapa) {
      op.mapa.classList.add("o_dcasa_mapa_sin_mapa");
    }

    // En el teléfono el mapa se mueve con dos dedos: la pista lo dice (con un dedo baja la página).
    var pista = op.mapa && op.mapa.parentElement && op.mapa.parentElement.querySelector(".o_dcasa_ubic_pista, .pista");
    if (pista && tactil() && !op.capa) {
      var nodos = pista.childNodes;
      for (var i = nodos.length - 1; i >= 0; i--) {
        if (nodos[i].nodeType === 3 && nodos[i].textContent.trim()) {
          nodos[i].textContent = "Mueva el mapa con dos dedos";
          break;
        }
      }
    }

    function falloGps(codigo, conMapa, sinMapaTexto) {
      if (op.botonGps) op.botonGps.disabled = false;
      texto(op.aviso, mapa ? conMapa : sinMapaTexto);
      texto(op.permiso, codigo === 1 ? PERMISO : "");
      if (op.alFallarGps) op.alFallarGps(codigo);
    }

    function usarGps() {
      if (!navigator.geolocation) {
        falloGps(0, "👆 Mueva el mapa hasta su casa", "Busque su barriada " + AQUI);
        return;
      }
      texto(op.aviso, "📍 Buscando…");
      if (op.botonGps) op.botonGps.disabled = true;
      navigator.geolocation.getCurrentPosition(
        function (pos) {
          if (op.botonGps) op.botonGps.disabled = false;
          try {
            var precision = Math.round(pos.coords.accuracy || 0);
            // Impreciso: zoom 16 (se ve el barrio para mover el pin); bueno: a nivel de la casa.
            centrar(pos.coords.latitude, pos.coords.longitude, precision > PRECISION_MAX_M ? ZOOM_BARRIO : ZOOM_CASA,
              "gps", precision);
          } catch (e) {
            // Nunca dejar «Buscando…» colgado.
            falloGps(2, "No la encontramos: 👆 mueva el mapa o busque su barriada",
              "No la encontramos: intente otra vez o busque su barriada " + FLECHA);
          }
        },
        function (error) {
          if (error && error.code === 1) {
            falloGps(1, "🔒 Sin permiso de ubicación: 👆 mueva el mapa o busque su barriada",
              "🔒 Sin permiso de ubicación: busque su barriada " + AQUI);
          } else {
            falloGps((error && error.code) || 2, "No la encontramos: 👆 mueva el mapa o busque su barriada",
              "No la encontramos: intente otra vez o busque su barriada " + FLECHA);
          }
        },
        { enableHighAccuracy: true, timeout: 12000, maximumAge: 0 }
      );
    }

    if (op.botonGps) op.botonGps.addEventListener("click", usarGps);

    // La capa del checkout se acaba de abrir: el mapa se creó con la capa cerrada (sin tamaño). Se le avisa a Google
    // que mida otra vez y se vuelve a poner el centro (el punto, o donde estaba). No es un punto nuevo: no avisa.
    function alMostrar() {
      if (!mapa) return;
      try {
        var eventos = window.google && window.google.maps && window.google.maps.event;
        if (eventos && eventos.trigger) eventos.trigger(mapa, "resize");
        var c = mapa.getCenter();
        var centro = estado.lat !== null ? { lat: estado.lat, lng: estado.lon }
          : c && typeof c.lat === "function" ? { lat: c.lat(), lng: c.lng() } : null;
        if (centro) {
          porCodigo = true;
          mapa.setCenter(centro);
        }
      } catch (e) {
        // si el mapa se rompió, el próximo movimiento pasa al modo sin mapa (tomarCentro)
      }
    }

    return {
      punto: estadoParaFuera,
      conMapa: function () {
        return !!mapa;
      },
      centrar: centrar,
      alMostrar: alMostrar,
      alCambiarElTamano: alCambiarElTamano,
      destruir: function () {
        vivo = false;
        clearTimeout(relojFijo);
        var i = alRechazarClave.indexOf(alFallarLaClave);
        if (i >= 0) alRechazarClave.splice(i, 1);
        if (op.botonGps) op.botonGps.removeEventListener("click", usarGps);
      },
    };
  }

  window.DcasaMapaEntrega = {
    montar: montar, cargarGoogle: cargarGoogle, ZOOM_MINIMO: ZOOM_MINIMO, distanciaM: distanciaM, tactil: tactil,
  };
})();
