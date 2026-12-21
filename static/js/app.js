/* Language switching (EN/IT) for the whole page. */
(function () {
  "use strict";

  var STORAGE_KEY = "casasole.lang";
  var SUPPORTED = ["en", "it"];

  function readStoredLang() {
    try {
      return window.localStorage.getItem(STORAGE_KEY);
    } catch (e) {
      return null; // storage may be blocked (private mode)
    }
  }

  function storeLang(lang) {
    try {
      window.localStorage.setItem(STORAGE_KEY, lang);
    } catch (e) {
      /* not critical */
    }
  }

  function initialLang() {
    var stored = readStoredLang();
    if (SUPPORTED.indexOf(stored) !== -1) return stored;
    var browser = (navigator.language || "en").toLowerCase();
    return browser.indexOf("it") === 0 ? "it" : "en";
  }

  var current = initialLang();

  /** Translate a key; {name} placeholders are replaced from params. */
  function t(key, params) {
    var dict = window.I18N[current] || window.I18N.en;
    var text = dict[key] !== undefined ? dict[key] : window.I18N.en[key] || key;
    if (params) {
      Object.keys(params).forEach(function (name) {
        text = text.split("{" + name + "}").join(String(params[name]));
      });
    }
    return text;
  }

  function apply() {
    document.documentElement.lang = current;
    document.querySelectorAll("[data-i18n]").forEach(function (el) {
      el.textContent = t(el.getAttribute("data-i18n"));
    });
    [["data-i18n-placeholder", "placeholder"], ["data-i18n-aria-label", "aria-label"], ["data-i18n-content", "content"]]
      .forEach(function (pair) {
        document.querySelectorAll("[" + pair[0] + "]").forEach(function (el) {
          el.setAttribute(pair[1], t(el.getAttribute(pair[0])));
        });
      });
    document.querySelectorAll(".lang-switch [data-lang]").forEach(function (btn) {
      btn.setAttribute("aria-pressed", String(btn.getAttribute("data-lang") === current));
    });
  }

  function setLang(lang) {
    if (SUPPORTED.indexOf(lang) === -1 || lang === current) return;
    current = lang;
    storeLang(lang);
    apply();
    document.dispatchEvent(new CustomEvent("casasole:langchange", { detail: { lang: lang } }));
  }

  document.querySelectorAll(".lang-switch [data-lang]").forEach(function (btn) {
    btn.addEventListener("click", function () {
      setLang(btn.getAttribute("data-lang"));
    });
  });

  window.CasaSole = {
    t: t,
    getLang: function () {
      return current;
    },
    setLang: setLang,
  };

  apply();
})();
