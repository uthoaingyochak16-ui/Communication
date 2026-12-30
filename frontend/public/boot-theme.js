(function () {
  try {
    var theme = localStorage.getItem("qf_theme");
    if (theme === "dark") {
      document.documentElement.classList.add("dark");
      document.documentElement.style.colorScheme = "dark";
      var meta = document.querySelector('meta[name="theme-color"]');
      if (meta) meta.setAttribute("content", "#1b1d1f");
    }
  } catch {}
})();
