/* La página donde la clienta completa su compra (views/compra_pagina.xml, controllers/compra.py). Sin librerías.
 *
 * El servidor decide todo: qué falta, qué se puede cambiar y si se puede pagar. Lo guardado llega TAPADO; lo que ella
 * acaba de escribir se le enseña entero solo a ella, desde su propio teléfono (sessionStorage), para que lo revise.
 * Todo se pinta con textContent: nada de lo que viene del pedido se lee como HTML. */
(function () {
  "use strict";
  var raiz = document.getElementById("o_compra"), ruta = raiz.dataset.ruta;
  function el(id) { return document.getElementById(id); }
  if (!ruta || !el("o_compra_todo")) return;
  var estado = null, tipo = "cedula", seguro = "", ocupado = false, otroCorreo = false, corregir = {}, otra = false;
  var CLAVE = "o_compra_" + ruta;
  var AYUDA_ID = {
    cedula: ["8-123-456", "Con sus guiones, tal como sale. Si es extranjero: E-8-123456."],
    pasaporte: ["AB123456", "Solo letras y números, tal como sale en su pasaporte."],
    ruc: ["1234567-1-123456", "Con sus guiones. Si tiene DV, escríbalo al final."],
  };

  // --- Lo que escribió en este teléfono -----------------------------------------------------------------------------
  function escrito() {
    try { return JSON.parse(sessionStorage.getItem(CLAVE) || "{}") || {}; } catch (_e) { return {}; }
  }
  function recordar(campo, valor) {
    try { var d = escrito(); d[campo] = valor; sessionStorage.setItem(CLAVE, JSON.stringify(d)); } catch (_e) { /* privado */ }
  }
  function olvidar() { try { sessionStorage.removeItem(CLAVE); } catch (_e) { /* privado */ } }

  // --- El servidor ---------------------------------------------------------------------------------------------------
  function pedir(accion, datos) {
    return fetch(ruta + "/" + accion, { method: "POST", credentials: "same-origin",
      headers: { "Content-Type": "application/json" }, body: JSON.stringify(datos || {}) })
      .then(function (r) { return r.json().catch(function () { return {}; }).then(function (j) {
        if (r.status === 429) return { aviso: "Muchos intentos seguidos. Espere un minuto y vuelva a tocar." };
        if (!r.ok && !j.estado && !j.aviso) return { aviso: "Algo falló de nuestro lado. Intente otra vez." };
        return j; }); })
      .catch(function () { return { aviso: "Sin conexión. Revise su internet y vuelva a tocar." }; });
  }
  function hacer(accion, datos, boton, texto) {
    if (ocupado) return Promise.resolve(null);
    ocupado = true;
    var antes = boton ? boton.textContent : "";
    if (boton && texto) boton.textContent = texto;
    if (boton) boton.disabled = true;
    return pedir(accion, datos).then(function (r) {
      ocupado = false;
      if (boton) { boton.disabled = false; if (texto) boton.textContent = antes; }
      avisar(r.aviso || "");
      if (r.estado) estado = r.estado;
      return r;
    });
  }

  // --- Pintar --------------------------------------------------------------------------------------------------------
  function nodo(etiqueta, clase, texto) {
    var n = document.createElement(etiqueta);
    if (clase) n.className = clase;
    if (texto !== undefined && texto !== null) n.textContent = texto;
    return n;
  }
  function avisar(texto) { var a = el("o_compra_aviso"); a.textContent = texto; a.hidden = !texto; if (texto) a.scrollIntoView({ block: "nearest" }); }
  // «E-8-123456» no se parte en dos renglones (el guion que no corta es solo para leer, nunca para guardar).
  function entero(texto) { return (texto || "").replace(/([0-9A-Z])-(?=[0-9A-Z])/g, "$1\u2011"); }
  function error(campo, texto) {
    var e = el("o_e_" + campo), c = el("o_" + campo), ayuda = el("o_a_" + campo);
    e.textContent = entero(texto); e.hidden = !texto;
    if (ayuda) ayuda.hidden = !!texto;   // el error ya dice cómo se escribe
    if (c) { c.classList.toggle("mal", !!texto); c.setAttribute("aria-invalid", texto ? "true" : "false"); }
  }
  function fila(titulo, valor, nota, boton) {
    var f = nodo("div", "dado"), q = nodo("div", "que");
    q.appendChild(nodo("b", "", titulo)); q.appendChild(nodo("span", "", valor || "—"));
    if (nota) q.appendChild(nodo("small", "", nota));
    f.appendChild(q); if (boton) f.appendChild(boton);
    return f;
  }
  function suelto(texto, etiqueta, alTocar) {
    var b = nodo("button", "suelto", texto); b.type = "button";
    if (etiqueta) b.setAttribute("aria-label", etiqueta);
    b.addEventListener("click", function () { alTocar(b); });
    return b;
  }
  function estaMal(dato, nombre) {
    return suelto("Está mal", nombre + " está mal: avisar a la tienda", function (b) {
      hacer("mal", { dato: dato }, b).then(function (r) {
        if (r && r.ok) { b.textContent = "Ya les avisamos"; b.disabled = true; }
      });
    });
  }
  // Lo que escribió aquí se enseña entero solo si es lo mismo que quedó guardado (lo tapado calza con ello): si alguien lo
  // cambió después, se ve lo guardado, tapado.
  function calza(tapado, mio) {
    function llano(t) { return String(t).toUpperCase().replace(/[\s.\-]/g, ""); }
    var partes = llano(tapado).split("•••"), m = llano(mio), desde = 0;
    if (partes.length < 2) return llano(tapado) === m;
    return partes.every(function (p, i) {
      if (i === partes.length - 1) return m.length - p.length >= desde && m.slice(m.length - p.length) === p;
      var j = m.indexOf(p, desde); desde = j + p.length;
      return i ? j >= 0 : j === 0;
    });
  }
  function valorDe(campo) {
    var d = estado.datos[campo], mio = escrito()[campo];
    return d.edita && !d.falta && mio && calza(d.valor, mio) ? mio : d.valor;
  }
  function pide(campo) { return estado.datos[campo].falta || (estado.datos[campo].edita && corregir[campo]); }

  function pintarDatos() {
    var d = estado.datos, mios = escrito(), ya = el("o_ya_estan");
    el("o_compra_hola").textContent = estado.saludo ? estado.saludo + ", complete sus datos" : "Sus datos";
    ["nombre", "cedula"].forEach(function (c) { el("o_c_" + c).hidden = !pide(c); });
    el("o_c_correo").hidden = !(d.correo.falta || otroCorreo);
    el("o_a_correo").textContent = d.correo.falta ? "Ahí le llega su factura." : "Lo usamos solo para la factura de este pedido.";
    ["nombre", "cedula", "correo"].forEach(function (c) { if (!el("o_" + c).value && mios[c]) el("o_" + c).value = mios[c]; });
    elegirTipo(tipo, true);
    ya.textContent = "";
    ya.appendChild(nodo("h2", "", "Lo que ya tenemos"));
    if (!pide("nombre")) ya.appendChild(fila("Nombre", valorDe("nombre"), "", d.nombre.edita ? corrige("nombre") : estaMal("nombre", "El nombre")));
    if (!pide("cedula")) ya.appendChild(fila(d.cedula.tipo, valorDe("cedula"), "", d.cedula.edita ? corrige("cedula") : estaMal("cedula", "El documento")));
    if (!d.correo.falta && !otroCorreo) ya.appendChild(fila("Correo", valorDe("correo"), d.correo.solo_este_pedido ? "Solo para este pedido" : "",
      d.correo.edita ? suelto("Usar otro", "Usar otro correo para este pedido", function () { otroCorreo = true; el("o_correo").value = ""; pintarDatos(); el("o_correo").focus(); }) : null));
    if (d.celular.valor) ya.appendChild(fila("Celular", d.celular.valor));
    ya.hidden = false;
  }
  function corrige(campo) {
    return suelto("Corregir", "Corregir " + campo, function () { corregir[campo] = true; ir("datos"); el("o_" + campo).focus(); });
  }
  function elegirTipo(t, sinFoco) {
    tipo = t;
    document.querySelectorAll(".tipos button").forEach(function (b) { b.setAttribute("aria-pressed", b.dataset.tipo === t ? "true" : "false"); });
    el("o_cedula").placeholder = AYUDA_ID[t][0];
    el("o_a_cedula").textContent = entero(AYUDA_ID[t][1]);
    if (!sinFoco) { error("cedula", ""); el("o_cedula").focus(); }
  }

  function pintarEntrega() {
    var e = estado.entrega, afinar = estado.faltan.indexOf("casa") >= 0 && !otra;
    function opcion(o) { return document.querySelector('.elige[data-opcion="' + o + '"]'); }
    opcion("guardada").hidden = !e.guardada;
    el("o_t_guardada").textContent = e.guardada;
    opcion("retiro").hidden = !e.retiro || e.como === "retiro";
    el("o_t_mapa").textContent = otra || e.guardada ? "A otra dirección" : "Marcar mi casa en el mapa";
    el("o_d_mapa").textContent = afinar && e.donde ? "Tenemos " + e.donde + ": falta el punto exacto en el mapa."
      : "Así llega exacto y ve el costo del envío.";
    el("o_volver").textContent = estado.una_sola_vez ? "Volver a mis datos" : "Volver";
  }

  function pintarPago() {
    var d = estado.datos, e = estado.entrega, p = estado.pedido, f = estado.faltan, edita = estado.edita, b = el("o_r_datos");
    var pregunta = f.indexOf("confirmar") >= 0 && !estado.pago_en_camino, soloSi = pregunta && f.length === 1;
    var c = estado.pago_en_camino ? null : estado.cambio, soloAcepta = !!c && c.por_aceptar && f.length === 1;
    b.textContent = "";
    b.appendChild(nodo("h2", "", "Sus datos"));
    b.appendChild(fila("Nombre", valorDe("nombre"), "", edita ? (d.nombre.edita ? corrige("nombre") : estaMal("nombre", "El nombre")) : null));
    b.appendChild(fila(d.cedula.tipo, valorDe("cedula"), "", edita ? (d.cedula.edita ? corrige("cedula") : estaMal("cedula", "El documento")) : null));
    b.appendChild(fila("Correo", valorDe("correo"), d.correo.solo_este_pedido ? "Solo para este pedido" : "", edita
      ? suelto("Usar otro", "Usar otro correo para este pedido", function () { otroCorreo = true; el("o_correo").value = ""; ir("datos"); el("o_correo").focus(); }) : null));
    if (d.celular.valor) b.appendChild(fila("Celular", d.celular.valor));

    el("o_vetado").hidden = !e.vetado || !edita;
    el("o_vetado_titulo").textContent = "Por ahora no enviamos a " + e.vetado;
    el("o_pregunta").hidden = !pregunta;
    el("o_p_donde").textContent = e.donde || "La dirección que nos dio";
    el("o_p_casa").textContent = e.casa ? " · " + e.casa : "";
    el("o_no").hidden = !edita;

    // El recuadro del envío: el de antes, el de ahora y el total nuevo. Si subió, lo acepta; si bajó, solo se entera.
    b = el("o_cambio"); b.hidden = !c;
    if (c) {
      b.className = c.por_aceptar ? "pregunta cambio" : "bloque cambio";
      el("o_cambio_titulo").textContent = c.por_aceptar ? "El envío a su dirección cambió el total"
        : c.sube ? "El envío a su dirección cambió" : "Su envío bajó";
      el("o_cambio_texto").textContent = c.por_aceptar ? "El envío depende de dónde queda su casa. El precio de sus productos es el mismo."
        : c.sube ? "Usted ya aceptó este total." : "Con su dirección el envío sale más barato. No tiene que hacer nada más.";
      var ls = el("o_cambio_lineas"); ls.textContent = "";
      ls.appendChild(linea("Envío antes", c.antes, "antes"));
      ls.appendChild(linea("Envío ahora", c.ahora, "ahora"));
      ls.appendChild(linea("Total nuevo" + (p.itbms ? " con ITBMS" : ""), c.total, "total"));
      el("o_aceptar").hidden = !c.por_aceptar;
      el("o_aceptar").textContent = "Acepto el total de " + c.total;
    }

    b = el("o_r_entrega"); b.textContent = "";
    b.hidden = pregunta || !!e.vetado || e.como === "nada";
    b.appendChild(nodo("h2", "", "Su entrega"));
    b.appendChild(fila(e.como === "retiro" ? "Retiro en la tienda" : e.como === "agencia" ? "Va por la agencia" : "Va para",
      [e.como === "retiro" ? "Le esperamos en la tienda" : e.donde || "Falta decirlo", e.casa].filter(Boolean).join(" · "), "",
      edita && e.como !== "agencia" ? suelto("Cambiar", "Cambiar la entrega", aOtra) : null));

    b = el("o_r_pedido"); b.textContent = "";
    b.appendChild(nodo("h2", "", "Pedido " + p.numero));
    p.lineas.forEach(function (l) { b.appendChild(linea(l.cantidad + " x " + l.nombre, l.total)); });
    if (e.precio) b.appendChild(linea("Envío", e.precio));
    // Sin tarifa para su casa no hay total todavía: se le enseña lo de sus productos y que el envío falta.
    if (e.sin_envio) b.appendChild(linea("Total sin el envío", e.sin_envio, "total"));
    else b.appendChild(linea("Total" + (p.itbms ? " con ITBMS" : ""), p.total, "total"));

    el("o_salida").hidden = !estado.aviso_de_salida || !!e.vetado || estado.pago_en_camino || estado.situacion === "caja";
    el("o_salida_texto").textContent = estado.aviso_de_salida;
    var no = el("o_no_paga"), pagar = el("o_pagar");
    no.textContent = estado.situacion === "caja" ? "Ya recibimos su comprobante y lo estamos revisando. No tiene que pagar otra vez."
      : estado.aviso_de_pago ? estado.aviso_de_pago
        : estado.situacion === "pago" ? "Ya empezó a pagar: por eso aquí no se puede cambiar nada. Si necesita cambiar algo, escríbanos."
          : f.indexOf("envio") >= 0 ? "Todavía nos falta el costo de su envío. Le escribimos por el chat y, con este mismo enlace, paga." : "";
    no.hidden = !no.textContent;
    el("o_falta_si").hidden = !soloSi;
    el("o_falta_aceptar").hidden = !soloAcepta;
    // Sin el «Sí» (o sin aceptar el total nuevo) el botón se ve apagado, para que sepa qué sigue; quien de verdad no
    // deja pagar es el servidor.
    pagar.hidden = !estado.puede_pagar && !soloSi && !soloAcepta;
    pagar.disabled = !estado.puede_pagar;
    pagar.classList.toggle("contorno", !estado.puede_pagar);
    pagar.textContent = estado.situacion === "pago" && !estado.aviso_de_pago ? "Seguir con el pago" : "Pagar " + p.total;
    el("o_hasta").hidden = !estado.puede_pagar;
    el("o_hasta").textContent = "Puede pagar con este enlace hasta " + estado.vence.replace(/\.$/, "") + ".";
  }
  // Con un pago en camino la página se pone al día sola: en cuanto entra, se cancela o Yappy cierra la orden, sale lo
  // que sigue. Cada 15 segundos (el servidor deja 60 por minuto) y hasta 10 minutos; después, al volver a mirarla.
  var reloj = 0, vueltas = 0;
  function esperarElPago() {
    clearTimeout(reloj);
    if (!estado || !estado.pago_en_camino) { vueltas = 0; return; }
    if (document.hidden || vueltas >= 40) return;
    reloj = setTimeout(function () {
      vueltas += 1;
      if (ocupado) { esperarElPago(); return; }
      pedir("estado").then(function (r) {
        var antes = estado;
        if (r.estado && !ocupado) estado = r.estado;
        if (estado.situacion !== antes.situacion || estado.pago_en_camino !== antes.pago_en_camino) ir(loQueSigue());
        esperarElPago();
      });
    }, 15000);
  }
  document.addEventListener("visibilitychange", function () { if (!document.hidden) { vueltas = 0; esperarElPago(); } });
  function linea(a, b, clase) {
    var n = nodo("div", "linea" + (clase ? " " + clase : ""));
    n.appendChild(nodo("span", "", a)); n.appendChild(nodo("span", "", b));
    return n;
  }

  var FIN = {
    no_sirve: ["Este enlace ya no sirve", "Pídanos otro por el chat."],
    vencida: ["Su cotización ya venció", "Escríbanos por el chat y se la ponemos al día."],
    pagada: ["¡Su pedido ya está pagado!", "Gracias por su compra. Si necesita algo, escríbanos por el chat."],
  };
  function loQueSigue() {
    var f = estado.faltan;
    // Con un pago a medio abrir solo se completan sus datos: la entrega cambiaría el total.
    if (!estado.edita) return estado.completa ? "datos" : "pago";
    if (["nombre", "cedula", "correo"].some(function (c) { return f.indexOf(c) >= 0; })) return "datos";
    if (["entrega", "casa"].some(function (c) { return f.indexOf(c) >= 0; })) return "entrega";
    return "pago";
  }
  function ir(paso) {
    el("o_compra_espera").hidden = true;
    if (paso !== "entrega") otra = false;
    if (!estado || FIN[estado.situacion]) {
      var fin = FIN[estado ? estado.situacion : "no_sirve"];
      el("o_compra_todo").hidden = true;
      el("o_compra_fin_titulo").textContent = fin[0]; el("o_compra_fin_texto").textContent = fin[1];
      el("o_compra_fin").hidden = false;
      olvidar();
      return;
    }
    el("o_compra_todo").hidden = false;
    // Los pasos y «una sola vez» solo si le faltaba algo: a quien ya tenía todo se le pregunta la dirección y ya.
    if (estado.una_sola_vez) recordar("pasos", true);
    el("o_compra_pasos").hidden = !escrito().pasos;
    document.querySelectorAll("[data-una-vez]").forEach(function (n) { n.hidden = !estado.una_sola_vez; });
    var orden = ["datos", "entrega", "pago"];
    orden.forEach(function (p) {
      el("o_paso_" + p).hidden = p !== paso;
      var li = document.querySelector('.pasos li[data-paso="' + p + '"]');
      li.className = p === paso ? "va" : orden.indexOf(p) < orden.indexOf(paso) ? "hecho" : "";
      if (p === paso) li.setAttribute("aria-current", "step"); else li.removeAttribute("aria-current");
    });
    ({ datos: pintarDatos, entrega: pintarEntrega, pago: pintarPago })[paso]();
    window.scrollTo(0, 0);
    esperarElPago();
  }

  // --- Los botones ---------------------------------------------------------------------------------------------------
  document.querySelectorAll(".tipos button").forEach(function (b) { b.addEventListener("click", function () { elegirTipo(b.dataset.tipo); }); });
  ["nombre", "cedula", "correo"].forEach(function (c) {
    el("o_" + c).addEventListener("input", function () { error(c, ""); if (c === "correo") { seguro = ""; el("o_sugerido").hidden = true; el("o_seguro").hidden = true; } });
  });
  el("o_sugerido").addEventListener("click", function () {
    el("o_correo").value = el("o_sugerido").dataset.correo; error("correo", ""); el("o_sugerido").hidden = true; el("o_seguro").hidden = true; guardar();
  });
  el("o_seguro").addEventListener("click", function () { seguro = el("o_correo").value.trim().toLowerCase(); guardar(); });
  function guardar() {
    var cuerpo = { version: estado.version, tipo: tipo, correo_seguro: seguro }, mandados = {};
    ["nombre", "cedula", "correo"].forEach(function (c) { if (!el("o_c_" + c).hidden) mandados[c] = cuerpo[c] = el("o_" + c).value.trim(); });
    hacer("datos", cuerpo, el("o_seguir"), "Guardando…").then(function (r) {
      if (!r || !r.estado) return;
      var errores = r.errores || {}, primero = null;
      Object.keys(mandados).forEach(function (c) {
        if (r.cerrado || (!r.ok && r.aviso)) return;
        if (!errores[c] && mandados[c]) { recordar(c, mandados[c]); delete corregir[c]; if (c === "correo") otroCorreo = false; }
      });
      if (r.ok) { otroCorreo = false; corregir = {}; ir(loQueSigue()); return; }
      if (r.cerrado) { ir("pago"); return; }
      pintarDatos();
      ["nombre", "cedula", "correo"].forEach(function (c) {
        var e = errores[c];
        error(c, e ? e.mensaje : "");
        if (e && !primero && !el("o_c_" + c).hidden) primero = el("o_" + c);
      });
      var s = errores.correo || {};
      el("o_sugerido").hidden = !s.sugerencia; el("o_seguro").hidden = !s.seguro;
      if (s.sugerencia) { el("o_sugerido").textContent = "Usar " + s.sugerencia; el("o_sugerido").dataset.correo = s.sugerencia; }
      if (primero) primero.focus();
    });
  }
  el("o_paso_datos").addEventListener("submit", function (ev) { ev.preventDefault(); guardar(); });
  function entregar(opcion, boton) {
    error("entrega", "");
    hacer("entrega", { version: estado.version, opcion: opcion, otra: otra }, boton).then(function (r) {
      if (!r) return;
      if (r.ir) { window.location.assign(r.ir); return; }
      if (r.errores && r.errores.entrega) { ir("entrega"); error("entrega", r.errores.entrega.mensaje); return; }
      if (r.ok) ir(loQueSigue()); else if (r.estado) ir(r.cerrado ? "pago" : "entrega");
      if (r.aviso) avisar(r.aviso);
    });
  }
  // «No, a otra»: con una sola opción posible (el mapa) va directo; si no, escoge.
  function aOtra(boton) {
    otra = true;
    if (estado.entrega.guardada || (estado.entrega.retiro && estado.entrega.como !== "retiro")) ir("entrega");
    else entregar("mapa", boton);
  }
  document.querySelectorAll(".elige").forEach(function (b) {
    b.addEventListener("click", function () { entregar(b.dataset.opcion, b); });
  });
  el("o_volver").addEventListener("click", function () { ir(estado.una_sola_vez ? "datos" : "pago"); });
  el("o_no").addEventListener("click", function () { aOtra(el("o_no")); });
  el("o_vetado_otra").addEventListener("click", function () { aOtra(el("o_vetado_otra")); });
  el("o_si").addEventListener("click", function () {
    hacer("confirmar", { casa: estado.entrega.huella }, el("o_si"), "Un momento…").then(function (r) {
      if (!r || !r.estado) return;
      ir(loQueSigue());
      if (r.aviso) avisar(r.aviso);
      else if (r.ok && estado.puede_pagar) el("o_pagar").scrollIntoView({ block: "nearest" });
    });
  });
  el("o_aceptar").addEventListener("click", function () {
    hacer("aceptar", { huella: estado.huella }, el("o_aceptar"), "Un momento…").then(function (r) {
      if (!r || !r.estado) return;
      ir(loQueSigue());
      if (r.aviso) avisar(r.aviso);
      else if (r.ok && estado.puede_pagar) el("o_pagar").scrollIntoView({ block: "nearest" });
    });
  });
  function pagar() {
    return hacer("pagar", { huella: estado.huella }, el("o_pagar"), "Abriendo el pago…").then(function (r) {
      if (!r) return;
      if (r.ir) { window.location.assign(r.ir); return; }
      if (r.estado) ir(loQueSigue());
      if (r.aviso) avisar(r.aviso);
    });
  }
  el("o_pagar").addEventListener("click", pagar);

  function abrir() {
    pedir("estado").then(function (r) {
      if (!r.estado) { el("o_compra_espera").textContent = r.aviso || "No abrió. Vuelva a cargar la página."; return; }
      estado = r.estado;
      ir(loQueSigue());
    });
  }
  // Volver con «atrás» desde el mapa o el pago: el navegador enseña la página vieja; se vuelve a pedir.
  window.addEventListener("pageshow", function (ev) { if (ev.persisted) abrir(); });
  abrir();
})();
