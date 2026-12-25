/**
 * Plans AutoCAD add/change: submit via fetch (multipart OK), then SPA list refresh.
 */
(function () {
  function onPlanAutocadPage() {
    return /\/admin\/projects\/planautocaddossier\/(add\/?|\d+\/(change|modifier-row)\/?)/.test(
      window.location.pathname
    );
  }

  function changelistUrl() {
    return "/admin/projects/planautocaddossier/";
  }

  function showToast(message, isError) {
    var old = document.getElementById("pac-toast");
    if (old) old.remove();
    var el = document.createElement("div");
    el.id = "pac-toast";
    el.setAttribute("role", "status");
    el.className =
      "fixed bottom-4 left-1/2 z-[2147483001] -translate-x-1/2 rounded-lg px-4 py-2.5 text-sm font-semibold text-white shadow-lg " +
      (isError ? "bg-red-600" : "bg-primary-700");
    el.textContent = message;
    document.body.appendChild(el);
    window.setTimeout(function () {
      if (el.parentNode) el.remove();
    }, 3200);
  }

  function goChangelist() {
    var url = changelistUrl();
    if (window.TwoosSpa && typeof window.TwoosSpa.navigateAdmin === "function") {
      window.TwoosSpa.navigateAdmin(url, null);
      return;
    }
    window.location.href = url;
  }

  function submitAjax(form, submitter) {
    var fd = new FormData(form);
    if (submitter && submitter.name) {
      fd.append(submitter.name, submitter.value || "");
    }
    var action = form.getAttribute("action") || window.location.href;
    action = action.replace(/\/modifier-row\/?/, "/change/");
    var buttons = form.querySelectorAll(
      'button[type="submit"], input[type="submit"]'
    );
    buttons.forEach(function (b) {
      b.disabled = true;
    });

    fetch(action, {
      method: "POST",
      body: fd,
      credentials: "same-origin",
      headers: {
        "X-Requested-With": "XMLHttpRequest",
        Accept: "application/json",
      },
    })
      .then(function (res) {
        var ct = res.headers.get("content-type") || "";
        if (ct.indexOf("application/json") >= 0) {
          return res.json().then(function (data) {
            return { okHttp: res.ok, data: data };
          });
        }
        return {
          okHttp: res.ok,
          data: { ok: res.ok, message: res.ok ? "Enregistré." : "Erreur." },
        };
      })
      .then(function (result) {
        if (result.data && result.data.ok) {
          showToast(result.data.message || "Enregistré.", false);
          goChangelist();
          return;
        }
        var msg =
          (result.data && result.data.message) || "Enregistrement impossible.";
        showToast(msg, true);
        if (result.data && result.data.redirect) {
          window.setTimeout(function () {
            window.location.href = result.data.redirect;
          }, 900);
          return;
        }
        buttons.forEach(function (b) {
          b.disabled = false;
        });
      })
      .catch(function () {
        showToast("Erreur réseau lors de l'enregistrement.", true);
        buttons.forEach(function (b) {
          b.disabled = false;
        });
      });
  }

  document.addEventListener(
    "click",
    function (ev) {
      if (ev.button !== 0 || !onPlanAutocadPage()) return;
      var btn =
        ev.target.closest &&
        ev.target.closest(
          'button[type="submit"], input[type="submit"], button[name="_save"]'
        );
      if (!btn) return;
      var form = btn.form || btn.closest("form");
      if (!form) return;

      ev.preventDefault();
      ev.stopImmediatePropagation();

      var project = form.querySelector('[name="project"]');
      if (project && !project.value) {
        showToast("Choisissez un projet.", true);
        return;
      }
      // New DWG files use the same progress dialog as the other document forms.
      if (btn.name) {
        var hidden = form.querySelector(
          'input[type="hidden"][data-spa-submit="' + btn.name + '"]'
        );
        if (!hidden) {
          hidden = document.createElement("input");
          hidden.type = "hidden";
          hidden.name = btn.name;
          hidden.setAttribute("data-spa-submit", btn.name);
          form.appendChild(hidden);
        }
        hidden.value = btn.value || "";
      }
      if (window.TwoosUpload && window.TwoosUpload.send(form)) {
        return;
      }
      submitAjax(form, btn);
    },
    true
  );
})();
