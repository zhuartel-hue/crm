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
    ['pic', '🖼 Obraz', 'Wstaw obrazek z dysku w miejscu kursora (zrzut ekranu możesz też wkleić: Ctrl+V / ⌘V)'],
    ['img', '🌐 Obraz z adresu', 'Obraz z adresu https'], ['logo', 'Logo', 'Logo firmy / marki w tym miejscu'],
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
    // Obrazki w tresci (Nowa wiadomosc, odpowiedz): przycisk, wklejenie zrzutu ekranu i przeciagniecie pliku.
    const pics = 'images' in ta.dataset;
    let file = null;
    if (pics) {
      file = document.createElement('input'); file.type = 'file'; file.accept = 'image/png,image/jpeg,image/gif,image/webp';
      file.multiple = true; file.hidden = true; file.className = 'hed-file';
      file.addEventListener('change', () => { addFiles([...file.files]); file.value = ''; });
    }
    BTN.forEach(([cmd, label, title]) => {
      if (cmd === 'logo' && !ta.dataset.logo) return;
      if (cmd === 'pic' && !pics) return;
      if (cmd === 'img' && !pics) { label = '🖼 Obraz'; }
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
        } else if (cmd === 'pic') {
          file.click(); return;
        } else if (cmd === 'logo') {
          putText(ta.dataset.logo);
        } else {
          document.execCommand(cmd, false, null);
        }
        sync();
      });
      tools.append(b);
    });
    bar.append(modes, tools);
    if (file) bar.append(file);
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
    // Wstawiony znacznik logo od razu jako obrazek (wczesniej zostawal tekstem do przeladowania strony).
    function putText(text) {
      if (tok && logoSrc && text.includes(tok)) {
        const h = text.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
        document.execCommand('insertHTML', false, show(h));
      } else {
        document.execCommand('insertText', false, text);
      }
    }
    const form = ta.form;
    if (form && !form.querySelector('input[name="body_fmt"]')) {
      const f = document.createElement('input'); f.type = 'hidden'; f.name = 'body_fmt'; f.value = 'html'; form.append(f);
    }
    let html = false, range = null;
    const save = () => { const s = window.getSelection(); if (s.rangeCount && area.contains(s.anchorNode)) range = s.getRangeAt(0).cloneRange(); };
    const restore = () => { if (range) { const s = window.getSelection(); s.removeAllRanges(); s.addRange(range); } };
    function sync() { ta.value = back(area.innerHTML); ta.dispatchEvent(new Event('input', { bubbles: true })); save(); }
    area.addEventListener('input', sync);
    function readImage(f) {
      // Duzy zrzut (np. Retina) zmniejszamy do 1600 px szerokosci; zdjecie bez przezroczystosci jako JPEG.
      return new Promise((ok) => {
        const r = new FileReader();
        r.onerror = () => ok(null);
        r.onload = () => {
          const src = r.result, im = new Image();
          im.onerror = () => ok(null);
          im.onload = () => {
            const max = 1600, w = im.naturalWidth, h = im.naturalHeight;
            if (f.type === 'image/gif' || (w <= max && f.size <= 1500000)) { ok({ src, w }); return; }
            const k = Math.min(1, max / w), c = document.createElement('canvas');
            c.width = Math.round(w * k); c.height = Math.round(h * k);
            c.getContext('2d').drawImage(im, 0, 0, c.width, c.height);
            let out = c.toDataURL('image/png');
            if (out.length > 2000000) {
              const j = document.createElement('canvas'); j.width = c.width; j.height = c.height;
              const g = j.getContext('2d'); g.fillStyle = '#fff'; g.fillRect(0, 0, j.width, j.height); g.drawImage(c, 0, 0);
              out = j.toDataURL('image/jpeg', 0.85);
            }
            ok({ src: out, w: c.width });
          };
          im.src = src;
        };
        r.readAsDataURL(f);
      });
    }
    async function addFiles(files) {
      const imgs = files.filter((f) => /^image\/(png|jpeg|gif|webp)$/.test(f.type));
      if (!imgs.length) return false;
      for (const f of imgs) {
        if (f.size > 10 * 1024 * 1024) { window.alert('Obrazek ' + (f.name || '') + ' jest za duży (ponad 10 MB).'); continue; }
        const d = await readImage(f);
        if (!d) continue;
        // Szerokosc wyswietlana: zrzut z ekranu Retina pokazujemy w polowie, najwyzej 640 px; na telefonie 100%.
        const w = Math.min(640, d.w > 1000 ? Math.round(d.w / 2) : d.w);
        if (html) mode(false);
        area.focus(); restore();
        document.execCommand('insertHTML', false, '<img src="' + d.src + '" alt="' + esc((f.name || 'obraz').replace(/\.[a-z0-9]+$/i, '')) +
          '" width="' + w + '" style="max-width:100%;height:auto"><br>');
        sync();
      }
      return true;
    }
    if (pics) {
      area.addEventListener('paste', (e) => {
        const fs = [...((e.clipboardData && e.clipboardData.items) || [])].filter((i) => i.kind === 'file').map((i) => i.getAsFile()).filter(Boolean);
        if (fs.some((f) => /^image\//.test(f.type))) { e.preventDefault(); addFiles(fs); }
      });
      area.addEventListener('dragover', (e) => { if (e.dataTransfer && [...e.dataTransfer.types].includes('Files')) e.preventDefault(); });
      area.addEventListener('drop', (e) => {
        const fs = [...((e.dataTransfer && e.dataTransfer.files) || [])];
        if (fs.some((f) => /^image\//.test(f.type))) {
          e.preventDefault();
          if (document.caretRangeFromPoint) { const r = document.caretRangeFromPoint(e.clientX, e.clientY); if (r) range = r; }
          addFiles(fs);
        }
      });
    }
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
        } else { area.focus(); restore(); putText(text); sync(); }
      },
      set(value) { ta.value = value; area.innerHTML = show(clean(value)); },
      setLogo(src) { logoSrc = src || ''; if (!html) area.innerHTML = show(clean(ta.value)); },
    };
  }
  window.sygnavoHtmlEditor = { enhance, clean };
  document.querySelectorAll('textarea[data-html-editor]').forEach(enhance);
})();
