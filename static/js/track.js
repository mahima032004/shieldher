/* The contact's live status page. Read only, refreshes every 5 seconds. */
(function () {
  "use strict";

  var P = window.ShieldHer;
  var $ = P.$;
  var cfg = P.config();
  var map = null, here = null, line = null;
  var lastLoad = 0;

  function render(s) {
    var name = s.traveller_name;
    var title, sub, cls;
    if (s.status === "active") {
      cls = "s-active";
      title = name + " is on the way to " + s.dest_label;
      sub = "Travelling " + s.mode_label + ". Expected by " + s.eta_clock + ".";
    } else if (s.status === "checking") {
      cls = "s-checking";
      title = "Checking on " + name;
      sub = (s.checkin_reason || "Something looked unusual") + ". " + name + " has been asked if everything is okay.";
    } else if (s.status === "alert") {
      cls = "s-alert";
      if (s.alert_reason === "no_response") {
        title = name + " did not answer a safety check";
        sub = "Alert raised at " + s.alert_clock + ".";
      } else if (s.alert_reason === "offline") {
        title = name + "'s phone stopped responding";
        sub = "Last heard from at " + s.last_seen_clock + ". Alert raised at " + s.alert_clock + ".";
      } else {
        title = name + " asked for help";
        sub = "Pressed I need help at " + s.alert_clock + ".";
      }
    } else if (s.status === "arrived") {
      cls = "s-active";
      title = name + " reached " + s.dest_label;
      sub = "Location sharing has stopped.";
    } else {
      cls = "s-closed";
      title = name + " stopped sharing the trip";
      sub = "Location sharing has stopped.";
    }
    $("t-status").className = "status " + cls;
    P.setText($("t-title"), title);
    P.setText($("t-sub"), sub);
    document.title = title;

    P.show($("t-alert"), s.status === "alert");
    if (s.last) $("t-maps").href = P.mapsLink(s.last[0], s.last[1]);

    P.setText($("t-dest"), s.dest_label);
    P.setText($("t-eta"), s.eta_clock);
    P.setText($("t-fix"), s.last_fix_clock || "Not shared yet");
    P.setText($("t-start"), s.started_clock);
    P.renderTimeline($("t-timeline"), s.events || []);

    var c = P.colors;
    if (!map) {
      map = P.makeMap("t-map", s.last || s.dest, 15);
      line = L.polyline([], { color: c.ink, weight: 5, opacity: 0.85 }).addTo(map);
      P.startMarker(s.origin).addTo(map);
      P.destMarker(s.dest).addTo(map).bindTooltip(s.dest_label);
      here = P.hereMarker(s.last || s.origin).addTo(map).bindTooltip(name);
      map.fitBounds(L.latLngBounds([s.origin, s.dest].concat(s.path || [])).pad(0.25));
    }
    line.setLatLngs(s.path || []);
    if (s.last) here.setLatLng(s.last);
    here.setStyle({ fillColor: s.status === "alert" ? c.red : s.status === "checking" ? c.yellow : c.green });
  }

  function load() {
    P.request("GET", "/api/track/" + encodeURIComponent(cfg.token)).then(function (s) {
      lastLoad = Date.now();
      P.show($("t-error"), false);
      render(s);
    }).catch(function (err) {
      var el = $("t-error");
      P.setText(el, err.status === 404
        ? "This trip link has expired."
        : "Can't refresh right now. Showing the last update from " + (lastLoad ? P.clock(lastLoad) : "earlier") + ".");
      P.show(el, true);
    });
  }

  load();
  setInterval(load, 5000);
})();
