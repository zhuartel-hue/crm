/* Pola plikow bez natywnej kontrolki przegladarki ("Wybierz pliki / Nie wybrano pliku").
   - formularz z data-upload: zostaje sam przycisk wysylki (np. "Dodaj plik"); klik otwiera wybor plikow,
     a po wybraniu formularz wysyla sie sam;
   - kazde inne pole pliku: przycisk "Wybierz plik" + nazwy wybranych plikow obok.
   Pole z atrybutem hidden albo data-native zostaje bez zmian. */
(function () {
  function names(inp) {
    return Array.from(inp.files || []).map(function (f) { return f.name; }).join(", ");
  }
  function hide(inp) { inp.classList.add("fp-hide"); inp.tabIndex = -1; }
  function enhance(inp) {
    if (inp.dataset.fp || inp.hidden || inp.hasAttribute("data-native")) return;
    inp.dataset.fp = "1";
    var form = inp.form;
    if (form && form.hasAttribute("data-upload")) {
      var sub = form.querySelector("button:not([type=button]), input[type=submit]");
      hide(inp);
      if (!sub) return;
      sub.addEventListener("click", function (e) {
        if (!inp.files || !inp.files.length) { e.preventDefault(); inp.click(); }
      });
      inp.addEventListener("change", function () {
        if (inp.files && inp.files.length) {
          sub.disabled = true;
          sub.textContent = "Wgrywam…";
          form.submit();
        }
      });
      return;
    }
    var wrap = document.createElement("span");
    wrap.className = "fp";
    var btn = document.createElement("button");
    btn.type = "button";
    btn.className = "btn small";
    btn.textContent = inp.dataset.label || (inp.multiple ? "Wybierz pliki" : "Wybierz plik");
    var out = document.createElement("span");
    out.className = "fp-name muted";
    inp.parentNode.insertBefore(wrap, inp);
    wrap.appendChild(btn);
    wrap.appendChild(out);
    wrap.appendChild(inp);
    hide(inp);
    btn.addEventListener("click", function () { inp.click(); });
    inp.addEventListener("change", function () { out.textContent = names(inp); });
    inp.addEventListener("invalid", function () { btn.classList.add("fp-need"); });
  }
  function scan(root) {
    (root.querySelectorAll ? root : document).querySelectorAll('input[type="file"]').forEach(enhance);
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", function () { scan(document); });
  else scan(document);
  window.filePick = scan;
})();
