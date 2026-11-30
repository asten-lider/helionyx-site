(function () {
  "use strict";
  if (window.HELIONYX_ANALYTICS || document.querySelector('script[data-helionyx-analytics]')) return;
  var script = document.createElement("script");
  script.src = "/assets/analytics.js";
  script.defer = true;
  script.setAttribute("data-helionyx-analytics", "");
  document.head.appendChild(script);
})();
