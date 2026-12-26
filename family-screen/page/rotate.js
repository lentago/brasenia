// The family screen (family-screen/README.md).
//
// Two of Brasenia's family panes take turns: family-today (today and
// tomorrow) and family-week (the next seven days). The producer on pub
// writes them to its viewport bus; the Pi's local Caddy passes
// /viewport/ through to pub, so this page reads them from its own origin.
//
// Rules:
// - The clock comes first and never depends on the network.
// - A pane that answers 404 has been taken down by its producer (its brief
//   is stale), so it leaves the rotation at once.
// - A pane that can't be fetched (pub down, wifi blip) keeps its last good
//   copy for up to its manifest's ttl_minutes (30 by default), then leaves.
// - With nothing left, the screen says so in words, never an error page.
// - Panes are shown with srcdoc in a sandboxed frame: no scripts run.
(function () {
  "use strict";

  var PANES = ["family-today", "family-week"];
  var params = new URLSearchParams(location.search);
  var DWELL_S = clamp(parseInt(params.get("dwell") || "30", 10), 5, 600, 30);
  var DEFAULT_TTL_MIN = 30;

  // id -> {html, ttlMs, goodAt}
  var cache = {};
  var turn = 0;
  var frames = [document.getElementById("a"), document.getElementById("b")];
  var front = 0;
  var shownId = null;

  function clamp(n, lo, hi, dflt) {
    if (!isFinite(n)) return dflt;
    return Math.min(hi, Math.max(lo, n));
  }

  // ---- Fit the 1920x1080 stage to whatever the screen is -------------------
  function fit() {
    var s = Math.min(window.innerWidth / 1920, window.innerHeight / 1080);
    document.getElementById("stage").style.transform = "scale(" + s + ")";
  }
  window.addEventListener("resize", fit);
  fit();

  // ---- The clock ------------------------------------------------------------
  function tick() {
    var now = new Date();
    var h = now.getHours();
    var m = now.getMinutes();
    var ap = h < 12 ? "AM" : "PM";
    h = h % 12 || 12;
    document.getElementById("clock").textContent = h + ":" + (m < 10 ? "0" : "") + m + " " + ap;
    setTimeout(tick, 1000 - now.getMilliseconds() + 5);
  }
  tick();

  // ---- Fetching -------------------------------------------------------------
  function get(url) {
    var ctl = new AbortController();
    var t = setTimeout(function () { ctl.abort(); }, 8000);
    return fetch(url, { cache: "no-store", signal: ctl.signal }).then(function (r) {
      clearTimeout(t);
      return r;
    }, function (e) {
      clearTimeout(t);
      throw e;
    });
  }

  function refresh(id) {
    var base = "/viewport/panes/" + id + "/";
    return get(base + "manifest.json").then(function (r) {
      if (r.status === 404) return { gone: true };
      if (!r.ok) throw new Error("manifest " + r.status);
      return r.json().then(function (man) {
        return get(base + "pane.html").then(function (p) {
          if (p.status === 404) return { gone: true };
          if (!p.ok) throw new Error("pane " + p.status);
          return p.text().then(function (html) { return { man: man, html: html }; });
        });
      });
    }).then(function (res) {
      if (res.gone) {
        delete cache[id];
        return;
      }
      if (typeof res.html !== "string" || res.html.indexOf("<") < 0) throw new Error("not a page");
      var ttl = clamp(Number(res.man && res.man.ttl_minutes), 1, 24 * 60, DEFAULT_TTL_MIN);
      cache[id] = { html: res.html, ttlMs: ttl * 60000, goodAt: Date.now() };
    }).catch(function () {
      // Keep the last good copy; expiry below decides when it goes.
    });
  }

  function live() {
    var now = Date.now();
    return PANES.filter(function (id) {
      var c = cache[id];
      if (!c) return false;
      if (now - c.goodAt > c.ttlMs) {
        delete cache[id];
        return false;
      }
      return true;
    });
  }

  // ---- Showing --------------------------------------------------------------
  function dots(list, id) {
    var el = document.getElementById("dots");
    el.textContent = "";
    if (list.length < 2) return;
    PANES.forEach(function (p) {
      if (list.indexOf(p) < 0) return;
      var d = document.createElement("span");
      d.className = "dot" + (p === id ? " on" : "");
      el.appendChild(d);
    });
  }

  function showEmpty(on) {
    var e = document.getElementById("empty");
    e.hidden = !on;
    if (on) {
      frames.forEach(function (f) { f.classList.remove("shown"); });
      shownId = null;
      document.getElementById("empty-why").textContent =
        "The family panes come from pub. They're back as soon as it has a fresh brief.";
    }
  }

  function show(id) {
    var html = cache[id].html;
    var cur = frames[front];
    if (id === shownId && cur.srcdoc === html) return;
    var next = frames[1 - front];
    next.onload = function () {
      next.onload = null;
      next.classList.add("shown");
      cur.classList.remove("shown");
      front = 1 - front;
    };
    next.srcdoc = html;
    shownId = id;
  }

  function step() {
    var id = PANES[turn % PANES.length];
    turn++;
    refresh(id).then(function () {
      var list = live();
      if (!list.length) {
        showEmpty(true);
        dots(list, null);
        return;
      }
      showEmpty(false);
      // This turn's pane if it is live, otherwise whichever is.
      var pick = list.indexOf(id) >= 0 ? id : list[0];
      show(pick);
      dots(list, pick);
    });
  }

  // Load both before the first turn, so the dots are right from the start.
  Promise.all(PANES.map(refresh)).then(function () {
    step();
    setInterval(step, DWELL_S * 1000);
  });
})();
