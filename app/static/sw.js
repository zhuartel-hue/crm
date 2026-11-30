// Sygnavo: service worker. Instalacja jako aplikacja (ekran poczatkowy) i powiadomienia push.
// Niczego nie zapisuje offline: dane firmy nie zostaja w pamieci telefonu.
self.addEventListener('install', () => self.skipWaiting());
self.addEventListener('activate', e => e.waitUntil(self.clients.claim()));
self.addEventListener('fetch', () => {});

self.addEventListener('push', e => {
  let d = {};
  try { d = e.data ? e.data.json() : {}; } catch (_) { d = {body: e.data ? e.data.text() : ''}; }
  // iPhone wymaga pokazania powiadomienia przy kazdej wiadomosci push.
  e.waitUntil(self.registration.showNotification(d.title || 'Sygnavo', {
    body: d.body || '',
    tag: d.tag || undefined,
    data: {url: d.url || '/'},
    icon: '/static/icons/icon-192.png',
    badge: '/static/icons/icon-192.png',
  }));
});

self.addEventListener('notificationclick', e => {
  e.notification.close();
  const path = (e.notification.data && e.notification.data.url) || '/';
  const url = new URL(path.startsWith('/') ? path : '/', self.location.origin).href;
  e.waitUntil((async () => {
    const wins = await self.clients.matchAll({type: 'window', includeUncontrolled: true});
    for (const w of wins) {
      if (new URL(w.url).origin === self.location.origin) {
        await w.focus();
        try { await w.navigate(url); } catch (_) {}
        return;
      }
    }
    await self.clients.openWindow(url);
  })());
});

// Przegladarka sama odnowila subskrypcje: zapisujemy nowy adres urzadzenia.
self.addEventListener('pushsubscriptionchange', e => {
  e.waitUntil((async () => {
    const st = await (await fetch('/konto/powiadomienia/stan.json', {credentials: 'same-origin'})).json();
    const key = Uint8Array.from(atob(st.public_key.replace(/-/g, '+').replace(/_/g, '/') + '=='.slice(0, (4 - st.public_key.length % 4) % 4)), c => c.charCodeAt(0));
    const sub = await self.registration.pushManager.subscribe({userVisibleOnly: true, applicationServerKey: key});
    await fetch('/konto/powiadomienia/urzadzenie', {method: 'POST', credentials: 'same-origin',
      headers: {'Content-Type': 'application/json'}, body: JSON.stringify(Object.assign(sub.toJSON(), {device: 'odnowione'}))});
  })().catch(() => {}));
});
