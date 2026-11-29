/* 10-core.js — progressive enhancement for the article layout.
   Runs at the end of <body> (other modules may touch the DOM at load). Theme and
   the "js" class apply first; the rest waits for DOMContentLoaded. No dependencies. Each feature is isolated in
   try/catch so one failure never breaks the rest. The document reads fully
   without this script. */
(function () {
  "use strict";
  var doc = document, root = doc.documentElement;
  var KEY = "hc-theme";
  function safe(fn) { try { fn(); } catch (e) { /* enhancement only */ } }

  /* ---------- before paint: js class, theme, accent ---------- */
  safe(function () { root.classList.remove("no-js"); root.classList.add("js"); });

  function storedTheme() {
    try { return localStorage.getItem(KEY); } catch (e) { return null; }
  }
  function applyTheme(mode) {
    if (mode !== "light" && mode !== "dark") mode = "auto";
    root.setAttribute("data-theme", mode);
    return mode;
  }
  safe(function () {
    var s = storedTheme();
    if (s === "light" || s === "dark" || s === "auto") applyTheme(s);
    else applyTheme(root.getAttribute("data-theme-default") || "auto");
  });
  safe(function () {
    var a = (root.getAttribute("data-accent") || "").trim();
    if (a && window.CSS && CSS.supports("color", a)) root.style.setProperty("--accent", a);
  });

  function ready(fn) {
    if (doc.readyState === "loading") doc.addEventListener("DOMContentLoaded", fn);
    else fn();
  }

  ready(function () {
    var mqWide = window.matchMedia("(min-width: 1200px)");
    var reduce = window.matchMedia("(prefers-reduced-motion: reduce)");

    /* ---------- theme toggle: auto -> light -> dark -> auto ---------- */
    safe(function () {
      var btn = doc.querySelector(".theme-btn");
      if (!btn) return;
      var label = btn.querySelector(".theme-label");
      var names = { auto: "Auto", light: "Light", dark: "Dark" };
      function show(mode) {
        btn.setAttribute("data-mode", mode);
        btn.setAttribute("aria-label", "Color theme: " + names[mode] + ". Activate to change.");
        btn.title = "Theme: " + names[mode];
        if (label) label.textContent = names[mode];
      }
      show(root.getAttribute("data-theme") || "auto");
      btn.hidden = false;
      btn.addEventListener("click", function () {
        var cur = root.getAttribute("data-theme") || "auto";
        var next = cur === "auto" ? "light" : cur === "light" ? "dark" : "auto";
        applyTheme(next);
        show(next);
        try { localStorage.setItem(KEY, next); } catch (e) { /* storage blocked */ }
      });
    });

    /* ---------- reading progress ---------- */
    safe(function () {
      var bar = doc.querySelector(".progress-bar");
      if (!bar) return;
      var ticking = false;
      function update() {
        ticking = false;
        var max = root.scrollHeight - window.innerHeight;
        var p = max > 0 ? Math.min(1, Math.max(0, window.scrollY / max)) : 0;
        bar.style.transform = "scaleX(" + p.toFixed(4) + ")";
      }
      window.addEventListener("scroll", function () { if (!ticking) { ticking = true; requestAnimationFrame(update); } }, { passive: true });
      window.addEventListener("resize", update);
      update();
    });

    /* ---------- TOC active section ---------- */
    var tocLinks = [];
    function collectToc() {
      tocLinks = Array.prototype.slice.call(doc.querySelectorAll(".toc-list a[href^='#'], .topnav a[href^='#']"));
    }
    safe(function () {
      collectToc();
      var heads = [], seen = {};
      tocLinks.forEach(function (a) {
        var id = decodeURIComponent(a.getAttribute("href").slice(1));
        if (!id || seen[id] || id === "top") return;
        var el = doc.getElementById(id);
        if (el) { seen[id] = 1; heads.push(el); }
      });
      if (!heads.length) return;
      var current = null, ticking = false;
      function navH() { return parseFloat(getComputedStyle(root).getPropertyValue("--nav-h")) || 56; }
      function setActive(id) {
        if (id === current) return;
        current = id;
        collectToc();
        tocLinks.forEach(function (a) {
          var on = a.getAttribute("href") === "#" + id;
          a.classList.toggle("is-active", on);
          if (on) a.setAttribute("aria-current", "location"); else a.removeAttribute("aria-current");
          a.classList.remove("is-trail");
        });
        // mark the parent h2 entry when an h3 is active
        tocLinks.forEach(function (a) {
          if (!a.classList.contains("is-active")) return;
          var li = a.closest("ol") && a.closest("ol").closest("li");
          if (li && li.firstElementChild && li.firstElementChild.tagName === "A") li.firstElementChild.classList.add("is-trail");
          var rail = a.closest(".rail");
          if (rail && mqWide.matches) {
            var r = a.getBoundingClientRect(), rr = rail.getBoundingClientRect();
            if (r.top < rr.top + 40 || r.bottom > rr.bottom - 40) rail.scrollTop += r.top - rr.top - rr.height / 3;
          }
        });
      }
      function update() {
        ticking = false;
        var line = navH() + window.innerHeight * 0.18, id = null;
        for (var i = 0; i < heads.length; i++) {
          if (heads[i].getBoundingClientRect().top <= line) id = heads[i].id; else break;
        }
        if (window.innerHeight + window.scrollY >= root.scrollHeight - 4) id = heads[heads.length - 1].id;
        setActive(id);
      }
      function onScroll() { if (!ticking) { ticking = true; requestAnimationFrame(update); } }
      // IntersectionObserver wakes the update when headings cross the viewport; scroll keeps it exact.
      if ("IntersectionObserver" in window) {
        var io = new IntersectionObserver(onScroll, { rootMargin: "0px 0px -60% 0px" });
        heads.forEach(function (h) { io.observe(h); });
      }
      window.addEventListener("scroll", onScroll, { passive: true });
      update();
    });

    /* ---------- contents sheet (<dialog>, native focus trap + Esc) ---------- */
    safe(function () {
      var btn = doc.querySelector(".contents-btn");
      var toc = doc.querySelector(".rail .toc-list");
      if (!btn || !toc || typeof HTMLDialogElement !== "function") return;
      var dlg = doc.createElement("dialog");
      dlg.className = "sheet";
      dlg.setAttribute("aria-label", "Contents");
      dlg.innerHTML = '<div class="sheet-head"><p class="sheet-title">Contents</p>' +
        '<button type="button" class="tool-btn sheet-close">Close</button></div>' +
        '<nav class="sheet-body" aria-label="Table of contents"></nav>';
      dlg.querySelector(".sheet-body").appendChild(toc.cloneNode(true));
      doc.body.appendChild(dlg);
      collectToc();
      btn.setAttribute("aria-haspopup", "dialog");
      btn.setAttribute("role", "button");
      function close() { if (dlg.open) dlg.close(); }
      btn.addEventListener("click", function (e) {
        e.preventDefault();
        dlg.showModal();
        var active = dlg.querySelector("a.is-active") || dlg.querySelector("a");
        if (active) { active.focus(); active.scrollIntoView({ block: "center" }); }
      });
      dlg.querySelector(".sheet-close").addEventListener("click", close);
      dlg.addEventListener("click", function (e) {
        if (e.target === dlg) close();                       // backdrop
        var a = e.target.closest && e.target.closest("a[href^='#']");
        if (a) { close(); }                                  // follow link, then close
      });
      dlg.addEventListener("close", function () { btn.focus({ preventScroll: true }); });
      mqWide.addEventListener && mqWide.addEventListener("change", function (m) { if (m.matches) close(); });
    });

    /* ---------- code blocks: copy buttons ---------- */
    safe(function () {
      var pres = doc.querySelectorAll(".article pre");
      Array.prototype.forEach.call(pres, function (pre) {
        if (pre.closest(".code-wrap") || pre.closest(".fig-body") || pre.hasAttribute("data-nocopy")) return;
        var wrap = doc.createElement("div");
        wrap.className = "code-wrap";
        // keep layout classes (wide/full) on the wrapper so the grid places it
        ["wide", "full"].forEach(function (c) { if (pre.classList.contains(c)) { wrap.classList.add(c); pre.classList.remove(c); } });
        pre.parentNode.insertBefore(wrap, pre);
        wrap.appendChild(pre);
        var b = doc.createElement("button");
        b.type = "button"; b.className = "copy-btn"; b.textContent = "Copy";
        b.setAttribute("aria-label", "Copy code to clipboard");
        wrap.appendChild(b);
        b.addEventListener("click", function () {
          var text = (pre.querySelector("code") || pre).innerText;
          function done(ok) {
            b.textContent = ok ? "Copied" : "Press Ctrl+C";
            b.setAttribute("data-state", ok ? "done" : "fail");
            setTimeout(function () { b.textContent = "Copy"; b.removeAttribute("data-state"); }, 1600);
          }
          function fallback() {
            try {
              var r = doc.createRange(); r.selectNodeContents(pre);
              var s = window.getSelection(); s.removeAllRanges(); s.addRange(r);
              done(doc.execCommand("copy"));
            } catch (e) { done(false); }
          }
          if (navigator.clipboard && window.isSecureContext) navigator.clipboard.writeText(text).then(function () { done(true); }, fallback);
          else fallback();
        });
      });
    });

    /* ---------- citation previews ---------- */
    safe(function () {
      var pop = null, hideT = null;
      function textOf(id) {
        var el = doc.getElementById(id);
        if (!el) return null;
        var c = el.cloneNode(true);
        Array.prototype.forEach.call(c.querySelectorAll(".backlink"), function (n) { n.remove(); });
        return c.textContent.replace(/\s+/g, " ").trim();
      }
      function show(a) {
        var id = decodeURIComponent((a.getAttribute("href") || "").slice(1));
        var t = textOf(id);
        if (!t) return;
        clearTimeout(hideT);
        if (!pop) {
          pop = doc.createElement("div");
          pop.className = "cite-pop"; pop.setAttribute("role", "tooltip"); pop.id = "cite-pop";
          doc.body.appendChild(pop);
        }
        var num = id.replace(/^ref-/, "");
        pop.innerHTML = "";
        var n = doc.createElement("span"); n.className = "cite-pop-num"; n.textContent = "Reference " + num;
        pop.appendChild(n); pop.appendChild(doc.createTextNode(t));
        a.setAttribute("aria-describedby", "cite-pop");
        var r = a.getBoundingClientRect();
        pop.style.left = "0px"; pop.style.top = "0px";
        pop.setAttribute("data-show", "");
        var w = pop.offsetWidth, h = pop.offsetHeight, vw = root.clientWidth;
        var left = Math.max(12, Math.min(r.left + r.width / 2 - w / 2, vw - w - 12));
        var top = r.top - h - 10;
        if (top < 64) top = r.bottom + 10;
        pop.style.left = left + "px"; pop.style.top = top + "px";
      }
      function hide() { hideT = setTimeout(function () { if (pop) pop.removeAttribute("data-show"); }, 80); }
      var sel = "a.cite-link, .cite a[href^='#']";
      doc.addEventListener("mouseover", function (e) { var a = e.target.closest && e.target.closest(sel); if (a) show(a); });
      doc.addEventListener("mouseout", function (e) { var a = e.target.closest && e.target.closest(sel); if (a) hide(); });
      doc.addEventListener("focusin", function (e) { var a = e.target.closest && e.target.closest(sel); if (a) show(a); });
      doc.addEventListener("focusout", function (e) { var a = e.target.closest && e.target.closest(sel); if (a) hide(); });
      window.addEventListener("scroll", function () { if (pop) pop.removeAttribute("data-show"); }, { passive: true });
      doc.addEventListener("keydown", function (e) { if (e.key === "Escape" && pop) pop.removeAttribute("data-show"); });
    });

    /* ---------- sidenotes: margin stacking (wide) / inline toggles (narrow) ---------- */
    safe(function () {
      var refs = doc.querySelectorAll(".sidenote-ref a[href^='#']");
      if (!refs.length) return;
      function noteFor(a) { return doc.getElementById(decodeURIComponent(a.getAttribute("href").slice(1))); }
      function inMargin(n) { return getComputedStyle(n).position === "absolute"; }
      Array.prototype.forEach.call(refs, function (a) {
        var n = noteFor(a);
        if (!n) return;
        a.setAttribute("aria-controls", n.id);
        a.addEventListener("click", function (e) {
          if (inMargin(n)) {                       // wide: flash the note instead of jumping
            e.preventDefault();
            n.animate && !reduce.matches && n.animate([{ backgroundColor: "var(--accent-soft)" }, { backgroundColor: "transparent" }], { duration: 900 });
            return;
          }
          e.preventDefault();
          var open = !n.classList.contains("is-open");
          n.classList.toggle("is-open", open);
          a.setAttribute("aria-expanded", open ? "true" : "false");
        });
      });
      function sync() {
        var notes = doc.querySelectorAll(".sidenote");
        var stack = [];
        Array.prototype.forEach.call(notes, function (n) {
          var ref = doc.querySelector(".sidenote-ref a[href='#" + n.id + "']");
          if (inMargin(n)) {
            if (ref) { ref.removeAttribute("aria-expanded"); ref.removeAttribute("role"); }
            n.style.setProperty("--sn-shift", "0px");
            // align the note's first line with the line that holds its number
            var box = n.offsetParent, anchor = ref ? ref.parentNode : null;
            if (box && anchor) {
              var top = anchor.getBoundingClientRect().top - box.getBoundingClientRect().top;
              n.style.top = Math.max(0, Math.round(top - 1)) + "px";
            }
            stack.push(n);
          } else {
            n.style.removeProperty("--sn-shift");
            n.style.removeProperty("top");
            if (ref) { ref.setAttribute("role", "button"); ref.setAttribute("aria-expanded", n.classList.contains("is-open") ? "true" : "false"); }
          }
        });
        // margin blocks (.marginal, .pullquote.in-margin) share the margin: stack everything in document order
        if (mqWide.matches) {
          Array.prototype.forEach.call(doc.querySelectorAll(".article .marginal, .article .pullquote.in-margin"), function (m) {
            m.style.removeProperty("margin-top");
            if (getComputedStyle(m).gridColumnStart === "margin" || m.getBoundingClientRect().left > (doc.querySelector(".article").getBoundingClientRect().left + doc.querySelector(".article").clientWidth * 0.6)) stack.push(m);
          });
        } else {
          Array.prototype.forEach.call(doc.querySelectorAll(".article .marginal"), function (m) { m.style.removeProperty("margin-top"); });
        }
        stack.sort(function (a, b) { return a.getBoundingClientRect().top - b.getBoundingClientRect().top; });
        var prevBottom = -Infinity;
        stack.forEach(function (el) {
          var r = el.getBoundingClientRect(), top = r.top + window.scrollY;
          var shift = prevBottom + 14 - top;
          if (shift > 0) {
            if (el.classList.contains("sidenote")) el.style.setProperty("--sn-shift", shift + "px");
            // margin blocks are grid items: growing margin-top grows their row, so nothing below overlaps
            else el.style.marginTop = (parseFloat(getComputedStyle(el).marginTop) || 0) + shift + "px";
            top += shift;
          }
          prevBottom = top + r.height;
        });
      }
      sync();
      var t = null;
      window.addEventListener("resize", function () { clearTimeout(t); t = setTimeout(sync, 120); });
      window.addEventListener("load", sync);
      if (doc.fonts && doc.fonts.ready) doc.fonts.ready.then(sync);
    });

    /* ---------- figure expand + lightbox ---------- */
    safe(function () {
      var figs = doc.querySelectorAll(".article .fig");
      if (!figs.length || typeof HTMLDialogElement !== "function") return;
      var dlg = doc.createElement("dialog");
      dlg.className = "lightbox";
      dlg.setAttribute("aria-label", "Expanded figure");
      dlg.innerHTML = '<div class="lightbox-head"><span class="lightbox-title"></span><span class="lightbox-tools">' +
        '<button type="button" class="tool-btn lb-fit" aria-pressed="false">Fit width</button>' +
        '<button type="button" class="tool-btn lb-close">Close</button></span></div>' +
        '<div class="lightbox-body"></div>';
      doc.body.appendChild(dlg);
      var body = dlg.querySelector(".lightbox-body"), title = dlg.querySelector(".lightbox-title");
      var fitBtn = dlg.querySelector(".lb-fit"), opener = null;
      fitBtn.addEventListener("click", function () {
        var on = dlg.getAttribute("data-fit") !== "yes";
        dlg.setAttribute("data-fit", on ? "yes" : "no");
        fitBtn.setAttribute("aria-pressed", on ? "true" : "false");
        fitBtn.textContent = on ? "Actual size" : "Fit width";
      });
      dlg.querySelector(".lb-close").addEventListener("click", function () { dlg.close(); });
      dlg.addEventListener("close", function () { body.innerHTML = ""; if (opener) opener.focus({ preventScroll: true }); });
      function open(fig, btn) {
        opener = btn;
        var t = fig.querySelector(".fig-title"), cap = fig.querySelector("figcaption");
        title.textContent = (t && t.textContent.trim()) || (cap && cap.textContent.trim().slice(0, 80)) || fig.getAttribute("data-alt") || "Figure";
        body.innerHTML = "";
        var clone = fig.querySelector(".fig-body").cloneNode(true);
        clone.removeAttribute("id");
        Array.prototype.forEach.call(clone.querySelectorAll("[id]"), function (n) {
          if (n.tagName.toLowerCase() !== "marker" && !n.closest("defs")) n.removeAttribute("id");
        });
        body.appendChild(clone);
        if (cap) { var c = doc.createElement("p"); c.className = "lightbox-caption"; c.textContent = cap.textContent.trim(); body.appendChild(c); }
        dlg.setAttribute("data-fit", "no");
        fitBtn.setAttribute("aria-pressed", "false"); fitBtn.textContent = "Fit width";
        dlg.showModal();
        dlg.querySelector(".lb-close").focus();
      }
      Array.prototype.forEach.call(figs, function (fig) {
        var fb = fig.querySelector(":scope > .fig-body");
        if (!fb || fig.hasAttribute("data-noexpand")) return;
        var b = doc.createElement("button");
        b.type = "button"; b.className = "fig-expand"; b.textContent = "Expand";
        var t = fig.querySelector(".fig-title");
        b.setAttribute("aria-label", "Expand figure" + (t ? ": " + t.textContent.trim() : ""));
        var actions = fig.querySelector(":scope > .fig-bar .fig-actions");
        if (actions) actions.insertBefore(b, actions.firstChild);
        else { b.classList.add("is-floating"); fig.appendChild(b); }
        b.addEventListener("click", function () { open(fig, b); });
      });
    });
  });
})();
