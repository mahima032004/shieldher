/* Demo SMS inbox: shows what the contact's phone would receive. */
(function () {
  "use strict";

  var P = window.ShieldHer;
  var $ = P.$;
  var cfg = P.config();
  var seen = 0;

  var STATUS = {
    shown: "Demo only, not sent to a phone",
    sent: "Handed to the SMS provider",
    failed: "Not sent"
  };

  function render(data) {
    var list = $("i-thread");
    var msgs = data.messages || [];
    P.show($("i-empty"), msgs.length === 0);
    for (var i = seen; i < msgs.length; i++) {
      var m = msgs[i];
      var li = document.createElement("li");
      li.className = "bubble" + (m.status === "failed" ? " is-failed" : "") + (seen > 0 ? " is-new" : "");
      var p = document.createElement("p");
      p.textContent = m.body;
      var t = document.createElement("span");
      t.className = "bubble-time";
      t.textContent = m.clock + ". " + (STATUS[m.status] || m.status) + (m.error ? ": " + m.error : "");
      li.appendChild(p);
      li.appendChild(t);
      list.appendChild(li);
    }
    seen = msgs.length;
  }

  function load() {
    P.request("GET", "/api/track/" + encodeURIComponent(cfg.token) + "/sms").then(render).catch(function () { /* retry */ });
  }

  load();
  setInterval(load, 2500);
})();
