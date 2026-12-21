// Service worker minimo: serve solo a rendere il pannello installabile (e quindi
// destinazione di "Condividi"). Niente cache: tutto va sempre in rete.
self.addEventListener('install', () => self.skipWaiting());
self.addEventListener('activate', e => e.waitUntil(self.clients.claim()));
const OFFLINE = (self.navigator.language || '').toLowerCase().startsWith('it')
  ? '<h2>ClubPi non raggiungibile</h2><p>Controlla che Tailscale sia attivo sul telefono e riprova.</p>'
  : '<h2>ClubPi is unreachable</h2><p>Check that Tailscale is running on your phone and try again.</p>';
self.addEventListener('fetch', e => {
  if (e.request.mode !== 'navigate') return;          // API e file: il browser fa da sé
  e.respondWith(fetch(e.request).catch(() => new Response(
    '<!doctype html><meta charset=utf-8><meta name=viewport content="width=device-width">' +
    '<body style="background:#14161a;color:#e9ebef;font:16px system-ui;padding:24px">' + OFFLINE,
    {headers: {'content-type': 'text/html; charset=utf-8'}})));
});
