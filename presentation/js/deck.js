/* Tiny slide engine: scaled 1920x1080 stage, arrows / click / swipe, URL hash per slide, light syntax highlighting. */
(function () {
  "use strict";
  var W = 1920, H = 1080;
  var stage = document.getElementById("stage");
  var slides = Array.prototype.slice.call(document.querySelectorAll(".slide"));
  var counter = document.getElementById("counter");
  var progress = document.getElementById("progress");
  var cur = -1;

  /* ---------- syntax highlighting ---------- */
  function esc(s) { return s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;"); }
  var STR = '"(?:[^"\\\\\\n]|\\\\.)*"';
  var RULES = {
    usda: [
      ["#[^\\n]*", "t-c"], [STR, "t-s"], ["@[^@\\n]*@", "t-p"], ["<[/\\w.:\\-]*>", "t-p"],
      ["\\b(?:city|inputs|xformOp|primvars):\\w+", "t-a"],
      ["\\b(?:def|over|class|variantSet|variants|prepend|add|references|payload|custom|uniform|rel|subLayers|customData|customLayerData|defaultPrim|timeSamples|kind|instanceable|active|purpose|proxyPrim|variantSets)\\b", "t-k"],
      ["\\b(?:Xform|Mesh|PointInstancer|Scope|Camera|Sphere|DistantLight|DomeLight|point3f|double3|color3f|float3|float2|quath|int64|token|string|double|int|bool|float|dictionary)\\b(?:\\[\\])?", "t-t"],
      ["-?\\b\\d+\\.?\\d*(?:e-?\\d+)?\\b", "t-n"], ["\\.\\.\\.", "t-d"]
    ],
    py: [
      ["#[^\\n]*", "t-c"], ['"""[\\s\\S]*?"""|' + STR + "|'(?:[^'\\\\\\n]|\\\\.)*'", "t-s"],
      ["\\b(?:def|class|return|for|in|if|else|elif|import|from|while|not|and|or|lambda|with|as|None|True|False|self|try|except|continue|break|yield)\\b", "t-k"],
      ["\\b\\w+(?=\\()", "t-f"], ["-?\\b\\d+\\.?\\d*\\b", "t-n"], ["\\.\\.\\.", "t-d"]
    ],
    sh: [
      ["#[^\\n]*", "t-c"], [STR + "|'[^'\\n]*'", "t-s"], ["(?<=\\s)--?[a-zA-Z][\\w-]*", "t-fl"],
      ["(?<![\\w-])(?:uv|uvx|ninja|scad-city|usdrecord|usdview|build|rule|python)(?=\\s)", "t-k"], ["\\$\\w+|\\.\\.\\.", "t-n"]
    ],
    json: [[STR + "(?=\\s*:)", "t-a"], [STR, "t-s"], ["-?\\b\\d+\\.?\\d*\\b", "t-n"], ["\\.\\.\\.", "t-d"]]
  };
  RULES.ninja = RULES.sh;
  var COMBINED = {};
  Object.keys(RULES).forEach(function (l) {
    COMBINED[l] = new RegExp(RULES[l].map(function (r) { return "(" + r[0] + ")"; }).join("|"), "g");
  });
  function hl(text, lang) {
    var rx = COMBINED[lang];
    if (!rx) return esc(text);
    var rules = RULES[lang], out = "", last = 0, m;
    rx.lastIndex = 0;
    while ((m = rx.exec(text))) {
      if (m[0] === "") { rx.lastIndex++; continue; }
      out += esc(text.slice(last, m.index));
      var k = 1; while (m[k] === undefined) k++;
      out += '<span class="' + rules[k - 1][1] + '">' + esc(m[0]) + "</span>";
      last = m.index + m[0].length;
    }
    return out + esc(text.slice(last));
  }
  Array.prototype.forEach.call(document.querySelectorAll("pre[data-lang]"), function (pre) {
    var lang = pre.getAttribute("data-lang");
    var lines = pre.textContent.replace(/^\n/, "").replace(/\s+$/, "").split("\n");
    pre.innerHTML = lines.map(function (l) {
      if (l.indexOf("\u27e6") === 0) return "<mark>" + hl(l.slice(1), lang) + "</mark>";
      return hl(l, lang);
    }).join("\n");
  });

  /* ---------- navigation ---------- */
  function fit() {
    var s = Math.min(window.innerWidth / W, window.innerHeight / H);
    stage.style.transform = "scale(" + s + ")";
  }
  function idOf(i) { return slides[i].id || String(i + 1); }
  function indexFromHash() {
    var h = decodeURIComponent(location.hash.replace(/^#\/?/, ""));
    if (!h) return 0;
    for (var i = 0; i < slides.length; i++) if (slides[i].id === h) return i;
    var n = parseInt(h, 10);
    return isNaN(n) ? 0 : Math.max(0, Math.min(slides.length - 1, n - 1));
  }
  function show(i, noHash) {
    i = Math.max(0, Math.min(slides.length - 1, i));
    if (i === cur) return;
    if (cur >= 0) slides[cur].classList.remove("active");
    cur = i;
    slides[cur].classList.add("active");
    counter.textContent = (cur + 1) + " / " + slides.length;
    progress.style.width = ((cur + 1) / slides.length * 100) + "%";
    document.title = (slides[cur].getAttribute("data-title") || "scad-city") + " \u2014 scad-city";
    if (!noHash) history.replaceState(null, "", "#" + idOf(cur));
  }
  function next() { show(cur + 1); }
  function prev() { show(cur - 1); }
  window.addEventListener("keydown", function (e) {
    if (e.altKey || e.ctrlKey || e.metaKey) return;
    switch (e.key) {
      case "ArrowRight": case "ArrowDown": case "PageDown": case " ": case "Enter": e.preventDefault(); next(); break;
      case "ArrowLeft": case "ArrowUp": case "PageUp": case "Backspace": e.preventDefault(); prev(); break;
      case "Home": show(0); break;
      case "End": show(slides.length - 1); break;
      case "f": case "F": if (document.fullscreenElement) document.exitFullscreen(); else document.documentElement.requestFullscreen && document.documentElement.requestFullscreen(); break;
    }
  });
  document.getElementById("viewport").addEventListener("click", function (e) {
    if (e.target.closest("a")) return;
    var x = e.clientX / window.innerWidth;
    if (x < 0.25) prev(); else next();
  });
  var tx = null;
  window.addEventListener("touchstart", function (e) { tx = e.touches[0].clientX; }, { passive: true });
  window.addEventListener("touchend", function (e) {
    if (tx === null) return; var dx = e.changedTouches[0].clientX - tx; tx = null;
    if (Math.abs(dx) > 50) { if (dx < 0) next(); else prev(); }
  });
  window.addEventListener("hashchange", function () { show(indexFromHash(), true); });
  window.addEventListener("resize", fit);
  fit();
  show(indexFromHash(), true);
})();
