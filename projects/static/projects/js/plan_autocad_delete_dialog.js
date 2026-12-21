/**
 * Plans AutoCAD changelist delete — same UX as users (dialog + AJAX JSON).
 * Unfold row-action menus are portaled outside <tr>, so rows are found by object id.
 */
(function () {
  var pendingUrl = "";
  var pendingRow = null;
  var deleting = false;

  function qs(sel, root) {
    return (root || document).querySelector(sel);
  }

  function getCookie(name) {
    var match = document.cookie.match(new RegExp("(?:^|; )" + name + "=([^;]*)"));
    return match ? decodeURIComponent(match[1]) : "";
  }

  function csrfToken() {
    var input = qs("#plan-autocad-delete-dialog-form input[name=csrfmiddlewaretoken]");
    if (input && input.value) return input.value;
    var any = qs('input[name="csrfmiddlewaretoken"]');
    if (any && any.value) return any.value;
    return getCookie("csrftoken");
  }

  function showToast(message, isError) {
    var old = qs("#pac-toast");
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

  function objectIdFromUrl(url) {
    var m = (url || "").match(/\/planautocaddossier\/(\d+)\//);
    return m ? m[1] : "";
  }

  function findRowByObjectId(objectId) {
    if (!objectId) return null;
    var links = document.querySelectorAll(
      'a[href*="/planautocaddossier/' + objectId + '/"]'
    );
    for (var i = 0; i < links.length; i++) {
      var row = links[i].closest("tr");
      if (row && row.closest("#result_list, table")) return row;
    }
    // Fallback: data attribute / id on row
    return (
      qs("#result_list tr[data-object-id='" + objectId + "']") ||
      qs("tr[data-object-pk='" + objectId + "']")
    );
  }

  function closeDeleteDialog() {
    var box = qs("#plan-autocad-delete-dialog");
    if (!box) return;
    box.classList.add("hidden");
    box.classList.remove("flex");
    box.hidden = true;
    box.setAttribute("hidden", "hidden");
  }

  function openDeleteDialog(url, label, row) {
    var box = qs("#plan-autocad-delete-dialog");
    if (!box) {
      showToast("Dialogue de suppression introuvable.", true);
      return;
    }
    pendingUrl = url;
    pendingRow = row || findRowByObjectId(objectIdFromUrl(url));

    var nameEl = qs("#plan-autocad-delete-dialog-name");
    var form = qs("#plan-autocad-delete-dialog-form");
    var confirmBtn = qs("#plan-autocad-delete-dialog-confirm");

    if (nameEl) nameEl.textContent = label || "ce projet";
    if (form) {
      form.setAttribute("action", url);
      form.action = url;
      var csrfInput = form.querySelector("input[name=csrfmiddlewaretoken]");
      var token = csrfToken();
      if (csrfInput && token) csrfInput.value = token;
    }
    if (confirmBtn) {
      confirmBtn.setAttribute("data-delete-url", url);
      confirmBtn.disabled = false;
    }

    box.removeAttribute("hidden");
    box.hidden = false;
    box.classList.remove("hidden");
    box.classList.add("flex");
  }

  function removeRow(row, objectId) {
    var target = row || findRowByObjectId(objectId);
    if (!target || !target.parentNode) {
      // Soft refresh list via SPA if row not found.
      if (window.TwoosSpa && window.TwoosSpa.navigateAdmin) {
        window.TwoosSpa.navigateAdmin(
          "/admin/projects/planautocaddossier/",
          null
        );
      } else {
        window.location.reload();
      }
      return;
    }
    target.classList.add("opacity-0", "transition");
    window.setTimeout(function () {
      if (target.parentNode) target.remove();
    }, 200);
  }

  function doDelete(url) {
    if (!url || deleting) return;
    deleting = true;

    var confirmBtn = qs("#plan-autocad-delete-dialog-confirm");
    if (confirmBtn) confirmBtn.disabled = true;

    var token = csrfToken();
    var body = new URLSearchParams();
    body.set("csrfmiddlewaretoken", token);
    body.set("post", "yes");

    var objectId = objectIdFromUrl(url);
    var row = pendingRow || findRowByObjectId(objectId);

    fetch(url, {
      method: "POST",
      headers: {
        "Content-Type": "application/x-www-form-urlencoded;charset=UTF-8",
        "X-CSRFToken": token,
        "X-Requested-With": "XMLHttpRequest",
        Accept: "application/json",
      },
      body: body.toString(),
      credentials: "same-origin",
    })
      .then(function (res) {
        return res.json().then(function (data) {
          return { okHttp: res.ok, data: data };
        });
      })
      .then(function (result) {
        closeDeleteDialog();
        if (result.data && result.data.ok) {
          removeRow(row, (result.data && result.data.id) || objectId);
          showToast(result.data.message || "Plans AutoCAD supprimés.", false);
        } else {
          showToast(
            (result.data && result.data.message) || "Suppression impossible.",
            true
          );
        }
      })
      .catch(function () {
        closeDeleteDialog();
        showToast("Erreur réseau lors de la suppression.", true);
      })
      .finally(function () {
        deleting = false;
        pendingRow = null;
        pendingUrl = "";
        if (confirmBtn) confirmBtn.disabled = false;
      });
  }

  function rowLabel(row, url) {
    var target = row || findRowByObjectId(objectIdFromUrl(url));
    if (!target) return "";
    var cells = target.querySelectorAll("td");
    var parts = [];
    for (var i = 0; i < Math.min(cells.length, 2); i++) {
      var t = (cells[i].textContent || "").trim().replace(/\s+/g, " ");
      if (t) parts.push(t);
    }
    return parts.join(" — ");
  }

  function isDeleteActionLink(el) {
    if (!el || !el.getAttribute) return false;
    var href = el.getAttribute("href") || "";
    return href.indexOf("/supprimer-row/") >= 0;
  }

  document.addEventListener(
    "click",
    function (ev) {
      var t = ev.target;
      if (!t || !t.closest) return;

      if (t.closest("[data-pac-delete-close]")) {
        ev.preventDefault();
        closeDeleteDialog();
        return;
      }

      if (t.closest("#plan-autocad-delete-dialog-confirm")) {
        ev.preventDefault();
        var btn = t.closest("#plan-autocad-delete-dialog-confirm");
        doDelete((btn && btn.getAttribute("data-delete-url")) || pendingUrl);
        return;
      }

      var link = t.closest("a[href]");
      if (!link || !isDeleteActionLink(link)) return;

      ev.preventDefault();
      ev.stopImmediatePropagation();
      var href = link.getAttribute("href");
      var row = link.closest("tr") || findRowByObjectId(objectIdFromUrl(href));
      openDeleteDialog(href, rowLabel(row, href), row);
    },
    true
  );

  document.addEventListener("keydown", function (ev) {
    if (ev.key === "Escape") closeDeleteDialog();
  });
})();
