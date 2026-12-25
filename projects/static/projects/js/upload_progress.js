/**
 * Upload progress dialog for admin forms that send files.
 * required_fields.js calls TwoosUpload.send(form) instead of a native submit.
 */
(function () {
  if (window.TwoosUpload) return;

  var MB = 1024 * 1024;
  var active = null;

  function pickedFiles(form) {
    var files = [];
    form.querySelectorAll('input[type="file"]').forEach(function (input) {
      if (input.disabled || !input.name || input.name.indexOf("__prefix__") >= 0) return;
      Array.prototype.push.apply(files, input.files || []);
    });
    return files;
  }

  function formatSize(bytes) {
    if (bytes < MB) return Math.max(1, Math.round(bytes / 1024)) + " Ko";
    return (bytes / MB).toFixed(1).replace(".", ",") + " Mo";
  }

  function formatDuration(seconds) {
    var s = Math.max(1, Math.round(seconds));
    if (s < 60) return s + " s";
    return Math.floor(s / 60) + " min " + (s % 60) + " s";
  }

  function make(tag, className, text) {
    var el = document.createElement(tag);
    if (className) el.className = className;
    if (text) el.textContent = text;
    return el;
  }

  function buildDialog(files) {
    var overlay = make(
      "div",
      "fixed inset-0 z-[2147483000] flex items-center justify-center bg-base-900/60 p-4"
    );
    overlay.id = "twoos-upload";
    overlay.setAttribute("role", "dialog");
    overlay.setAttribute("aria-modal", "true");
    overlay.setAttribute("aria-labelledby", "twoos-upload-title");

    var card = make(
      "div",
      "w-full max-w-md rounded-xl border border-base-200 bg-white p-6 shadow-2xl dark:border-base-700 dark:bg-base-900"
    );

    var head = make("div", "flex items-center gap-3");
    var icon = make(
      "span",
      "material-symbols-outlined flex h-11 w-11 shrink-0 items-center justify-center rounded-full bg-primary-100 text-primary-700",
      "cloud_upload"
    );
    var headText = make("div", "min-w-0 grow");
    var title = make(
      "p",
      "m-0 text-base font-semibold text-base-900 dark:text-base-100",
      "Envoi en cours…"
    );
    title.id = "twoos-upload-title";
    var subtitle = make(
      "p",
      "m-0 text-sm text-base-500",
      files.length + (files.length > 1 ? " fichiers" : " fichier")
    );
    headText.append(title, subtitle);
    var percent = make(
      "span",
      "text-2xl font-bold tabular-nums text-primary-700 dark:text-primary-400",
      "0 %"
    );
    head.append(icon, headText, percent);

    var list = make("ul", "m-0 mt-4 max-h-32 list-none overflow-y-auto p-0");
    files.forEach(function (file) {
      var item = make("li", "flex items-center justify-between gap-3 py-1 text-sm");
      item.append(
        make("span", "min-w-0 truncate text-base-700 dark:text-base-300", file.name),
        make("span", "shrink-0 tabular-nums text-base-400", formatSize(file.size))
      );
      list.appendChild(item);
    });

    var track = make(
      "div",
      "mt-4 h-2.5 w-full overflow-hidden rounded-full bg-base-100 dark:bg-base-800"
    );
    track.setAttribute("role", "progressbar");
    track.setAttribute("aria-valuemin", "0");
    track.setAttribute("aria-valuemax", "100");
    var bar = make("div", "h-full rounded-full bg-primary-600 transition-all duration-300");
    bar.style.width = "0%";
    track.appendChild(bar);

    var meta = make("div", "mt-2 flex justify-between gap-3 text-xs tabular-nums text-base-500");
    var sent = make("span", "", "");
    var remaining = make("span", "", "");
    meta.append(sent, remaining);

    var actions = make("div", "mt-5 flex justify-end gap-2");
    var cancel = make(
      "button",
      "cursor-pointer rounded-md border border-base-200 bg-white px-4 py-2 text-sm font-semibold text-base-700 dark:border-base-700 dark:bg-base-900 dark:text-base-200",
      "Annuler"
    );
    cancel.type = "button";
    actions.appendChild(cancel);

    card.append(head, list, track, meta, actions);
    overlay.appendChild(card);
    document.body.appendChild(overlay);
    cancel.focus();

    return {
      overlay: overlay,
      icon: icon,
      title: title,
      subtitle: subtitle,
      percent: percent,
      track: track,
      bar: bar,
      sent: sent,
      remaining: remaining,
      cancel: cancel,
    };
  }

  function setProgress(ui, value) {
    ui.bar.style.width = value + "%";
    ui.percent.textContent = value + " %";
    ui.track.setAttribute("aria-valuenow", String(value));
  }

  function showError(ui, message) {
    active = null;
    ui.icon.textContent = "error";
    ui.icon.classList.remove("bg-primary-100", "text-primary-700");
    ui.icon.classList.add("bg-red-100", "text-red-600");
    ui.bar.classList.remove("bg-primary-600", "animate-pulse");
    ui.bar.classList.add("bg-red-500");
    ui.title.textContent = "Échec de l'envoi";
    ui.subtitle.textContent = message;
    ui.remaining.textContent = "";
    ui.cancel.textContent = "Fermer";
    ui.cancel.classList.remove("hidden");
    ui.cancel.onclick = function () {
      ui.overlay.remove();
    };
  }

  /** Render the page Django returned (form errors) without sending the files again. */
  function showPage(html, url) {
    window.history.replaceState(null, "", url);
    document.open();
    document.write(html);
    document.close();
  }

  function send(form) {
    if ((form.getAttribute("enctype") || "").toLowerCase() !== "multipart/form-data") {
      return false;
    }
    var files = pickedFiles(form);
    if (!files.length) return false;
    if (active) return true;

    var data = new FormData(form);
    var url = form.getAttribute("action") || window.location.href.split("#")[0];
    // Modifier opens .../modifier-row/; posting there used to discard the files.
    url = url.replace(/\/modifier-row\/?/, "/change/");
    var ui = buildDialog(files);
    var xhr = new XMLHttpRequest();
    var started = Date.now();
    active = xhr;

    xhr.upload.onprogress = function (event) {
      if (!event.lengthComputable) return;
      var value = Math.floor((event.loaded / event.total) * 100);
      var elapsed = (Date.now() - started) / 1000;
      setProgress(ui, value);
      ui.sent.textContent = formatSize(event.loaded) + " / " + formatSize(event.total);
      if (elapsed > 2 && event.loaded > 0) {
        var speed = event.loaded / elapsed;
        ui.remaining.textContent =
          formatSize(speed) + "/s · reste " + formatDuration((event.total - event.loaded) / speed);
      }
    };

    xhr.upload.onload = function () {
      setProgress(ui, 100);
      ui.title.textContent = "Enregistrement…";
      ui.subtitle.textContent = "Traitement sur le serveur";
      ui.icon.textContent = "hourglass_top";
      ui.bar.classList.add("animate-pulse");
      ui.remaining.textContent = "";
      // The server already has the data: cancelling now would not undo the save.
      ui.cancel.classList.add("hidden");
    };

    xhr.onload = function () {
      var redirect = xhr.getResponseHeader("X-Upload-Redirect");
      if (redirect) {
        active = null;
        ui.title.textContent = "Enregistré";
        ui.icon.textContent = "check";
        window.location.assign(redirect);
        return;
      }
      if (xhr.status === 200) {
        active = null;
        showPage(xhr.responseText, xhr.responseURL || url);
        return;
      }
      showError(
        ui,
        xhr.status === 413
          ? "Fichier trop volumineux."
          : "Le serveur a répondu avec une erreur (" + xhr.status + ")."
      );
    };

    xhr.onerror = function () {
      showError(ui, "Connexion interrompue. Vérifiez le réseau puis réessayez.");
    };

    ui.cancel.onclick = function () {
      active = null;
      xhr.abort();
      ui.overlay.remove();
    };

    xhr.open("POST", url);
    xhr.setRequestHeader("X-Upload-Progress", "1");
    xhr.send(data);
    return true;
  }

  window.addEventListener("beforeunload", function (event) {
    if (!active) return;
    event.preventDefault();
    event.returnValue = "";
  });

  window.TwoosUpload = { send: send };
})();
