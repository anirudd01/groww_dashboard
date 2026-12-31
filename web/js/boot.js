// Runs before everything else, as a plain script, so it also works when the HTML file is opened
// straight from disk (where the browser refuses to load the module scripts and there is no server).
(function () {
  if (window.location.protocol !== "file:") return;
  document.getElementById("needs-server").hidden = false;
  document.getElementById("layout").hidden = true;
  document.getElementById("navbar").hidden = true;
})();
