/* Landing page: the trip walkthrough steps through its screens on its
   own while it is on screen. A tap on a step takes over. */
(function () {
  "use strict";

  /* If a photo can't load (no internet, blocked), drop it and its credit
   so the card still looks complete. */
(function () {
  "use strict";
  Array.prototype.slice.call(document.querySelectorAll("img[data-photo]")).forEach(function (img) {
    function drop() {
      var holder = img.closest(".trip-card, .ride-photo");
      if (holder) holder.classList.add("no-photo");
      img.remove();
    }
    if (img.complete && img.naturalWidth === 0) drop();
    else img.addEventListener("error", drop);
  });
})();

/* Sections fade in once when they scroll into view. Content is never
     hidden without this script: the hiding style needs the js class. */
  var reveal = Array.prototype.slice.call(document.querySelectorAll("[data-reveal]"));
  if (reveal.length && "IntersectionObserver" in window) {
    document.documentElement.classList.add("js");
    var io = new IntersectionObserver(function (entries) {
      entries.forEach(function (e) {
        if (e.isIntersecting) {
          e.target.classList.add("is-in");
          io.unobserve(e.target);
        }
      });
    }, { threshold: 0.15, rootMargin: "0px 0px -40px 0px" });
    reveal.forEach(function (el) { io.observe(el); });
  }
})();

(function () {
  "use strict";

  var root = document.querySelector("[data-walk]");
  if (!root) return;

  var tabs = Array.prototype.slice.call(root.querySelectorAll("[data-step]"));
  var screens = Array.prototype.slice.call(root.querySelectorAll("[data-screen]"));
  var STEP_MS = 5200;
  var reduce = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  var current = 0;
  var timer = null;
  var userTookOver = false;
  var visible = false;
  var hovering = false;

  function show(n, focus) {
    current = (n + tabs.length) % tabs.length;
    tabs.forEach(function (t, i) {
      var on = i === current;
      t.classList.toggle("is-active", on);
      t.setAttribute("aria-selected", on ? "true" : "false");
      t.tabIndex = on ? 0 : -1;
    });
    screens.forEach(function (s, i) {
      var on = i === current;
      s.hidden = !on;
      s.classList.toggle("is-active", on);
    });
    var clock = root.querySelector("[data-device-clock]");
    if (clock && screens[current].dataset.clock) clock.textContent = screens[current].dataset.clock;
    if (focus) tabs[current].focus();
    restartBar();
  }

  /* restart the progress bar animation on the active step */
  function restartBar() {
    var bar = tabs[current].querySelector(".walk-bar span");
    if (!bar) return;
    bar.style.animation = "none";
    void bar.offsetWidth;
    bar.style.animation = "";
  }

  function playing() {
    return !reduce && !userTookOver && visible && !hovering;
  }

  function schedule() {
    clearTimeout(timer);
    root.classList.toggle("is-playing", playing());
    if (playing()) {
      timer = setTimeout(function () { show(current + 1); schedule(); }, STEP_MS);
    }
  }

  tabs.forEach(function (t, i) {
    t.addEventListener("click", function () {
      userTookOver = true;
      show(i);
      schedule();
    });
    t.addEventListener("keydown", function (e) {
      var k = e.key;
      if (k === "ArrowDown" || k === "ArrowRight") { e.preventDefault(); userTookOver = true; show(current + 1, true); schedule(); }
      if (k === "ArrowUp" || k === "ArrowLeft") { e.preventDefault(); userTookOver = true; show(current - 1, true); schedule(); }
    });
  });

  root.addEventListener("mouseenter", function () { hovering = true; schedule(); });
  root.addEventListener("mouseleave", function () { hovering = false; restartBar(); schedule(); });

  if ("IntersectionObserver" in window) {
    new IntersectionObserver(function (entries) {
      visible = entries[0].isIntersecting;
      if (visible) restartBar();
      schedule();
    }, { threshold: 0.35 }).observe(root);
  } else {
    visible = true;
    schedule();
  }

  show(0);
})();
