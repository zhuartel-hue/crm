// Ramka z trescia maila (widok maila, podglad przekazywanej wiadomosci): wysokosc = tresc (bez drugiego paska
// przewijania), szeroki mail zmniejszony do ekranu, obrazki zwezone do ekranu zachowuja proporcje.
// Dopasowanie od razu po zbudowaniu tresci (nie dopiero po pobraniu wszystkich obrazkow) i po kazdym obrazku.
// Uzycie: mailFrame(iframe).
window.mailFrame = function (f) {
  if (!f) return;
  function scaleImages(d) {
    // Obrazek z atrybutem/stylem height, zwezony przez max-width:100%, bylby zgnieciony (np. 319x428 zamiast
    // 319x187). Wysokosc liczymy z proporcji zadeklarowanego pudelka; tak samo maly odstep (spacer) zostaje maly.
    Array.prototype.forEach.call(d.images, function (i) {
      if (i.dataset.sgH) { i.style.removeProperty('height'); delete i.dataset.sgH; }
      var r = i.getBoundingClientRect();
      if (!r.width) return;
      var mw = i.style.maxWidth, mp = i.style.getPropertyPriority('max-width');
      i.style.setProperty('max-width', 'none', 'important');
      var full = i.getBoundingClientRect();
      i.style.setProperty('max-width', mw, mp);
      if (!mw) i.style.removeProperty('max-width');
      if (full.width > r.width + 1 && full.height) {
        i.style.setProperty('height', (full.height * r.width / full.width).toFixed(1) + 'px', 'important');
        i.dataset.sgH = '1';
      }
    });
  }
  function fit() {
    var d = f.contentDocument; if (!d || !d.documentElement || d.URL === 'about:blank') return false;
    var de = d.documentElement; de.style.zoom = '';
    f.style.height = '40px';  // mierzymy sama tresc (maile czesto maja html{height:100%})
    var w = f.clientWidth, sw = Math.max(de.scrollWidth, d.body ? d.body.scrollWidth : 0);
    if (sw > w + 2) de.style.zoom = (w / sw).toFixed(3);
    scaleImages(d);
    f.style.height = Math.max(de.scrollHeight, 40) + 'px';
    return true;
  }
  var hooked = null;
  function hook() {
    var d = f.contentDocument;
    if (!d || d === hooked || d.URL === 'about:blank' || d.readyState === 'loading') return false;
    hooked = d;
    Array.prototype.forEach.call(d.images, function (i) { if (!i.complete) { i.addEventListener('load', fit); i.addEventListener('error', fit); } });
    fit();
    return true;
  }
  (function early(n) {  // tresc gotowa (DOMContentLoaded), obrazki jeszcze sie pobieraja
    if (!hook() && n < 200) setTimeout(function () { early(n + 1); }, 50);
  })(0);
  f.addEventListener('load', function () { hook(); fit(); setTimeout(fit, 400); setTimeout(fit, 1500); });
  var t; window.addEventListener('resize', function () { clearTimeout(t); t = setTimeout(fit, 150); });
};
