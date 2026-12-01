(function () {
  "use strict";
  if (window.HELIONYX_ANALYTICS) return;
  const ID = 111263691, KEY = "helionyx-analytics-consent-v1";
  let choice = null, started = false, viewed = false, banner;
  const goals = new Set(["battery_search", "search_success", "search_empty", "begin_checkout", "shipping_selected", "payment_redirect", "phone_click", "whatsapp_click", "article_product_click", "calculator_open", "calculator_calculate", "calculator_product_click", "document_view"]);
  const calculators = new Set(["autonomy", "energy", "solar"]);
  try {
    const s = JSON.parse(localStorage.getItem(KEY));
    if (s?.version === 1 && ["granted", "denied"].includes(s.value) && Number.isFinite(s.time) && s.time <= Date.now() && Date.now() - s.time < 180 * 86400000) choice = s.value;
  } catch (_) {}
  function safePath() {
    const p = location.pathname;
    return /^\/(?:index\.html)?$/.test(p) ? "/" : /^\/(?:catalog|products|articles|akkumulyatory|contacts|privacy|returns|documents|checkout|payment-result|about|compatibility|tools|lab)(?:\/[a-z0-9-]+)*\/$/.test(p) ? p : "/";
  }
  function product(slug, quantity) {
    const p = (window.HELIONYX_PRODUCTS || []).find(p => p.slug === slug);
    return p ? { id: p.slug, name: p.title, brand: "HELIONYX", price: p.price, quantity: Math.max(1, Math.min(999, Number(quantity) || 1)) } : null;
  }
  function ecommerce(action, slug, quantity) {
    if (choice !== "granted" || !started || !["detail", "add", "remove"].includes(action)) return;
    const p = product(slug, quantity);
    if (p) window.dataLayer.push({ ecommerce: { currencyCode: "RUB", [action]: { products: [p] } } });
  }
  function goal(name, params) {
    if (choice !== "granted" || !started || !goals.has(name)) return;
    const clean = {};
    if (Number.isInteger(params?.count)) clean.count = Math.max(0, Math.min(19, params.count));
    const method = { "pvz": "pvz", "courier": "courier", "cdek-pvz": "pvz", "cdek-courier": "courier" }[params?.method];
    if (method) clean.method = method;
    if (product(params?.slug, 1) || ["batlfp12100", "batlfp12100h"].includes(params?.slug)) clean.slug = params.slug;
    if (calculators.has(params?.calculator)) clean.calculator = params.calculator;
    if (["overview", "un38-3", "trademark", "pdf"].includes(params?.document)) clean.document = params.document;
    window.dataLayer.push({ event: name, ...clean });
    window.ym(ID, "reachGoal", name, clean);
  }
  function detail() {
    if (viewed) return;
    const slug = /^\/products\/([a-z0-9-]+)\/$/.exec(location.pathname)?.[1];
    if (!slug) return;
    if (product(slug, 1)) ecommerce("detail", slug, 1);
    else for (const script of document.querySelectorAll('script[type="application/ld+json"]')) {
      try {
        const p = JSON.parse(script.textContent);
        if (p["@type"] === "Product" && ["BATLFP12100", "BATLFP12100H"].includes(p.sku)) window.dataLayer.push({ ecommerce: { currencyCode: "RUB", detail: { products: [{ id: slug, name: p.name, brand: "HELIONYX" }] } } });
      } catch (_) {}
    }
    viewed = true;
  }
  function start() {
    if (started || choice !== "granted" || /^\/(?:admin|ozon-analytics)(?:\/|$)/.test(location.pathname)) return;
    started = true;
    // Nothing collected before consent is replayed.
    window.dataLayer = [];
    window.ym = window.ym || function () { (window.ym.a = window.ym.a || []).push(arguments); };
    window.ym.l = Date.now();
    const url = "https://helionyx.pro" + safePath();
    window.ym(ID, "init", { defer: true, ecommerce: "dataLayer", webvisor: false, clickmap: false, trackLinks: false, trackHash: false, sendTitle: false, accurateTrackBounce: false, disableYtm: true, url: url, referrer: "" });
    window.ym(ID, "hit", url, { title: "HELIONYX", referer: "" });
    if (!document.querySelector('script[src^="https://mc.yandex.ru/metrika/tag.js"]')) {
      const s = document.createElement("script");
      s.src = "https://mc.yandex.ru/metrika/tag.js"; s.async = true; s.referrerPolicy = "no-referrer";
      document.head.appendChild(s);
    }
    detail();
    if (safePath() === "/checkout/") goal("begin_checkout");
    const calculator = /^\/tools\/(autonomy|energy|solar)\/$/.exec(safePath())?.[1];
    if (calculator) goal("calculator_open", { calculator });
    const doc = { "/documents/": "overview", "/documents/un38-3/": "un38-3", "/documents/trademark-1240309/": "trademark" }[safePath()];
    if (doc) goal("document_view", { document: doc });
  }
  function choose(value) {
    choice = value;
    try { localStorage.setItem(KEY, JSON.stringify({ version: 1, value: value, time: Date.now() })); } catch (_) {}
    banner.hidden = true;
    if (value === "granted") start();
    else if (started) {
      try { window.ym(ID, "destruct"); } catch (_) {}
      window.dataLayer.length = 0;
      location.reload();
    }
  }
  // Tracking must never interrupt cart mutations or a payment redirect.
  window.HELIONYX_ANALYTICS = {
    ecommerce: function () { try { ecommerce.apply(null, arguments); } catch (_) {} },
    goal: function () { try { goal.apply(null, arguments); } catch (_) {} },
    consent: () => choice
  };
  function init() {
    const style = document.createElement("style");
    style.textContent = '.analytics-consent{position:fixed;bottom:16px;left:16px;right:16px;max-width:720px;margin:auto;z-index:110;background:#fff;color:#172033;border:1px solid #dce4ef;border-radius:16px;padding:20px;box-shadow:0 8px 32px #17203330;font-size:1rem;line-height:1.5}.analytics-consent[hidden]{display:none}.analytics-consent__actions{display:flex;flex-wrap:wrap;gap:10px;margin-top:12px}.analytics-consent button,.analytics-settings{font:inherit;cursor:pointer;min-height:44px;border-radius:8px;border:1px solid #ccd4df;background:#fff;color:#172033;padding:8px 14px}.analytics-consent button:focus-visible,.analytics-settings:focus-visible{outline:3px solid #ff7100;outline-offset:3px}.analytics-settings{display:block;margin:12px auto;font-size:.875rem}.analytics-consent a{color:#174b9e}@media(max-width:480px){.analytics-consent{bottom:8px;left:8px;right:8px;padding:16px;max-height:60vh;overflow:auto}}';
    document.head.appendChild(style);
    banner = document.createElement("section"); banner.className = "analytics-consent"; banner.setAttribute("aria-label", "Настройки аналитики");
    banner.innerHTML = '<strong>Аналитика сайта</strong><p>С вашего разрешения Яндекс Метрика помогает улучшать каталог и подбор аккумуляторов. Без согласия аналитика не загружается. Вы можете пользоваться сайтом и оформлять заказ при отказе. <a href="/privacy/">Политика конфиденциальности</a></p><div class="analytics-consent__actions"><button type="button" data-analytics-accept>Разрешить аналитику</button><button type="button" data-analytics-reject>Без аналитики</button></div>';
    banner.hidden = choice !== null; document.body.appendChild(banner);
    banner.querySelector("[data-analytics-accept]").addEventListener("click", () => choose("granted"));
    banner.querySelector("[data-analytics-reject]").addEventListener("click", () => choose("denied"));
    const settings = document.createElement("button"); settings.type = "button"; settings.className = "analytics-settings"; settings.textContent = "Настройки аналитики";
    settings.addEventListener("click", () => { banner.hidden = false; banner.querySelector("button").focus(); });
    (document.querySelector(".site-footer") || document.body).appendChild(settings);
    start();
    document.addEventListener("click", event => {
      const link = event.target.closest("a[href]"); if (!link) return;
      const href = link.getAttribute("href");
      if (href.startsWith("tel:")) goal("phone_click");
      else if (/^https:\/\/(?:wa\.me|api\.whatsapp\.com)\//.test(href)) goal("whatsapp_click");
      else if (safePath().startsWith("/documents/")) {
        const target = new URL(href, location.href);
        if (target.origin === location.origin && /^\/documents\/(?:un38-3|trademark-1240309)\/[a-z0-9-]+\.pdf$/.test(target.pathname)) goal("document_view", { document: "pdf" });
      }
      else if (/^\/tools\/(autonomy|energy|solar)\/$/.test(safePath())) {
        const target = new URL(href, location.href), slug = /^\/products\/([a-z0-9-]+)\/$/.exec(target.pathname)?.[1];
        if (target.origin === location.origin && (product(slug, 1) || ["batlfp12100", "batlfp12100h"].includes(slug))) goal("calculator_product_click", { calculator: safePath().split("/")[2], slug });
      }
      else if (safePath().startsWith("/articles/")) {
        const target = new URL(href, location.href), slug = /^\/products\/([a-z0-9-]+)\/$/.exec(target.pathname)?.[1];
        if (target.origin === location.origin && slug) goal("article_product_click", { slug: slug });
      }
    });
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init, { once: true }); else init();
})();
