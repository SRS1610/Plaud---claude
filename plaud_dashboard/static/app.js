(function () {
  "use strict";

  // ---- tooltip for any element with data-tip (hover and keyboard focus)
  var tip = document.getElementById("tip");
  function show(el, x, y) {
    if (!tip) return;
    tip.textContent = el.getAttribute("data-tip");
    tip.hidden = false;
    var r = tip.getBoundingClientRect();
    var left = Math.min(window.innerWidth - r.width - 8, Math.max(8, x - r.width / 2));
    var top = y - r.height - 12;
    if (top < 8) top = y + 16;
    tip.style.left = left + "px";
    tip.style.top = top + "px";
  }
  function hide() { if (tip) tip.hidden = true; }
  document.addEventListener("mousemove", function (ev) {
    var el = ev.target.closest && ev.target.closest("[data-tip]");
    if (el) show(el, ev.clientX, ev.clientY); else hide();
  });
  document.addEventListener("focusin", function (ev) {
    var el = ev.target.closest && ev.target.closest("[data-tip]");
    if (!el) return hide();
    var r = el.getBoundingClientRect();
    show(el, r.left + r.width / 2, r.top);
  });
  document.addEventListener("focusout", hide);
  window.addEventListener("scroll", hide, { passive: true });
  // Native <title> tooltips would double up with ours; keep them only for no-JS.
  document.querySelectorAll("[data-tip] > title").forEach(function (t) { t.remove(); });

  // ---- theme toggle
  var btn = document.getElementById("theme-toggle");
  if (btn) {
    btn.addEventListener("click", function () {
      var root = document.documentElement;
      var dark = root.dataset.theme
        ? root.dataset.theme === "dark"
        : window.matchMedia("(prefers-color-scheme: dark)").matches;
      root.dataset.theme = dark ? "light" : "dark";
      try { localStorage.setItem("plaud-theme", root.dataset.theme); } catch (e) {}
    });
  }

  // ---- sync progress polling
  var banner = document.getElementById("sync-banner");
  if (banner && !banner.hidden) {
    var prog = document.getElementById("sync-progress");
    var cur = document.getElementById("sync-current");
    var poll = function () {
      fetch("/sync/status").then(function (r) { return r.json(); }).then(function (s) {
        if (s.running) {
          prog.textContent = s.done + " / " + (s.total || "…");
          cur.textContent = s.current ? "— " + s.current : "";
          setTimeout(poll, 1000);
        } else {
          window.location.replace(window.location.pathname + window.location.search.replace(/([?&])msg=[^&]*/, "$1"));
        }
      }).catch(function () { setTimeout(poll, 3000); });
    };
    setTimeout(poll, 800);
  }

  // ---- transcript filter
  var filter = document.getElementById("transcript-filter");
  if (filter) {
    var rows = Array.prototype.slice.call(document.querySelectorAll(".turn-row"));
    var originals = rows.map(function (r) { return r.querySelector("p").textContent; });
    filter.addEventListener("input", function () {
      var q = filter.value.trim().toLowerCase();
      rows.forEach(function (row, i) {
        var p = row.querySelector("p");
        var text = originals[i];
        if (!q) { row.hidden = false; p.textContent = text; return; }
        var idx = text.toLowerCase().indexOf(q);
        row.hidden = idx === -1;
        if (idx === -1) return;
        p.textContent = "";
        var pos = 0, lower = text.toLowerCase();
        while (idx !== -1) {
          p.appendChild(document.createTextNode(text.slice(pos, idx)));
          var m = document.createElement("mark");
          m.textContent = text.slice(idx, idx + q.length);
          p.appendChild(m);
          pos = idx + q.length;
          idx = lower.indexOf(q, pos);
        }
        p.appendChild(document.createTextNode(text.slice(pos)));
      });
    });
  }
})();
