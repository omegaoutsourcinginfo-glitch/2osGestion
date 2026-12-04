/**
 * Project search autocomplete for:
 * - sidebar #searchbar
 * - changelist #changelist-searchbar (Planning, Projets, …)
 */
(function () {
  if (window.__projectSearchAc && typeof window.__projectSearchAc.destroy === "function") {
    window.__projectSearchAc.destroy();
  }

  var ENDPOINT = "/projets/autocomplete/";
  var bound = new WeakSet();
  var onDocClick = null;
  var onKey = null;
  var onSpa = null;

  function ready(fn) {
    if (document.readyState === "loading") {
      document.addEventListener("DOMContentLoaded", fn);
    } else {
      fn();
    }
  }

  function resultsIdFor(input) {
    if (input.id === "changelist-searchbar" || input.closest("#changelist-search")) {
      return "changelist-autocomplete-results";
    }
    return "search-autocomplete-results";
  }

  function ensureResultsHost(input, wrapper) {
    var id = resultsIdFor(input);
    var host = document.getElementById(id);
    var slot =
      (wrapper && wrapper.querySelector("[data-ac-results]")) ||
      (wrapper && wrapper.querySelector(".search-autocomplete-results-slot"));

    if (host) {
      if (slot && host.parentElement !== slot.parentElement) {
        (slot.parentElement || wrapper).appendChild(host);
      } else if (wrapper && !wrapper.contains(host)) {
        wrapper.appendChild(host);
      }
      host.id = id;
      return host;
    }

    host = document.createElement("div");
    host.id = id;
    host.hidden = true;
    host.setAttribute("hidden", "hidden");
    if (slot) {
      slot.replaceWith(host);
    } else if (wrapper) {
      wrapper.appendChild(host);
    } else {
      document.body.appendChild(host);
    }
    return host;
  }

  function showHost(host) {
    if (!host) return;
    host.hidden = false;
    host.removeAttribute("hidden");
    host.style.display = "";
  }

  function clearHost(host) {
    if (!host) return;
    host.innerHTML = "";
    host.hidden = true;
    host.setAttribute("hidden", "hidden");
  }

  function clearAllResults() {
    ["search-autocomplete-results", "changelist-autocomplete-results"].forEach(function (id) {
      clearHost(document.getElementById(id));
    });
    document.querySelectorAll("[data-ac-results]").forEach(clearHost);
  }

  function highlightTableRow(code) {
    if (!code) return;
    var needle = String(code).toLowerCase();
    var rows = document.querySelectorAll(
      "#result_list tbody tr, [data-uc-card], [data-uc-wrap] article"
    );
    var match = null;
    rows.forEach(function (row) {
      row.classList.remove("search-row-highlight");
      var text = (row.textContent || "").toLowerCase();
      if (!match && text.indexOf(needle) >= 0) match = row;
    });
    if (!match) return;
    match.classList.add("search-row-highlight");
    try {
      match.scrollIntoView({ block: "center", behavior: "smooth" });
    } catch (err) {
      match.scrollIntoView(true);
    }
  }

  function openItem(item) {
    var href = item.getAttribute("href");
    var code = item.getAttribute("data-project-code") || "";
    clearAllResults();
    if (!href) return;
    if (window.TwoosSpa && typeof window.TwoosSpa.go === "function") {
      window.TwoosSpa.go(href, item);
      window.setTimeout(function () {
        highlightTableRow(code);
      }, 250);
      window.setTimeout(function () {
        highlightTableRow(code);
      }, 600);
      return;
    }
    window.location.href = href;
  }

  function isUserChangelist() {
    return /\/admin\/(auth|users)\/user\/?$/.test(window.location.pathname || "");
  }

  function findSearchInputs() {
    var list = [];
    var sidebar = document.getElementById("searchbar");
    var changelist = document.getElementById("changelist-searchbar");
    var extra = document.querySelectorAll(
      "#changelist-search input[name=q], input[data-project-autocomplete='1']"
    );
    if (sidebar) list.push(sidebar);
    if (changelist) list.push(changelist);
    extra.forEach(function (el) {
      if (list.indexOf(el) === -1) list.push(el);
    });
    return list;
  }

  function bindSearch(input) {
    if (!input || typeof htmx === "undefined") return;

    if (isUserChangelist() && input.id === "changelist-searchbar") {
      input.setAttribute("placeholder", "E-mail, nom, téléphone…");
      input.removeAttribute("hx-get");
      input.removeAttribute("data-project-autocomplete");
      return;
    }

    if (bound.has(input) && input.getAttribute("hx-get") === ENDPOINT) {
      return;
    }

    var wrapper =
      input.closest(".search-autocomplete-wrap") ||
      input.closest("#changelist-search") ||
      input.closest("[data-sidebar-search]") ||
      input.closest("#toolbar") ||
      input.closest(".relative") ||
      input.parentElement;

    if (wrapper) wrapper.classList.add("search-autocomplete-wrap");

    var host = ensureResultsHost(input, wrapper);
    var targetSel = "#" + host.id;

    input.setAttribute("autocomplete", "off");
    if (!input.getAttribute("name")) input.setAttribute("name", "q");
    if (
      !input.getAttribute("placeholder") ||
      /type to search|search apps/i.test(input.getAttribute("placeholder") || "")
    ) {
      input.setAttribute("placeholder", "1ʳᵉ lettre (ex. A, D…)");
    }

    input.setAttribute("hx-get", ENDPOINT);
    input.setAttribute(
      "hx-trigger",
      "input changed delay:180ms, keyup changed delay:180ms"
    );
    input.setAttribute("hx-target", targetSel);
    input.setAttribute("hx-swap", "outerHTML");
    input.removeAttribute("hx-include");
    input.dataset.projectAutocomplete = "1";

    // Keep q param = full typed value; tell server which results node to retarget.
    input.addEventListener("htmx:configRequest", function (event) {
      var detail = event.detail || {};
      detail.parameters = detail.parameters || {};
      detail.parameters.q = input.value || "";
      detail.parameters.target_id = host.id;
    });

    input.addEventListener("htmx:afterOnLoad", function () {
      var next = document.getElementById(host.id);
      if (!next) return;
      if (!String(input.value || "").trim()) {
        clearHost(next);
        return;
      }
      showHost(next);
    });

    input.addEventListener("input", function () {
      if (!String(input.value || "").trim()) {
        clearHost(document.getElementById(host.id));
      }
    });

    htmx.process(input);
    bound.add(input);

    var form = input.closest("form");
    if (form && !form.dataset.htmxAutocompleteSubmit) {
      form.dataset.htmxAutocompleteSubmit = "1";
      form.addEventListener("submit", function (event) {
        var results = document.getElementById(host.id);
        var first = results && results.querySelector("a.search-autocomplete-item[href]");
        if (!first) return;
        event.preventDefault();
        openItem(first);
      });
    }
  }

  function bindAll() {
    findSearchInputs().forEach(bindSearch);
  }

  function destroy() {
    if (onDocClick) document.removeEventListener("click", onDocClick, true);
    if (onKey) document.removeEventListener("keydown", onKey, true);
    if (onSpa) {
      document.removeEventListener("twoos:spa-ready", onSpa);
      document.removeEventListener("htmx:afterSwap", onSpa);
      document.removeEventListener("htmx:afterSettle", onSpa);
    }
    clearAllResults();
  }

  ready(function () {
    bindAll();

    onDocClick = function (event) {
      var item =
        event.target.closest && event.target.closest("a.search-autocomplete-item[href]");
      if (item) {
        event.preventDefault();
        event.stopImmediatePropagation();
        openItem(item);
        return;
      }
      var wraps = document.querySelectorAll(".search-autocomplete-wrap");
      var inside = false;
      wraps.forEach(function (wrap) {
        if (wrap.contains(event.target)) inside = true;
      });
      if (!inside) clearAllResults();
    };

    onKey = function (event) {
      if (event.key === "Escape") clearAllResults();
    };

    onSpa = function () {
      bindAll();
    };

    document.addEventListener("click", onDocClick, true);
    document.addEventListener("keydown", onKey, true);
    document.addEventListener("twoos:spa-ready", onSpa);
    document.addEventListener("htmx:afterSwap", onSpa);
    document.addEventListener("htmx:afterSettle", onSpa);
  });

  window.__projectSearchAc = { destroy: destroy, bindAll: bindAll };
})();
