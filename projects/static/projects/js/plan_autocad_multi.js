/**
 * Plans AutoCAD: multi-select → one DWG per inline row (so every file is saved).
 */
(function () {
  var PREFIX = "documents";

  function totalFormsEl() {
    return document.getElementById("id_" + PREFIX + "-TOTAL_FORMS");
  }

  function inlineGroup() {
    return (
      document.getElementById(PREFIX + "-group") ||
      document.querySelector(".js-inline-admin-formset[id*='" + PREFIX + "']") ||
      document.querySelector(".inline-group")
    );
  }

  function emptyRow() {
    var group = inlineGroup();
    if (!group) return null;
    return (
      group.querySelector("tr.empty-form") ||
      group.querySelector(".empty-form") ||
      document.getElementById(PREFIX + "-empty")
    );
  }

  function updateDisplay(input) {
    var wrap = input.closest("label") || input.closest("td") || input.parentElement;
    if (!wrap) return;
    var text = wrap.querySelector('input[type="text"][disabled]');
    if (!text) return;
    var n = input.files ? input.files.length : 0;
    if (!n) {
      text.value = "Choose file to upload";
      return;
    }
    var names = [];
    for (var i = 0; i < n; i++) names.push(input.files[i].name);
    text.value = n === 1 ? names[0] : n + " fichiers : " + names.join(", ");
  }

  function setSingleFile(input, file) {
    var dt = new DataTransfer();
    dt.items.add(file);
    input.files = dt.files;
    updateDisplay(input);
  }

  function fileInputs() {
    return Array.prototype.slice
      .call(
        document.querySelectorAll(
          'input[type="file"][name^="' + PREFIX + '-"][name$="-fichier"]'
        )
      )
      .filter(function (inp) {
        return (inp.name || "").indexOf("__prefix__") < 0;
      });
  }

  function addEmptyRow() {
    var totalEl = totalFormsEl();
    var empty = emptyRow();
    if (!totalEl || !empty) return null;

    var index = parseInt(totalEl.value, 10);
    if (isNaN(index)) index = fileInputs().length;

    var neo = empty.cloneNode(true);
    neo.classList.remove("empty-form");
    neo.style.display = "";
    neo.removeAttribute("id");

    // Replace __prefix__ in attributes and HTML.
    neo.querySelectorAll("*").forEach(function (node) {
      Array.prototype.slice.call(node.attributes || []).forEach(function (attr) {
        if (attr.value && attr.value.indexOf("__prefix__") >= 0) {
          node.setAttribute(
            attr.name,
            attr.value.split("__prefix__").join(String(index))
          );
        }
      });
    });
    if (neo.innerHTML.indexOf("__prefix__") >= 0) {
      neo.innerHTML = neo.innerHTML.split("__prefix__").join(String(index));
    }

    empty.parentNode.insertBefore(neo, empty);
    totalEl.value = String(index + 1);

    // Notify listeners (Unfold / django admin).
    document.dispatchEvent(
      new CustomEvent("formset:added", { detail: { formsetName: PREFIX }, bubbles: true })
    );

    var input = neo.querySelector(
      'input[type="file"][name="' + PREFIX + "-" + index + '-fichier"]'
    );
    return input;
  }

  function splitFiles(sourceInput) {
    if (!sourceInput.files || sourceInput.files.length <= 1) {
      updateDisplay(sourceInput);
      return;
    }

    var files = Array.prototype.slice.call(sourceInput.files);
    setSingleFile(sourceInput, files[0]);

    for (var i = 1; i < files.length; i++) {
      var newInput = addEmptyRow();
      if (!newInput) {
        // Fallback: keep remaining files on the original multi input.
        var dt = new DataTransfer();
        for (var j = 0; j < files.length; j++) dt.items.add(files[j]);
        sourceInput.files = dt.files;
        sourceInput.multiple = true;
        updateDisplay(sourceInput);
        return;
      }
      enableMultiOn(newInput);
      setSingleFile(newInput, files[i]);
    }
  }

  function enableMultiOn(input) {
    if (!input || input.type !== "file") return;
    var name = input.getAttribute("name") || "";
    if (!/-fichier$/.test(name) || name.indexOf("__prefix__") >= 0) return;
    var row = input.closest("tr") || input.closest(".form-row");
    if (row && row.querySelector('a[href*="plans_autocad"], a[href*="/media/"]')) {
      return;
    }
    input.multiple = true;
    input.setAttribute("multiple", "multiple");
    if (!input.getAttribute("accept")) {
      input.setAttribute("accept", ".dwg,application/acad,image/vnd.dwg");
    }
    if (!input.dataset.multiBound) {
      input.dataset.multiBound = "1";
      input.addEventListener("change", function () {
        splitFiles(input);
      });
    }
  }

  function enableAll(root) {
    (root || document)
      .querySelectorAll('input[type="file"][name^="' + PREFIX + '-"][name$="-fichier"]')
      .forEach(enableMultiOn);
  }

  document.addEventListener("DOMContentLoaded", function () {
    enableAll(document);
  });
  document.addEventListener("formset:added", function (event) {
    enableAll(event.target || document);
  });
})();
