/* Edytor tresci maila i szablonu: widok Grafika (jak w poczcie) albo kod HTML, przelaczany jednym kliknieciem.
   Uzycie: <textarea data-html-editor data-logo="{logo}">HTML</textarea>. Textarea zawsze trzyma HTML (wysylany
   w formularzu) i dodaje pole body_fmt=html; serwer i tak czysci HTML (app/mail/service.py clean_html). */
(function () {
  'use strict';
  function clean(html) {
    // Bez skryptow i zdarzen on* zanim HTML trafi do edytowalnego pola (wklejony kod, przelaczenie z HTML).
    const doc = new DOMParser().parseFromString('<body>' + (html || '') + '</body>', 'text/html');
    doc.querySelectorAll('script,iframe,object,embed,form,input,meta,link,base').forEach((n) => n.remove());
    doc.querySelectorAll('*').forEach((el) => {
      [...el.attributes].forEach((a) => {
        const v = (a.value || '').trim().toLowerCase();
        if (/^on/i.test(a.name) || ((a.name === 'href' || a.name === 'src') && v.startsWith('javascript:'))) el.removeAttribute(a.name);
      });
    });
    return doc.body.innerHTML;
  }
  const BTN = [
    ['bold', '<b>B</b>', 'Pogrubienie'], ['italic', '<i>I</i>', 'Kursywa'], ['underline', '<u>U</u>', 'Podkreślenie'],
    ['insertUnorderedList', '• Lista', 'Lista'], ['link', '🔗 Link', 'Wstaw link'], ['color', '', 'Kolor tekstu'],
    ['img', '🖼 Obraz', 'Obraz z adresu https'], ['logo', 'Logo', 'Logo firmy / marki w tym miejscu'],
    ['removeFormat', '⌫ Format', 'Usuń formatowanie zaznaczenia'],
  ];
  function enhance(ta) {
    if (ta.dataset.hedDone) return;
    ta.dataset.hedDone = '1';
    const wrap = document.createElement('div'); wrap.className = 'hed';
    const bar = document.createElement('div'); bar.className = 'hed-bar';
    const area = document.createElement('div'); area.className = 'hed-area'; area.contentEditable = 'true';
    area.setAttribute('role', 'textbox'); area.setAttribute('aria-multiline', 'true');
    if (ta.id) area.dataset.for = ta.id;
    const modes = document.createElement('span'); modes.className = 'hed-modes';
    const bVis = document.createElement('button'), bHtml = document.createElement('button');
    bVis.type = bHtml.type = 'button'; bVis.textContent = 'Grafika'; bHtml.textContent = 'HTML';
    bVis.className = 'cur'; modes.append(bVis, bHtml);
    const tools = document.createElement('span'); tools.className = 'hed-tools';
    let color;
    BTN.forEach(([cmd, label, title]) => {
      if (cmd === 'logo' && !ta.dataset.logo) return;
      if (cmd === 'color') {
        color = document.createElement('input'); color.type = 'color'; color.value = '#1f2937'; color.title = title;
        color.setAttribute('aria-label', title);
        color.addEventListener('input', () => { area.focus(); restore(); document.execCommand('foreColor', false, color.value); sync(); });
        tools.append(color); return;
      }
      const b = document.createElement('button'); b.type = 'button'; b.innerHTML = label; b.title = title;
      b.setAttribute('aria-label', title);
      b.addEventListener('mousedown', (e) => e.preventDefault());
      b.addEventListener('click', () => {
        area.focus(); restore();
        if (cmd === 'link') {
          const u = window.prompt('Adres linku (https://… albo mailto:…)', 'https://');
          if (u && /^(https?:|mailto:|tel:)/i.test(u.trim())) document.execCommand('createLink', false, u.trim());
        } else if (cmd === 'img') {
          const u = window.prompt('Adres obrazka (https://…)', 'https://');
          if (u && /^https:\/\//i.test(u.trim())) document.execCommand('insertHTML', false, '<img src="' + u.trim().replace(/"/g, '&quot;') + '" alt="" style="max-width:220px">');
        } else if (cmd === 'logo') {
          document.execCommand('insertText', false, ta.dataset.logo);
        } else {
          document.execCommand(cmd, false, null);
        }
        sync();
      });
      tools.append(b);
    });
    bar.append(modes, tools);
    ta.parentNode.insertBefore(wrap, ta);
    wrap.append(bar, area, ta);
    ta.classList.add('hed-code');
    // Znacznik logo ({logo} / [logo firmy]) widac w edytorze jako obrazek; do pola wraca jako znacznik.
    let logoSrc = ta.dataset.logoSrc || '';
    const tok = ta.dataset.logo || '';
    const esc = (v) => v.replace(/&/g, '&amp;').replace(/"/g, '&quot;');
    const show = (h) => (tok && logoSrc ? h.split(tok).join('<img src="' + esc(logoSrc) + '" data-token="' + esc(tok) + '" alt="logo" style="max-height:56px;max-width:220px">') : h);
    const back = (h) => h.replace(/<img[^>]*\bdata-token="([^"]*)"[^>]*>/g, (m, t) => t.replace(/&quot;/g, '"').replace(/&amp;/g, '&'));
    area.innerHTML = show(clean(ta.value));
    const form = ta.form;
    if (form && !form.querySelector('input[name="body_fmt"]')) {
      const f = document.createElement('input'); f.type = 'hidden'; f.name = 'body_fmt'; f.value = 'html'; form.append(f);
    }
    let html = false, range = null;
    const save = () => { const s = window.getSelection(); if (s.rangeCount && area.contains(s.anchorNode)) range = s.getRangeAt(0).cloneRange(); };
    const restore = () => { if (range) { const s = window.getSelection(); s.removeAllRanges(); s.addRange(range); } };
    function sync() { ta.value = back(area.innerHTML); ta.dispatchEvent(new Event('input', { bubbles: true })); save(); }
    area.addEventListener('input', sync);
    area.addEventListener('keyup', save); area.addEventListener('mouseup', save); area.addEventListener('blur', save);
    function mode(toHtml) {
      if (toHtml === html) return;
      html = toHtml;
      if (!html) area.innerHTML = show(clean(ta.value));
      wrap.classList.toggle('is-html', html);
      bVis.classList.toggle('cur', !html); bHtml.classList.toggle('cur', html);
      (html ? ta : area).focus();
    }
    bVis.addEventListener('click', () => mode(false));
    bHtml.addEventListener('click', () => mode(true));
    if (form) form.addEventListener('submit', () => { if (!html) ta.value = back(area.innerHTML); });
    ta._hed = {
      area,
      isHtml: () => html,
      insert(text) {
        if (html) {
          const a = ta.selectionStart ?? ta.value.length, z = ta.selectionEnd ?? a;
          ta.value = ta.value.slice(0, a) + text + ta.value.slice(z); ta.focus();
          ta.selectionStart = ta.selectionEnd = a + text.length; ta.dispatchEvent(new Event('input', { bubbles: true }));
        } else { area.focus(); restore(); document.execCommand('insertText', false, text); sync(); }
      },
      set(value) { ta.value = value; area.innerHTML = show(clean(value)); },
      setLogo(src) { logoSrc = src || ''; if (!html) area.innerHTML = show(clean(ta.value)); },
    };
  }
  window.sygnavoHtmlEditor = { enhance, clean };
  document.querySelectorAll('textarea[data-html-editor]').forEach(enhance);
})();
