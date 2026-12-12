(function () {
  const STORAGE_KEY = "librora-theme";

  function applyTheme(theme) {
    document.documentElement.setAttribute("data-theme", theme);
    document.querySelectorAll("[data-theme-toggle]").forEach((btn) => {
      const label = btn.querySelector("[data-theme-label]");
      const lightTxt = btn.dataset.labelLight || "Light";
      const darkTxt = btn.dataset.labelDark || "Dark";
      if (label) {
        label.textContent = theme === "dark" ? lightTxt : darkTxt;
      }
      btn.setAttribute(
        "aria-label",
        theme === "dark" ? "Switch to light theme" : "Switch to dark theme"
      );
    });
  }

  document.addEventListener("DOMContentLoaded", function () {
    const current = document.documentElement.getAttribute("data-theme") || "dark";
    applyTheme(current);

    document.querySelectorAll("[data-theme-toggle]").forEach((btn) => {
      btn.addEventListener("click", function () {
        const next =
          document.documentElement.getAttribute("data-theme") === "dark"
            ? "light"
            : "dark";
        localStorage.setItem(STORAGE_KEY, next);
        applyTheme(next);
      });
    });

    const menuBtn = document.querySelector("[data-mobile-menu]");
    const drawer = document.querySelector("[data-mobile-drawer]");
    if (menuBtn && drawer) {
      menuBtn.addEventListener("click", function () {
        drawer.classList.toggle("open");
      });
    }

    document.addEventListener("click", function (event) {
      document.querySelectorAll("details[data-popover][open]").forEach((el) => {
        if (!el.contains(event.target)) {
          el.removeAttribute("open");
        }
      });
    });

    document.addEventListener("keydown", function (event) {
      if (event.key === "Escape") {
        document.querySelectorAll("details[data-popover][open]").forEach((el) => {
          el.removeAttribute("open");
        });
      }
    });

    if (window.lucide) {
      window.lucide.createIcons();
    }
  });
})();
