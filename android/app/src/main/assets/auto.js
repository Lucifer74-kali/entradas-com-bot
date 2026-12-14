// EntradasCom · automático de las páginas de evento de www.entradas.com.
// Lo usan la app Android y la de Windows: se ejecuta cada ~300 ms en la página y devuelve en qué paso está.
// Pasos: rechaza las cookies no necesarias y se para en la ELECCIÓN DE ENTRADAS del evento (categorías y cantidad,
// o plano de butacas). La categoría, la cantidad y el pago los eliges tú.
//   · Si la venta aún no ha abierto, la página dice «La venta para … empieza el 17/12/2026 a las 12:00»: la app
//     espera SIN recargar y, al llegar esa hora, recarga (como mucho una vez cada 5 s) hasta que salen las entradas.
//   · Si hay sala de espera o cola, espera sin recargar (si se recarga, se pierde el turno).
//   · Si está agotado, la app recarga cada 15 s por si se liberan entradas.
//   · Otras páginas (ficha del artista, otra web): la abre y te deja seguir a ti.
// Respuestas: cargando · espera|<fecha> · agotado · sinventa · listo · externo
(function (cfg) {
  var R = window.ENTRADAS || {};
  function visible(el) { return !!(el && (el.offsetWidth || el.offsetHeight || el.getClientRects().length)); }
  function txt(el) { return ((el && (el.innerText || el.textContent)) || "").replace(/\s+/g, " ").trim(); }
  function listo(n) {
    if (!window.__ecListo) {
      window.__ecListo = true;
      if (R.listo) R.listo(n);
    }
    return "listo";
  }
  function guardar(k, v) { try { sessionStorage.setItem(k, String(v)); } catch (e) { } }
  function leer(k) { try { return sessionStorage.getItem(k); } catch (e) { return null; } }
  // Recarga como mucho una vez cada «ms» (el contador sobrevive a la recarga gracias a sessionStorage).
  function recargarCada(ms) {
    var ultima = parseInt(leer("__ecRecarga") || "0", 10);
    if (Date.now() - ultima >= ms) { guardar("__ecRecarga", Date.now()); location.reload(); }
    return "cargando";
  }
  // Hora de Madrid -> milisegundos (la web da las horas en CET/CEST).
  function horaMadrid(a, mes, d, h, mi) {
    var guess = Date.UTC(a, mes - 1, d, h, mi);
    try {
      var p = {};
      new Intl.DateTimeFormat("en-GB", { timeZone: "Europe/Madrid", hourCycle: "h23", year: "numeric", month: "2-digit",
        day: "2-digit", hour: "2-digit", minute: "2-digit" }).formatToParts(new Date(guess))
        .forEach(function (x) { p[x.type] = x.value; });
      var comoMadrid = Date.UTC(+p.year, +p.month - 1, +p.day, +p.hour, +p.minute);
      return guess - (comoMadrid - guess);
    } catch (e) { return new Date(a, mes - 1, d, h, mi).getTime(); }
  }
  if (!window.__ecT0) window.__ecT0 = Date.now();

  if (document.readyState === "loading") return "cargando";

  // Cookies: solo las necesarias.
  var botones = document.querySelectorAll("button, a[role=button], a.btn");
  for (var b = 0; b < botones.length; b++) {
    if (visible(botones[b]) && /^(Rechazar( todas| todo| cookies)?|Denegar|Solo (las )?necesarias|Reject all|Deny)$/i.test(txt(botones[b]))) {
      try { botones[b].click(); } catch (e) { }
      break;
    }
  }

  var host = location.hostname;
  if (/queue|queue-it\.net$|waitingroom/i.test(host)) return "cargando";

  if (/(^|\.)entradas\.com$/.test(host) && /\/event\//.test(location.pathname)) {
    var main = document.querySelector("main") || document.body;
    var t = txt(main).slice(0, 8000);

    // 1) Venta abierta: selector de entradas (categorías con «+») o plano de butacas.
    var selector = document.querySelector("[data-qa=seatSelectWrapper]");
    var categorias = document.querySelectorAll("[data-qa=price-category]");
    var mas = [].filter.call(document.querySelectorAll("[data-qa=more-tickets]"), function (x) {
      return visible(x) && !x.disabled && x.getAttribute("aria-disabled") !== "true" && !/\bdisabled\b/.test(x.className);
    });
    var plano = document.querySelector("[data-qa=seatmapTab], [data-qa=ticketsSeatmapTab-radio]");
    if ((selector && visible(selector)) || categorias.length || (plano && visible(plano))) {
      if (mas.length || (plano && visible(plano)) || !document.querySelectorAll("[data-qa=more-tickets]").length) {
        if (!window.__ecScroll) {
          window.__ecScroll = true;
          try { (selector || categorias[0] || plano).scrollIntoView({ block: "start" }); } catch (e) { }
        }
        return listo(Math.max(1, mas.length));
      }
      return "agotado";   // hay categorías pero ninguna deja añadir entradas
    }

    // 2) Venta aún cerrada: «La venta para … empieza el 17/12/2026 a las 12:00 (CET/CEST)»
    var cuenta = document.querySelector(".js-countdown");
    var m = /empieza el (\d{1,2})\/(\d{1,2})\/(\d{4}) a las (\d{1,2}):(\d{2})/.exec(cuenta ? txt(cuenta) : t);
    if (m) {
      var venta = horaMadrid(+m[3], +m[2], +m[1], +m[4], +m[5]);
      if (Date.now() < venta - 1500) {
        var f = ("0" + m[1]).slice(-2) + "/" + ("0" + m[2]).slice(-2) + " a las " + ("0" + m[4]).slice(-2) + ":" + m[5];
        return "espera|" + f + "|" + Math.max(0, Math.round((venta - Date.now()) / 1000));
      }
      return recargarCada(5000);   // ya es la hora: recarga hasta que salgan las entradas
    }

    // 3) Sala de espera / cola: no se toca nada.
    if (/sala de espera|cola virtual|est[aá]s en la cola|tu turno|waiting room/i.test(t)) return "cargando";

    // 4) Agotado o sin entradas a la venta ahora mismo.
    if (/agotad|no hay entradas disponibles|sold out|entradas no disponibles/i.test(t)) return "agotado";

    if (Date.now() - window.__ecT0 < 10000) return "cargando";
    return "sinventa";
  }

  // Ficha del artista, del recinto u otra web: sigue tú.
  if (!window.__ecListo) { window.__ecListo = true; if (R.listo) R.listo(-1); }
  return "externo";
})
