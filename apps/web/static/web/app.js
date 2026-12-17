/* Small progressive enhancements. Every page still works without this file. */
(function () {
  "use strict";
  document.documentElement.classList.add("js");

  var menu = document.querySelector(".menu");
  if (menu) {
    menu.addEventListener("click", function () {
      var open = document.getElementById("nav").classList.toggle("open");
      menu.setAttribute("aria-expanded", String(open));
    });
  }

  document.querySelectorAll('input[type="password"]').forEach(function (input) {
    var wrap = document.createElement("div");
    var toggle = document.createElement("button");
    wrap.className = "password";
    toggle.type = "button";
    toggle.className = "btn secondary sm";
    toggle.textContent = "Show";
    toggle.setAttribute("aria-label", "Show password");
    toggle.setAttribute("aria-pressed", "false");
    input.parentNode.insertBefore(wrap, input);
    wrap.append(input, toggle);
    toggle.addEventListener("click", function () {
      var show = input.type === "password";
      input.type = show ? "text" : "password";
      toggle.textContent = show ? "Hide" : "Show";
      toggle.setAttribute("aria-pressed", String(show));
    });
  });

  // Stop double submits (payments, claims). HTMX forms use hx-disabled-elt instead.
  document.addEventListener("submit", function (event) {
    if (event.defaultPrevented) return;
    var button = event.submitter;
    if (!button) return;
    setTimeout(function () {
      button.disabled = true;
      button.setAttribute("aria-busy", "true");
    });
  });
  window.addEventListener("pageshow", function () {
    document.querySelectorAll('[aria-busy="true"]').forEach(function (button) {
      button.disabled = false;
      button.removeAttribute("aria-busy");
    });
  });

  // HTMX ignores error responses by default, which looks like a dead button.
  var timer;
  function toast(text) {
    var box = document.getElementById("toast");
    box.textContent = text;
    clearTimeout(timer);
    timer = setTimeout(function () { box.textContent = ""; }, 6000);
  }
  document.addEventListener("htmx:responseError", function () {
    toast("That did not work. Please reload the page and try again.");
  });
  document.addEventListener("htmx:sendError", function () {
    toast("No connection. Check your network and try again.");
  });
})();
