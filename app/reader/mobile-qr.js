(function () {
  "use strict";

  var deferredPrompt = null;

  var I18N = {
    en: {
      title: "Open on Phone & Install App (PWA)",
      desc: "Scan this QR code with your phone camera to open this exact page and install it as an app.",
      urlLabel: "Link encoded in QR",
      copy: "Copy Link",
      copied: "Copied!",
      install: "Install App (PWA)",
      installed: "App Installed",
      iosHint: "iPhone / Safari: tap Share → Add to Home Screen. Android / Chrome: tap Install App or ⋮ → Add to Home screen.",
      localWarn: "You are on localhost. To scan from your phone on the same Wi-Fi, replace localhost/127.0.0.1 with your PC's local IP (e.g. 192.168.1.x).",
      close: "Close"
    },
    es: {
      title: "Abrir en Teléfono e Instalar App (PWA)",
      desc: "Escanea este código QR con la cámara de tu teléfono para abrir esta misma página e instalarla como App.",
      urlLabel: "Enlace del QR",
      copy: "Copiar enlace",
      copied: "¡Copiado!",
      install: "Instalar App (PWA)",
      installed: "App instalada",
      iosHint: "iPhone / Safari: toca Compartir → Agregar a inicio. Android / Chrome: toca Instalar App o ⋮ → Instalar aplicación.",
      localWarn: "Estás en localhost. Para escanear desde tu teléfono en el mismo Wi-Fi, cambia localhost/127.0.0.1 por la IP local de tu PC (ej. 192.168.1.x).",
      close: "Cerrar"
    }
  };

  function getLang() {
    var lang = (document.documentElement && document.documentElement.lang) || "en";
    try {
      lang = localStorage.getItem("school_lang") || localStorage.getItem("reader_lang") || lang;
    } catch (_) {}
    return String(lang).toLowerCase().startsWith("es") ? "es" : "en";
  }

  function t(key) {
    var dict = I18N[getLang()] || I18N.en;
    return dict[key] || I18N.en[key] || key;
  }

  function renderQr(url) {
    var box = document.getElementById("mobile-qr-canvas");
    if (!box) return;
    if (!url || typeof window.qrcode !== "function") {
      box.innerHTML = "";
      return;
    }
    try {
      var qr = window.qrcode(0, "M");
      qr.addData(url);
      qr.make();
      box.innerHTML = qr.createSvgTag({ cellSize: 5, margin: 3, scalable: true });
    } catch (err) {
      box.innerHTML = "<p style='color:#c62828;font-size:12px;'>QR error: " + String(err && err.message || err) + "</p>";
    }
  }

  function syncModalCopy() {
    var titleEl = document.getElementById("mobile-qr-title");
    var descEl = document.getElementById("mobile-qr-desc");
    var urlLabel = document.getElementById("mobile-qr-url-label");
    var copyBtn = document.getElementById("mobile-qr-copy");
    var installBtn = document.getElementById("btn-pwa-install");
    var hintEl = document.getElementById("mobile-qr-ios-hint");
    var warnEl = document.getElementById("mobile-qr-local-warn");
    var closeBtn = document.getElementById("mobile-qr-close");

    if (titleEl) titleEl.textContent = "📱 " + t("title");
    if (descEl) descEl.textContent = t("desc");
    if (urlLabel) urlLabel.textContent = t("urlLabel");
    if (copyBtn) copyBtn.textContent = t("copy");
    if (installBtn) {
      installBtn.textContent = deferredPrompt ? ("⬇ " + t("install")) : ("✓ " + t("install"));
      installBtn.style.display = deferredPrompt ? "inline-flex" : "none";
    }
    if (hintEl) hintEl.textContent = t("iosHint");
    if (warnEl) {
      var host = window.location.hostname;
      var isLocal = host === "localhost" || host === "127.0.0.1" || host === "0.0.0.0";
      warnEl.textContent = "⚠️ " + t("localWarn");
      warnEl.style.display = isLocal ? "block" : "none";
    }
    if (closeBtn) closeBtn.setAttribute("aria-label", t("close"));
  }

  function openModal() {
    var modal = document.getElementById("mobile-qr-modal");
    if (!modal) return;
    var urlInput = document.getElementById("mobile-qr-url");
    var currentUrl = window.location.href;
    if (urlInput) urlInput.value = currentUrl;
    syncModalCopy();
    renderQr(currentUrl);
    modal.classList.add("open");
    modal.setAttribute("aria-hidden", "false");
  }

  function closeModal() {
    var modal = document.getElementById("mobile-qr-modal");
    if (!modal) return;
    modal.classList.remove("open");
    modal.setAttribute("aria-hidden", "true");
  }

  function init() {
    if ("serviceWorker" in navigator && (window.location.protocol === "https:" || window.location.protocol === "http:")) {
      window.addEventListener("load", function () {
        navigator.serviceWorker.register("./sw.js").catch(function () {});
      });
    }

    window.addEventListener("beforeinstallprompt", function (e) {
      e.preventDefault();
      deferredPrompt = e;
      syncModalCopy();
    });

    window.addEventListener("appinstalled", function () {
      deferredPrompt = null;
      syncModalCopy();
    });

    var openBtn = document.getElementById("btn-mobile-qr");
    if (openBtn) {
      openBtn.addEventListener("click", function () {
        var tm = document.getElementById("tools-menu");
        if (tm) tm.classList.remove("open");
        var btnTools = document.getElementById("btn-tools-menu");
        if (btnTools) btnTools.setAttribute("aria-expanded", "false");
        openModal();
      });
    }

    var closeBtn = document.getElementById("mobile-qr-close");
    if (closeBtn) closeBtn.addEventListener("click", closeModal);

    var modal = document.getElementById("mobile-qr-modal");
    if (modal) {
      modal.addEventListener("click", function (e) {
        if (e.target === modal) closeModal();
      });
    }

    document.addEventListener("keydown", function (e) {
      if (e.key === "Escape") closeModal();
    });

    var urlInput = document.getElementById("mobile-qr-url");
    if (urlInput) {
      urlInput.addEventListener("input", function () {
        renderQr(urlInput.value.trim());
      });
    }

    var copyBtn = document.getElementById("mobile-qr-copy");
    if (copyBtn) {
      copyBtn.addEventListener("click", function () {
        var text = (urlInput && urlInput.value.trim()) || window.location.href;
        if (navigator.clipboard && navigator.clipboard.writeText) {
          navigator.clipboard.writeText(text).then(function () {
            copyBtn.textContent = "✓ " + t("copied");
            setTimeout(function () { copyBtn.textContent = t("copy"); }, 1800);
          }).catch(function () {});
        }
      });
    }

    var installBtn = document.getElementById("btn-pwa-install");
    if (installBtn) {
      installBtn.addEventListener("click", function () {
        if (!deferredPrompt) return;
        deferredPrompt.prompt();
        deferredPrompt.userChoice.then(function () {
          deferredPrompt = null;
          syncModalCopy();
        }).catch(function () {});
      });
    }
  }

  window.ReaderMobileQR = {
    open: openModal,
    close: closeModal,
    renderQr: renderQr
  };

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
  } else {
    init();
  }
})();
