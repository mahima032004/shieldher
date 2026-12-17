/* Shared helpers. No framework, no build step. */
(function () {
  "use strict";

  var P = (window.ShieldHer = {});

  P.$ = function (id) { return document.getElementById(id); };

  P.config = function () {
    var node = document.getElementById("cfg");
    try { return node ? JSON.parse(node.textContent) : {}; } catch (e) { return {}; }
  };

  P.setText = function (el, text) { if (el) el.textContent = text == null ? "" : String(text); };

  P.show = function (el, on) { if (el) el.hidden = !on; };

  /* fetch with a timeout. Rejects with err.offline = true when the
     network is the problem, so callers can tell it apart from a 4xx. */
  P.request = function (method, url, body, headers, timeoutMs) {
    var ctrl = "AbortController" in window ? new AbortController() : null;
    var timer = ctrl ? setTimeout(function () { ctrl.abort(); }, timeoutMs || 8000) : null;
    var opts = { method: method, headers: Object.assign({ "Accept": "application/json" }, headers || {}), cache: "no-store" };
    if (body !== undefined) {
      opts.headers["Content-Type"] = "application/json";
      opts.body = JSON.stringify(body);
    }
    if (ctrl) opts.signal = ctrl.signal;
    return fetch(url, opts).then(function (res) {
      if (timer) clearTimeout(timer);
      return res.text().then(function (txt) {
        var data = null;
        try { data = txt ? JSON.parse(txt) : null; } catch (e) { data = null; }
        if (!res.ok) {
          var err = new Error((data && data.error) || "The server answered with an error (" + res.status + ").");
          err.status = res.status;
          throw err;
        }
        return data;
      });
    }, function (e) {
      if (timer) clearTimeout(timer);
      var err = new Error("No connection to the server.");
      err.offline = true;
      throw err;
    });
  };

  /* 10:42 pm style clock from a JS timestamp in ms */
  P.clock = function (ms) {
    var d = new Date(ms);
    var h = d.getHours();
    var m = d.getMinutes();
    return (h % 12 || 12) + ":" + (m < 10 ? "0" : "") + m + " " + (h < 12 ? "am" : "pm");
  };

  P.ago = function (ms) {
    var s = Math.max(0, Math.round((Date.now() - ms) / 1000));
    if (s < 5) return "just now";
    if (s < 60) return s + " seconds ago";
    var m = Math.round(s / 60);
    return m + (m === 1 ? " minute ago" : " minutes ago");
  };

  P.mapsLink = function (lat, lng) {
    return "https://maps.google.com/?q=" + lat.toFixed(5) + "," + lng.toFixed(5);
  };

  /* Leaflet map with OpenStreetMap tiles */
  P.makeMap = function (el, center, zoom) {
    var map = L.map(el, { zoomControl: true, attributionControl: true }).setView(center, zoom);
    L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
      maxZoom: 19,
      attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors'
    }).addTo(map);
    return map;
  };

  P.colors = {
    ink: "#2A1B2B", green: "#1C7A4B", yellow: "#FFC83D", red: "#C4352C", paper: "#FFFAFB", brand: "#6E1E52"
  };

  P.destMarker = function (latlng) {
    return L.circleMarker(latlng, { radius: 10, color: P.colors.ink, weight: 4, fillColor: P.colors.yellow, fillOpacity: 1 });
  };
  P.startMarker = function (latlng) {
    return L.circleMarker(latlng, { radius: 7, color: P.colors.ink, weight: 3, fillColor: "#ffffff", fillOpacity: 1 });
  };
  P.hereMarker = function (latlng) {
    return L.circleMarker(latlng, { radius: 9, color: "#ffffff", weight: 3, fillColor: P.colors.green, fillOpacity: 1 });
  };

  P.renderTimeline = function (ol, events) {
    if (!ol) return;
    ol.textContent = "";
    events.slice().reverse().forEach(function (e) {
      var li = document.createElement("li");
      li.className = "k-" + e.kind;
      var t = document.createElement("time");
      t.dateTime = new Date(e.ts * 1000).toISOString();
      t.textContent = e.clock;
      var span = document.createElement("span");
      span.textContent = e.text;
      li.appendChild(t);
      li.appendChild(span);
      ol.appendChild(li);
    });
  };
})();
