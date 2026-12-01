// Edycja pol wprost w naglowku karty kontrahenta: olowek przy wartosci (albo "+ dodaj" dla pustych pol)
// otwiera maly formularz tylko tego pola pod naglowkiem. Linki tel:/mailto:/www dzialaja jak dawniej.
(function () {
  const box = document.getElementById('kf-forms');
  if (!box) return;
  const forms = [...box.querySelectorAll('.kf-form')];
  const menu = document.querySelector('.kf-menu');
  const plus = document.querySelector('.kf-plus');
  const closeMenu = () => { if (menu) { menu.hidden = true; plus.setAttribute('aria-expanded', 'false'); } };
  const close = () => forms.forEach(f => {
    if (f.hidden) return;
    f.hidden = true;
    f.reset();  // wartosci wracaja do zapisanych; pole wyboru odswieza swoj napis
    f.querySelectorAll('select').forEach(s => s.dispatchEvent(new Event('change')));
  });
  const open = key => {
    close();
    closeMenu();
    const f = forms.find(x => x.dataset.kf === key);
    if (!f) return;
    f.hidden = false;
    const inp = f.querySelector('input:not([type=hidden]), select');
    if (inp) { inp.focus(); if (inp.select && inp.type !== 'date') inp.select(); }
  };
  document.addEventListener('click', e => {
    const b = e.target.closest('.kf-ed');
    if (b) { e.preventDefault(); open(b.dataset.kf); return; }
    if (e.target.closest('.kf-plus')) {
      menu.hidden = !menu.hidden;
      plus.setAttribute('aria-expanded', String(!menu.hidden));
      return;
    }
    if (e.target.closest('.kf-cancel')) { close(); return; }
    if (menu && !menu.hidden && !e.target.closest('.kf-add')) closeMenu();
  });
  box.addEventListener('keydown', e => {
    if (e.key === 'Escape' && !e.target.closest('.picker')) { close(); }
  });
})();
