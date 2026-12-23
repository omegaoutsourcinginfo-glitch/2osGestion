/**
 * Confirm Oui/Non before deleting an admin inline row.
 * Works after SPA swaps without a full page refresh.
 */
(function () {
  if (window.__inlineDeleteConfirm && typeof window.__inlineDeleteConfirm.destroy === "function") {
    window.__inlineDeleteConfirm.destroy();
  }

  var DIALOG_ID = "inline-delete-confirm-dialog";
  var pending = null;
  var onDocClick = null;
  var onKey = null;
  var onSpa = null;
  var yesBound = false;

  function qs(sel, root) {
    return (root || document).querySelector(sel);
  }

  function ensureDialog() {
    var box = document.getElementById(DIALOG_ID);
    if (!box) {
      box = document.createElement("div");
      box.id = DIALOG_ID;
      box.className = "fixed inset-0 hidden items-center justify-center p-4";
      box.style.zIndex = "2147483002";
      box.setAttribute("role", "dialog");
      box.setAttribute("aria-modal", "true");
      box.setAttribute("hidden", "hidden");
      box.innerHTML =
        '<div class="absolute inset-0 bg-base-900/55" data-idc-close></div>' +
        '<div class="relative z-[1] w-full max-w-sm rounded-2xl border border-base-200 bg-white p-5 shadow-xl dark:border-base-700 dark:bg-base-900">' +
        '<h2 class="m-0 text-[1.05rem] font-extrabold text-font-important-light dark:text-font-important-dark">Supprimer cet élément ?</h2>' +
        '<p class="mt-2.5 mb-0 text-[0.88rem] leading-snug text-base-500 dark:text-base-400">Confirmez avec <strong>Oui</strong> ou annulez avec <strong>Non</strong>.</p>' +
        '<div class="mt-5 flex justify-end gap-2">' +
        '<button type="button" class="inline-flex h-9 items-center rounded-lg border border-base-200 bg-white px-3.5 text-[0.84rem] font-semibold text-base-700 hover:bg-base-50 dark:border-base-600 dark:bg-base-800 dark:text-base-200" data-idc-close>Non</button>' +
        '<button type="button" data-idc-yes class="inline-flex h-9 items-center rounded-lg border-0 bg-red-600 px-3.5 text-[0.84rem] font-bold text-white hover:bg-red-700">Oui</button>' +
        "</div></div>";
      document.body.appendChild(box);
    } else if (box.parentElement !== document.body) {
      document.body.appendChild(box);
    }

    if (!yesBound) {
      yesBound = true;
      box.addEventListener("click", function (ev) {
        if (ev.target.closest("[data-idc-yes]")) {
          ev.preventDefault();
          var action = pending;
          closeDialog();
          if (action) applyDelete(action);
        }
      });
    }
    return box;
  }

  function openDialog(action) {
    pending = action;
    var box = ensureDialog();
    box.hidden = false;
    box.removeAttribute("hidden");
    box.classList.remove("hidden");
    box.classList.add("flex");
  }

  function closeDialog() {
    pending = null;
    var box = document.getElementById(DIALOG_ID);
    if (!box) return;
    box.classList.add("hidden");
    box.classList.remove("flex");
    box.hidden = true;
    box.setAttribute("hidden", "hidden");
  }

  function findGroup(el) {
    return (
      el.closest("tbody.form-group") ||
      el.closest(".form-group") ||
      el.closest(".inline-related")
    );
  }

  function findDeleteCheckbox(el) {
    var group = findGroup(el);
    if (group) {
      var input =
        group.querySelector("input[name$='-DELETE']") ||
        group.querySelector("input.delete") ||
        group.querySelector("[data-inline-delete-field] input[type=checkbox]");
      if (input) return input;
    }
    var cell = el.closest("td") || el.parentElement;
    if (!cell) return null;
    return (
      cell.querySelector("input[name$='-DELETE']") ||
      cell.querySelector("input.delete") ||
      cell.querySelector("input[type=checkbox]")
    );
  }

  function setDeletedVisual(group, on) {
    if (!group) return;
    var formRow = group.querySelector(":scope > tr.form-row");
    var formDelete = group.querySelector(":scope > tr.form-delete");
    if (on) {
      group.setAttribute("data-idc-deleted", "1");
      if (formRow) {
        formRow.style.display = "none";
      }
      if (formDelete) {
        formDelete.classList.remove("hidden");
        formDelete.style.display = "table-row";
      }
    } else {
      group.removeAttribute("data-idc-deleted");
      if (formRow) {
        formRow.style.display = "";
      }
      if (formDelete) {
        formDelete.classList.add("hidden");
        formDelete.style.display = "";
      }
    }
  }

  function removeEmptyRow(btn) {
    var rowToDelete = findGroup(btn);
    if (!rowToDelete) return;

    var formset = btn.closest(".formset");
    var formsetWrapper = btn.closest(".formset-wrapper");
    if (!formset || !formsetWrapper) {
      rowToDelete.remove();
      return;
    }

    var options = {};
    try {
      options = JSON.parse(formset.getAttribute("data-inline-formset") || "{}").options || {};
    } catch (e) {
      options = {};
    }

    var minNumForms = formsetWrapper.querySelector(
      "input[type=hidden][name$='MIN_NUM_FORMS']"
    );
    var totalForms = formsetWrapper.querySelector(
      "input[type=hidden][name$='TOTAL_FORMS']"
    );
    var maxNumForms = formsetWrapper.querySelector(
      "input[type=hidden][name$='MAX_NUM_FORMS']"
    );

    if (
      totalForms &&
      minNumForms &&
      parseInt(totalForms.value, 10) === parseInt(minNumForms.value, 10)
    ) {
      return;
    }

    var prefix = options.prefix || "";
    var reindex = false;
    formset.querySelectorAll(":scope > .form-group:not(.empty-form)").forEach(function (row, index) {
      if (rowToDelete.isSameNode(row)) {
        reindex = true;
        return;
      }
      if (!reindex || !prefix) return;
      var content = row.querySelector(":scope > .form-row");
      if (content) {
        content.innerHTML = content.innerHTML.split(prefix + "-" + index).join(
          prefix + "-" + (index - 1)
        );
      }
      var nested = row.querySelector(":scope .form-nested");
      if (nested) {
        nested.innerHTML = nested.innerHTML.split(prefix + "-" + index).join(
          prefix + "-" + (index - 1)
        );
      }
    });

    rowToDelete.remove();

    if (totalForms) {
      totalForms.value = String(
        formset.querySelectorAll(":scope > .form-group:not(.empty-form)").length
      );
    }

    if (
      totalForms &&
      maxNumForms &&
      parseInt(totalForms.value, 10) < parseInt(maxNumForms.value, 10)
    ) {
      var addRow = formset.querySelector(".add-row");
      if (addRow) addRow.classList.remove("hidden");
    }

    document.dispatchEvent(
      new CustomEvent("formset:removed", {
        detail: { formsetName: prefix },
      })
    );
  }

  function applyDelete(action) {
    if (!action) return;
    if (action.type === "check" && action.checkbox) {
      action.checkbox.checked = true;
      action.checkbox.dispatchEvent(new Event("input", { bubbles: true }));
      action.checkbox.dispatchEvent(new Event("change", { bubbles: true }));
      setDeletedVisual(findGroup(action.checkbox), true);
      return;
    }
    if (action.type === "empty" && action.btn) {
      removeEmptyRow(action.btn);
    }
  }

  function undoDelete(checkbox) {
    if (!checkbox) return;
    checkbox.checked = false;
    checkbox.dispatchEvent(new Event("input", { bubbles: true }));
    checkbox.dispatchEvent(new Event("change", { bubbles: true }));
    setDeletedVisual(findGroup(checkbox), false);
  }

  function onYesNoDeleteClick(ev) {
    var dialog = document.getElementById(DIALOG_ID);

    var closeEl = ev.target.closest("[data-idc-close]");
    if (closeEl && dialog && dialog.contains(closeEl)) {
      ev.preventDefault();
      closeDialog();
      return;
    }

    var undo = ev.target.closest("[data-inline-delete-undo]");
    if (undo) {
      var undoCb = findDeleteCheckbox(undo);
      if (undoCb) {
        ev.preventDefault();
        ev.stopPropagation();
        if (typeof ev.stopImmediatePropagation === "function") {
          ev.stopImmediatePropagation();
        }
        undoDelete(undoCb);
      }
      return;
    }

    var btn =
      ev.target.closest("[data-inline-delete-btn]") ||
      ev.target.closest(".delete-template");

    // Legacy Unfold label wrapping the DELETE checkbox
    if (!btn) {
      var label = ev.target.closest("label");
      if (label) {
        var legacyCb =
          label.querySelector("input.delete, input[name$='-DELETE']") ||
          (label.getAttribute("for") &&
            document.getElementById(label.getAttribute("for")));
        if (
          legacyCb &&
          legacyCb.matches &&
          legacyCb.matches("input.delete, input[name$='-DELETE'], input[type=checkbox]")
        ) {
          if (legacyCb.name && /DELETE$/.test(legacyCb.name)) {
            ev.preventDefault();
            ev.stopPropagation();
            if (typeof ev.stopImmediatePropagation === "function") {
              ev.stopImmediatePropagation();
            }
            if (legacyCb.checked) {
              undoDelete(legacyCb);
            } else {
              openDialog({ type: "check", checkbox: legacyCb });
            }
            return;
          }
        }
      }
      return;
    }

    ev.preventDefault();
    ev.stopPropagation();
    if (typeof ev.stopImmediatePropagation === "function") {
      ev.stopImmediatePropagation();
    }

    var checkbox = findDeleteCheckbox(btn);
    if (checkbox) {
      if (checkbox.checked) {
        undoDelete(checkbox);
        return;
      }
      openDialog({ type: "check", checkbox: checkbox });
      return;
    }

    openDialog({ type: "empty", btn: btn });
  }

  function bind() {
    onDocClick = onYesNoDeleteClick;
    onKey = function (ev) {
      if (ev.key === "Escape") closeDialog();
    };
    onSpa = function () {
      ensureDialog();
      // Restore visual state for already-checked DELETE boxes after SPA swap
      document.querySelectorAll("input[name$='-DELETE']:checked").forEach(function (cb) {
        setDeletedVisual(findGroup(cb), true);
      });
    };
    document.addEventListener("click", onDocClick, true);
    document.addEventListener("keydown", onKey, true);
    document.addEventListener("twoos:spa-ready", onSpa);
    document.addEventListener("htmx:afterSwap", onSpa);
  }

  function destroy() {
    if (onDocClick) document.removeEventListener("click", onDocClick, true);
    if (onKey) document.removeEventListener("keydown", onKey, true);
    if (onSpa) {
      document.removeEventListener("twoos:spa-ready", onSpa);
      document.removeEventListener("htmx:afterSwap", onSpa);
    }
    yesBound = false;
    closeDialog();
  }

  bind();
  // Unfold loads this script in <head>, before <body> exists.
  if (document.body) {
    ensureDialog();
  } else {
    document.addEventListener("DOMContentLoaded", ensureDialog, { once: true });
  }

  window.__inlineDeleteConfirm = {
    destroy: destroy,
  };
})();
