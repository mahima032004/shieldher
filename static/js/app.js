/* The trip page: set up a trip, then run it until she reaches. */
(function () {
  "use strict";

  var P = window.ShieldHer;
  var $ = P.$;
  var cfg = P.config();
  var APP = cfg.appName || "ShieldHer";
  var DEMO = !!cfg.demo;
  var STORE_KEY = "shieldher.trip";
  var OPEN = { active: 1, checking: 1, alert: 1 };

  /* ------------------------------------------------------------ storage */

  function loadTrip() {
    try { return JSON.parse(localStorage.getItem(STORE_KEY) || "null"); } catch (e) { return null; }
  }
  function saveTrip(v) {
    try { localStorage.setItem(STORE_KEY, JSON.stringify(v)); } catch (e) { /* private mode */ }
  }
  function clearTrip() {
    try { localStorage.removeItem(STORE_KEY); } catch (e) { /* ignore */ }
  }

  function formError(msg) {
    var el = $("form-error");
    P.setText(el, msg || "");
    P.show(el, !!msg);
  }

  function modeValue() {
    var r = document.querySelector('input[name="mode"]:checked');
    return r ? r.value : "auto";
  }

  /* ------------------------------------------------------------ setup */

  var setup = { origin: null, originAcc: null, dest: null, etaTouched: false, map: null, oMarker: null, dMarker: null };

  function setPlace(id, text, isSet) {
    var p = $(id);
    if (!p) return;
    P.setText(p.querySelector("span"), text);
    p.classList.toggle("is-set", !!isSet);
  }

  function fitSetup() {
    if (setup.origin && setup.dest) {
      setup.map.fitBounds(L.latLngBounds([setup.origin, setup.dest]).pad(0.3));
    } else if (setup.dest) {
      setup.map.setView(setup.dest, 15);
    }
  }

  function setOrigin(latlng, acc, label) {
    setup.origin = latlng;
    setup.originAcc = acc;
    if (setup.oMarker) setup.oMarker.setLatLng(latlng);
    else setup.oMarker = P.startMarker(latlng).addTo(setup.map);
    var extra = acc ? " (accurate to about " + Math.round(acc) + " m)" : "";
    setPlace("origin-status", "Start: " + label + extra, true);
    estimate();
  }

  function setDest(latlng, label) {
    setup.dest = latlng;
    if (setup.dMarker) setup.dMarker.setLatLng(latlng);
    else setup.dMarker = P.destMarker(latlng).addTo(setup.map);
    var nameBox = $("dest_label");
    if (label && !nameBox.value.trim()) nameBox.value = label;
    setPlace("dest-status", "Destination: " + (label || "pin dropped on the map"), true);
    estimate();
  }

  function locate() {
    var btn = $("locate-btn");
    if (!("geolocation" in navigator)) {
      formError("This browser can't share your location. Open this page in Chrome or Safari on your phone.");
      return;
    }
    formError(null);
    btn.disabled = true;
    setPlace("origin-status", "Start: finding your location...", false);
    navigator.geolocation.getCurrentPosition(function (pos) {
      btn.disabled = false;
      setOrigin([pos.coords.latitude, pos.coords.longitude], pos.coords.accuracy, "your current location");
      if (setup.dest) fitSetup(); else setup.map.setView(setup.origin, 15);
    }, function (err) {
      btn.disabled = false;
      setPlace("origin-status", "Start: not set yet", false);
      formError(err.code === 1
        ? "Location is blocked for this site. Allow location in your browser's site settings, then tap the button again."
        : "Couldn't get your location. Step outside or near a window and try again.");
    }, { enableHighAccuracy: true, timeout: 15000, maximumAge: 10000 });
  }

  function mutedItem(list, text) {
    var li = document.createElement("li");
    li.className = "muted";
    li.textContent = text;
    list.appendChild(li);
  }

  function search() {
    var q = $("dest_label").value.trim();
    var list = $("results");
    if (q.length < 3) {
      formError("Type at least 3 letters of the place, then press Find.");
      return;
    }
    formError(null);
    list.textContent = "";
    list.hidden = false;
    mutedItem(list, "Searching...");
    var url = "https://nominatim.openstreetmap.org/search?format=jsonv2&limit=5&countrycodes=in&accept-language=en&q=" +
      encodeURIComponent(q);
    if (setup.origin) {
      var o = setup.origin;
      url += "&viewbox=" + [o[1] - 0.4, o[0] + 0.4, o[1] + 0.4, o[0] - 0.4].join(",");
    }
    fetch(url, { headers: { "Accept": "application/json" } }).then(function (r) {
      if (!r.ok) throw new Error("search failed");
      return r.json();
    }).then(function (rows) {
      list.textContent = "";
      if (!rows || !rows.length) {
        mutedItem(list, "No places found. Try a nearby landmark, or tap the map.");
        return;
      }
      rows.forEach(function (row) {
        var li = document.createElement("li");
        var b = document.createElement("button");
        b.type = "button";
        b.textContent = row.display_name;
        b.addEventListener("click", function () {
          var short = (row.name || row.display_name.split(",")[0] || "").slice(0, 80);
          $("dest_label").value = short;
          setDest([parseFloat(row.lat), parseFloat(row.lon)], short);
          list.hidden = true;
          fitSetup();
        });
        li.appendChild(b);
        list.appendChild(li);
      });
    }).catch(function () {
      list.textContent = "";
      mutedItem(list, "Place search isn't available right now. Tap the map to set the destination.");
    });
  }

  function estimate() {
    if (!setup.origin || !setup.dest) return;
    var mode = modeValue();
    var qs = "?olat=" + setup.origin[0] + "&olng=" + setup.origin[1] +
      "&dlat=" + setup.dest[0] + "&dlng=" + setup.dest[1] + "&mode=" + mode;
    P.request("GET", "/api/estimate" + qs).then(function (r) {
      var km = (r.distance_m / 1000).toFixed(1);
      if (!setup.etaTouched) $("expected_min").value = r.expected_min;
      var label = document.querySelector('input[name="mode"]:checked + span');
      P.setText($("eta-hint"), "Our estimate: about " + r.expected_min + " min for " + km +
        " km in a straight line, " + (label ? label.textContent.toLowerCase() : mode) +
        ". Change it if you know your route better.");
    }).catch(function () { /* the server will estimate on start */ });
  }

  function onStart(e) {
    e.preventDefault();
    formError(null);
    var form = $("setup-form");
    var data = {
      traveller_name: $("traveller_name").value,
      contact_name: $("contact_name").value,
      contact_phone: $("contact_phone").value,
      dest_label: $("dest_label").value,
      mode: modeValue(),
      expected_min: $("expected_min").value,
      demo: DEMO
    };
    form.querySelectorAll("[aria-invalid]").forEach(function (el) { el.removeAttribute("aria-invalid"); });
    var missing = [
      ["traveller_name", "Enter your name."],
      ["contact_name", "Enter the name of the person who should know."],
      ["contact_phone", "Enter their mobile number."]
    ];
    for (var i = 0; i < missing.length; i++) {
      if (!data[missing[i][0]].trim()) {
        $(missing[i][0]).setAttribute("aria-invalid", "true");
        $(missing[i][0]).focus();
        formError(missing[i][1]);
        return;
      }
    }
    if (!setup.origin) {
      formError("Set your starting point: tap Use my current location as the start.");
      return;
    }
    if (!setup.dest) {
      formError("Set your destination: search for it, or tap the map.");
      return;
    }
    if (!data.dest_label.trim()) {
      $("dest_label").setAttribute("aria-invalid", "true");
      formError("Give your destination a name, so your contact knows where you're going.");
      return;
    }
    data.origin_lat = setup.origin[0];
    data.origin_lng = setup.origin[1];
    data.dest_lat = setup.dest[0];
    data.dest_lng = setup.dest[1];

    var btn = $("start-btn");
    btn.disabled = true;
    P.setText(btn, "Starting...");
    prepareAudio();
    P.request("POST", "/api/journeys", data).then(function (res) {
      saveTrip({ id: res.id, key: res.owner_key, demo: DEMO });
      live.id = res.id;
      live.key = res.owner_key;
      enterLive(res.state, true);
    }).catch(function (err) {
      btn.disabled = false;
      P.setText(btn, "Start trip");
      formError(err.offline ? "No internet connection. Connect and try again." : err.message);
    });
  }

  function initSetup() {
    $("setup").hidden = false;
    var center = DEMO ? cfg.demoTrip.origin : [22.6, 79.0];
    setup.map = P.makeMap("setup-map", center, DEMO ? 14 : 4);
    setup.map.on("click", function (e) {
      setDest([e.latlng.lat, e.latlng.lng], null);
      if (!setup.origin) setup.map.panTo(e.latlng);
    });
    if (DEMO) {
      var t = cfg.demoTrip;
      $("traveller_name").value = t.traveller_name;
      $("contact_name").value = t.contact_name;
      $("dest_label").value = t.dest_label;
      setOrigin(t.origin, null, t.origin_label);
      setDest(t.dest, t.dest_label);
      fitSetup();
    }
    var locBtn = $("locate-btn");
    if (locBtn) locBtn.addEventListener("click", locate);
    $("find-btn").addEventListener("click", search);
    $("dest_label").addEventListener("keydown", function (e) {
      if (e.key === "Enter") { e.preventDefault(); search(); }
    });
    document.querySelectorAll('input[name="mode"]').forEach(function (r) {
      r.addEventListener("change", estimate);
    });
    $("expected_min").addEventListener("input", function () { setup.etaTouched = true; });
    $("setup-form").addEventListener("submit", onStart);
    if (DEMO) $("contact_phone").focus();
  }

  /* ------------------------------------------------------------ live trip */

  var live = {
    id: null, key: null, state: null, offset: 0,
    lastOkAt: 0, lastPingAt: 0, fails: 0, offline: false, simOffline: false,
    pendingSafe: false, inflight: false, latestFix: null, watchId: null,
    wake: null, audio: null, pingTimer: null, uiTimer: null,
    map: null, destM: null, startM: null, hereM: null, pathLine: null
  };
  var sim = { p: 0, dir: 1, moving: true, autoStop: 0.55, autoStopped: false };

  function isOpen() { return !!(live.state && OPEN[live.state.status]); }
  function contactName() { return live.state ? live.state.contact_name : "your contact"; }
  function localMs(serverTs) { return serverTs * 1000 - live.offset; }

  function call(method, suffix, body) {
    if (live.simOffline) {
      var err = new Error("No connection to the server.");
      err.offline = true;
      noteFailure(true);
      return Promise.reject(err);
    }
    return P.request(method, "/api/journeys/" + live.id + suffix, body, { "X-Owner-Key": live.key })
      .then(function (data) { noteSuccess(); return data; }, function (err) {
        if (err.offline) noteFailure(false);
        else if (err.status === 403 || err.status === 404) tripLost();
        throw err;
      });
  }

  function noteSuccess() {
    live.fails = 0;
    live.lastOkAt = Date.now();
    setOffline(false);
    if (live.pendingSafe) {
      live.pendingSafe = false;
      sendSafe();
    }
  }

  function noteFailure(force) {
    live.fails += 1;
    if (force || live.fails >= 2 || !navigator.onLine) setOffline(true);
  }

  function setOffline(on) {
    if (live.offline === on) return;
    live.offline = on;
    renderOffline();
    renderFacts();
  }

  function tripLost() {
    clearTrip();
    stopLoops();
    P.setText($("live-title"), "This trip is no longer available");
    P.setText($("live-sub"), "It may have been deleted. Start a new trip if you're still travelling.");
    P.show($("live-actions"), false);
    P.show($("closed-actions"), true);
  }

  function ping() {
    if (live.inflight || !isOpen()) return;
    live.inflight = true;
    var fix = null;
    if (DEMO) fix = simStep();
    else if (live.latestFix && live.latestFix.fresh) fix = live.latestFix;
    var body = fix ? { lat: fix.lat, lng: fix.lng, acc: fix.acc } : {};
    if (fix) fix.fresh = false;
    live.lastPingAt = Date.now();
    call("POST", "/ping", body).then(apply).catch(function () { /* shown via offline banner */ })
      .then(function () { live.inflight = false; });
  }

  /* -------- demo simulator: drives along the straight line */

  function simStep() {
    var s = live.state;
    var o = s.origin, d = s.dest;
    if (sim.moving) {
      sim.p += 0.025 * sim.dir;
      if (!sim.autoStopped && sim.dir > 0 && sim.p >= sim.autoStop) {
        sim.p = sim.autoStop;
        sim.moving = false;
        sim.autoStopped = true;
        demoHint("The auto has stopped. " + APP + " will notice in about 20 seconds.");
        renderDemoButtons();
      }
      if (sim.p >= 1) { sim.p = 1; sim.moving = false; }
      if (sim.p < -0.6) { sim.p = -0.6; sim.moving = false; }
    }
    var wobble = sim.moving ? (Math.random() - 0.5) * 0.00008 : 0;
    return {
      lat: o[0] + (d[0] - o[0]) * sim.p + wobble,
      lng: o[1] + (d[1] - o[1]) * sim.p + wobble,
      acc: 8
    };
  }

  function simResume(s) {
    if (!s.last) return;
    var o = s.origin, d = s.dest;
    var vx = d[0] - o[0], vy = d[1] - o[1];
    var len2 = vx * vx + vy * vy;
    if (!len2) return;
    sim.p = ((s.last[0] - o[0]) * vx + (s.last[1] - o[1]) * vy) / len2;
    if (sim.p >= sim.autoStop - 0.01) { sim.autoStopped = true; sim.moving = false; }
  }

  function demoHint(text) { P.setText($("demo-hint"), text); }

  function renderDemoButtons() {
    if (!DEMO || !$("d-move")) return;
    P.setText($("d-move"), sim.moving ? "Stop the auto" : "Start driving again");
    P.setText($("d-wrong"), sim.dir < 0 ? "Turn back towards " + live.state.dest_label : "Drive the wrong way");
    var net = $("d-net");
    net.setAttribute("aria-pressed", live.simOffline ? "true" : "false");
    P.setText(net, live.simOffline ? "Bring this page's internet back" : "Cut this page's internet");
    var dnet = $("d-net-dlg");
    if (dnet) P.setText(dnet, live.simOffline ? "Demo: bring this page's internet back" : "Demo: cut this page's internet");
  }

  function initDemoControls() {
    if (!DEMO || !$("d-move")) return;
    $("d-move").addEventListener("click", function () {
      sim.moving = !sim.moving;
      sim.autoStopped = true;
      demoHint(sim.moving ? "The auto is moving." : "The auto has stopped. " + APP + " will notice in about 20 seconds.");
      renderDemoButtons();
    });
    $("d-wrong").addEventListener("click", function () {
      sim.dir = sim.dir > 0 ? -1 : 1;
      sim.moving = true;
      sim.autoStopped = true;
      demoHint(sim.dir < 0 ? "Driving away from " + live.state.dest_label + "." : "Driving towards " + live.state.dest_label + ".");
      renderDemoButtons();
    });
    $("d-net").addEventListener("click", toggleNet);
    if ($("d-net-dlg")) $("d-net-dlg").addEventListener("click", toggleNet);
  }

  function toggleNet() {
    live.simOffline = !live.simOffline;
    if (live.simOffline) {
      setOffline(true);
      demoHint("This page can't reach the server now. Watch the contact's screen: the server still sends the SMS.");
    } else {
      live.fails = 0;
      demoHint("Internet is back.");
      ping();
    }
    renderDemoButtons();
  }

  /* -------- real location */

  function startWatch() {
    if (DEMO || !("geolocation" in navigator) || live.watchId !== null) return;
    live.watchId = navigator.geolocation.watchPosition(function (pos) {
      live.latestFix = {
        lat: pos.coords.latitude, lng: pos.coords.longitude, acc: pos.coords.accuracy, fresh: true
      };
      if (Date.now() - live.lastPingAt > 5000) ping();
    }, function (err) {
      if (err.code === 1) {
        P.setText($("live-sub"), "Location permission was turned off, so " + APP +
          " can't see you move. Turn it back on in your browser's site settings.");
      }
    }, { enableHighAccuracy: true, maximumAge: 5000, timeout: 30000 });
  }

  /* -------- keep the screen awake and get attention */

  function requestWake() {
    if (!("wakeLock" in navigator) || document.visibilityState !== "visible" || !isOpen()) return;
    navigator.wakeLock.request("screen").then(function (lock) { live.wake = lock; }).catch(function () { /* not allowed */ });
  }

  function prepareAudio() {
    try {
      var AC = window.AudioContext || window.webkitAudioContext;
      if (AC && !live.audio) live.audio = new AC();
    } catch (e) { live.audio = null; }
  }

  function getAttention() {
    var ctx = live.audio;
    if (ctx) {
      try {
        if (ctx.state === "suspended") ctx.resume();
        [0, 0.35, 0.7].forEach(function (t) {
          var osc = ctx.createOscillator();
          var gain = ctx.createGain();
          var at = ctx.currentTime + t;
          osc.type = "square";
          osc.frequency.value = 880;
          gain.gain.setValueAtTime(0.0001, at);
          gain.gain.exponentialRampToValueAtTime(0.2, at + 0.02);
          gain.gain.exponentialRampToValueAtTime(0.0001, at + 0.25);
          osc.connect(gain);
          gain.connect(ctx.destination);
          osc.start(at);
          osc.stop(at + 0.3);
        });
      } catch (e) { /* sound is best effort */ }
    }
    if (navigator.vibrate) {
      try { navigator.vibrate([300, 150, 300, 150, 300]); } catch (e) { /* ignore */ }
    }
  }

  /* -------- rendering */

  function smsHref() {
    var s = live.state;
    return "sms:" + s.contact_phone + "?&body=" + encodeURIComponent(s.self_help_text);
  }

  function latestSms(kind) {
    var list = (live.state && live.state.sms) || [];
    for (var i = list.length - 1; i >= 0; i--) if (list[i].kind === kind) return list[i];
    return null;
  }

  function renderStatus() {
    var s = live.state;
    var box = $("status");
    var title, sub, cls;
    if (s.status === "active") {
      cls = "s-active";
      title = "On the way to " + s.dest_label;
      sub = "Expected by " + s.eta_clock + ". If something looks wrong, " + APP +
        " asks if you're safe before texting " + s.contact_name + ".";
    } else if (s.status === "checking") {
      cls = "s-checking";
      title = "Checking on you";
      sub = (s.checkin_reason || "Something looks unusual") + ". Answer to keep the trip going.";
    } else if (s.status === "alert") {
      cls = "s-alert";
      var sms = latestSms("alert");
      title = sms && sms.status === "failed" ? "The alert SMS failed" : "Alert sent to " + s.contact_name;
      if (s.alert_reason === "no_response") sub = "You didn't answer the safety check. Alert at " + s.alert_clock + ".";
      else if (s.alert_reason === "offline") sub = "Your phone stopped reaching " + APP + ". Alert at " + s.alert_clock + ".";
      else sub = "You pressed I need help at " + s.alert_clock + ".";
    } else if (s.status === "arrived") {
      cls = "s-active";
      title = "You reached " + s.dest_label;
      sub = s.contact_name + " gets an SMS saying you reached. Location sharing has stopped.";
    } else {
      cls = "s-closed";
      title = "Trip ended";
      sub = "Location sharing has stopped. " + s.contact_name + " gets an SMS saying you stopped sharing.";
    }
    box.className = "status " + cls;
    P.show($("help-btn"), s.status !== "alert");
    P.setText($("live-title"), title);
    P.setText($("live-sub"), sub);
  }

  function renderFacts() {
    var s = live.state;
    if (!s) return;
    P.setText($("f-dest"), s.dest_label);
    P.setText($("f-eta"), s.eta_clock);
    P.setText($("f-seen"), live.lastOkAt ? P.ago(live.lastOkAt) : "Not yet");
    var conn = $("f-conn");
    P.setText(conn, live.offline ? "Offline" : "Online");
    conn.classList.toggle("is-offline", live.offline);
  }

  function renderAlertPanel() {
    var s = live.state;
    var on = s.status === "alert";
    P.show($("alert-panel"), on);
    if (!on) return;
    var sms = latestSms("alert");
    var text;
    if (!sms) text = "Sending the SMS to " + s.contact_name + ".";
    else if (sms.status === "sent") text = "SMS sent to " + s.contact_name + " (" + sms.to + ") at " + sms.clock + ".";
    else if (sms.status === "shown") text = "Shown on the demo inbox at " + sms.clock + ". No SMS provider is connected, so nothing went to a real phone.";
    else text = "The SMS could not be sent: " + (sms.error || "unknown error") + ". Call " + s.contact_name + " or 112 yourself.";
    P.setText($("alert-title"), sms && sms.status === "failed" ? "Alert could not be sent" : "Alert sent");
    P.setText($("alert-text"), text + " If you're okay, tap I'm safe now and " + s.contact_name + " gets a follow-up SMS.");
  }

  function renderOffline() {
    var s = live.state;
    var on = live.offline && isOpen();
    P.show($("offline"), on);
    if (!on) return;
    $("sms-self").href = smsHref();
    P.setText($("sms-self"), "Text " + s.contact_name + " from this phone");
    var text;
    if (s.status === "checking" && s.checkin_deadline) {
      var dl = localMs(s.checkin_deadline);
      text = dl > Date.now()
        ? "Your safety check runs out at " + P.clock(dl) + ". If you can't answer by then, " + APP + "'s server texts " + s.contact_name + " by itself."
        : "Your safety check ran out at " + P.clock(dl) + ". " + APP + "'s server sends the alert to " + s.contact_name + " without needing this phone.";
    } else if (s.status === "alert") {
      text = s.contact_name + " has already been sent an alert. When you're back online, you can tell them you're safe.";
    } else {
      var at = localMs(s.last_seen) + s.offline_s * 1000;
      text = "If this phone stays offline until " + P.clock(at) + ", " + APP + "'s server texts " + s.contact_name + " by itself.";
    }
    P.setText($("offline-text"), text);
  }

  function renderMap() {
    var s = live.state;
    var c = P.colors;
    if (!live.map) {
      live.map = P.makeMap("live-map", s.last || s.dest, 15);
      live.pathLine = L.polyline([], { color: c.ink, weight: 5, opacity: 0.85 }).addTo(live.map);
      live.startM = P.startMarker(s.origin).addTo(live.map);
      live.destM = P.destMarker(s.dest).addTo(live.map).bindTooltip(s.dest_label);
      live.hereM = P.hereMarker(s.last || s.origin).addTo(live.map);
      live.map.fitBounds(L.latLngBounds([s.origin, s.dest].concat(s.path || [])).pad(0.25));
    }
    live.pathLine.setLatLngs(s.path || []);
    if (s.last) {
      live.hereM.setLatLng(s.last);
      if (!live.map.getBounds().contains(s.last)) live.map.panTo(s.last);
    }
    var fill = s.status === "alert" ? c.red : s.status === "checking" ? c.yellow : c.green;
    live.hereM.setStyle({ fillColor: fill });
  }

  /* -------- the check-in dialog */

  var dlg = $("check");

  function openCheck() {
    var s = live.state;
    P.setText($("check-why"), (s.checkin_reason || "Something about the trip looks unusual") + ".");
    $("safe-btn").disabled = false;
    $("check-help-btn").disabled = false;
    if (!dlg.open) {
      P.show($("check-offline"), false);
      try { dlg.showModal(); } catch (e) { dlg.setAttribute("open", ""); }
      $("safe-btn").focus();
      getAttention();
    }
    renderCountdown();
  }

  function closeCheck() {
    if (dlg.open) {
      try { dlg.close(); } catch (e) { dlg.removeAttribute("open"); }
    }
  }

  function fmtSeconds(sec) {
    if (sec < 60) return sec + (sec === 1 ? " second" : " seconds");
    var m = Math.floor(sec / 60), r = sec % 60;
    return m + " min " + r + " s";
  }

  function renderCountdown() {
    var s = live.state;
    if (!dlg.open || !s || s.status !== "checking" || !s.checkin_deadline) return;
    var left = Math.max(0, localMs(s.checkin_deadline) - Date.now());
    var frac = Math.min(1, left / (s.checkin_s * 1000));
    $("check-bar").style.transform = "scaleX(" + frac.toFixed(4) + ")";
    var secs = Math.ceil(left / 1000);
    var text = left > 0
      ? "If you don't answer, " + s.contact_name + " gets an SMS in " + fmtSeconds(secs) + "."
      : "Time's up. The alert is going to " + s.contact_name + ".";
    var el = $("check-count");
    if (el.textContent !== text) el.textContent = text;
    if (live.offline && !live.pendingSafe) {
      showCheckOffline("This phone is offline. If the time runs out, " + APP + "'s server sends the SMS to " +
        s.contact_name + " without it.");
    }
  }

  function showCheckOffline(text) {
    var el = $("check-offline");
    P.setText(el, text);
    P.show(el, true);
  }

  function sendSafe() {
    if (live.offline || live.simOffline) {
      live.pendingSafe = true;
      showCheckOffline("You're offline, so the server hasn't heard you yet. " + APP +
        " sends your answer as soon as you're back online. If the time runs out first, " +
        contactName() + " gets the alert and then a follow-up saying you're safe.");
      return;
    }
    $("safe-btn").disabled = true;
    call("POST", "/safe").then(apply).catch(function (err) {
      $("safe-btn").disabled = false;
      if (err.offline) {
        live.pendingSafe = true;
        showCheckOffline("You're offline. " + APP + " sends your answer as soon as you're back online.");
      }
    });
  }

  function sendHelp() {
    if (live.offline || live.simOffline) {
      showCheckOffline("You're offline, so " + APP + " can't send the alert from here. Opening your SMS app to text " + contactName() + " directly.");
      window.location.href = smsHref();
      return;
    }
    $("help-btn").disabled = true;
    $("check-help-btn").disabled = true;
    call("POST", "/help").then(apply).catch(function (err) {
      if (err.offline) window.location.href = smsHref();
    }).then(function () {
      $("help-btn").disabled = false;
      $("check-help-btn").disabled = false;
    });
  }

  /* -------- state */

  function apply(s) {
    if (!s) return;
    var prev = live.state;
    live.state = s;
    live.offset = s.server_now * 1000 - Date.now();
    renderStatus();
    renderFacts();
    renderAlertPanel();
    renderOffline();
    renderMap();
    P.renderTimeline($("timeline"), s.events || []);
    if (s.status === "checking") openCheck(); else closeCheck();
    if (prev && prev.status === "checking" && s.status === "alert") getAttention();
    if (!isOpen()) finish();
  }

  function finish() {
    stopLoops();
    clearTrip();
    P.show($("live-actions"), false);
    P.show($("closed-actions"), true);
    P.show($("offline"), false);
    var panel = $("demo-panel");
    if (panel) panel.hidden = true;
    closeCheck();
  }

  function stopLoops() {
    if (live.pingTimer) clearInterval(live.pingTimer);
    if (live.uiTimer) clearInterval(live.uiTimer);
    live.pingTimer = live.uiTimer = null;
    if (live.watchId !== null && navigator.geolocation) navigator.geolocation.clearWatch(live.watchId);
    live.watchId = null;
    if (live.wake) { try { live.wake.release(); } catch (e) { /* ignore */ } live.wake = null; }
  }

  function enterLive(state, fresh) {
    $("setup").hidden = true;
    $("live").hidden = false;
    window.scrollTo(0, 0);
    live.lastOkAt = Date.now();
    $("contact-link").href = "/t/" + state.contact_token;
    var inbox = $("inbox-link");
    if (inbox) inbox.href = "/t/" + state.contact_token + "/inbox";
    if (DEMO && !fresh) simResume(state);
    apply(state);
    if (live.map) live.map.invalidateSize();
    if (!isOpen()) return;
    initDemoControls();
    renderDemoButtons();
    startWatch();
    requestWake();
    live.pingTimer = setInterval(ping, DEMO ? 1500 : 8000);
    live.uiTimer = setInterval(function () {
      renderCountdown();
      renderFacts();
      if (live.offline) renderOffline();
    }, 500);
    if (fresh) ping();
  }

  function bindLiveButtons() {
    $("safe-btn").addEventListener("click", sendSafe);
    $("safe-after").addEventListener("click", sendSafe);
    $("check-help-btn").addEventListener("click", sendHelp);
    // No confirmation step: in an emergency every tap counts. A wrong
    // tap is undone with "I'm safe now", which texts a follow-up.
    $("help-btn").addEventListener("click", sendHelp);
    $("arrived-btn").addEventListener("click", function () {
      call("POST", "/arrived").then(apply).catch(function (err) {
        if (err.offline) window.alert("You're offline. Try again when you have internet.");
      });
    });
    $("end-btn").addEventListener("click", function () {
      if (!window.confirm("Stop sharing this trip? " + contactName() + " gets an SMS saying you stopped.")) return;
      call("POST", "/end").then(apply).catch(function (err) {
        if (err.offline) window.alert("You're offline. Try again when you have internet.");
      });
    });
    dlg.addEventListener("cancel", function (e) { e.preventDefault(); });
    window.addEventListener("online", function () { if (isOpen() && !live.simOffline) ping(); });
    window.addEventListener("offline", function () { if (isOpen()) setOffline(true); });
    document.addEventListener("visibilitychange", function () {
      if (document.visibilityState === "visible" && isOpen()) { requestWake(); ping(); }
    });
  }

  /* ------------------------------------------------------------ start */

  bindLiveButtons();
  var saved = loadTrip();
  if (saved && saved.id && saved.key) {
    if (!!saved.demo !== DEMO) {
      window.location.replace(saved.demo ? "/app?demo=1" : "/app");
      return;
    }
    live.id = saved.id;
    live.key = saved.key;
    P.request("GET", "/api/journeys/" + saved.id, undefined, { "X-Owner-Key": saved.key }).then(function (s) {
      if (!OPEN[s.status]) { clearTrip(); initSetup(); return; }
      enterLive(s, false);
    }).catch(function (err) {
      if (err.status === 403 || err.status === 404) { clearTrip(); initSetup(); return; }
      initSetup();
      formError("You have a trip running, but this page can't reach the server. Check your internet and reload.");
    });
  } else {
    initSetup();
  }
})();
