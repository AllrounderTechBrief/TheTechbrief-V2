/* Analytics load ONLY after "Accept". Declining is as easy as accepting, and the choice can be changed from any page ("Cookie settings"). */
(function () {
  var ID = 'G-YCJEGDPW7G', KEY = 'ttb_choice', DAYS = 180;
  function read() { try { var c = JSON.parse(localStorage.getItem(KEY)); return c && Date.now() - c.t < DAYS * 864e5 ? c.v : null; } catch (e) { return null; } }
  function save(v) { try { localStorage.setItem(KEY, JSON.stringify({ v: v, t: Date.now() })); localStorage.removeItem('cookieConsent'); localStorage.removeItem('ttb_consent'); } catch (e) { } }
  function start() {
    if (window.gtag) return;
    window['ga-disable-' + ID] = false;
    window.dataLayer = window.dataLayer || []; window.gtag = function () { dataLayer.push(arguments); };
    gtag('consent', 'default', { analytics_storage: 'granted', ad_storage: 'denied', ad_user_data: 'denied', ad_personalization: 'denied' });
    gtag('js', new Date()); gtag('config', ID, { allow_google_signals: false, allow_ad_personalization_signals: false });
    var s = document.createElement('script'); s.async = true; s.src = 'https://www.googletagmanager.com/gtag/js?id=' + ID; document.head.appendChild(s);
  }
  function stop() {
    window['ga-disable-' + ID] = true;
    document.cookie.split(';').forEach(function (c) { var n = c.split('=')[0].trim(); if (/^_g(a|id|at)/.test(n)) ['', '; domain=.' + location.hostname.replace(/^www\./, '')].forEach(function (d) { document.cookie = n + '=; expires=Thu, 01 Jan 1970 00:00:00 GMT; path=/' + d; }); });
  }
  function ask() {
    if (document.getElementById('consent')) return;
    var b = document.createElement('div'); b.id = 'consent'; b.setAttribute('role', 'dialog'); b.setAttribute('aria-labelledby', 'consent-t');
    b.innerHTML = '<style>#consent{position:fixed;z-index:9999;left:16px;right:16px;bottom:16px;max-width:560px;margin:auto;background:#111318;color:#fff;border-radius:16px;padding:20px 22px;font:15px/1.5 "Schibsted Grotesk Variable",system-ui,sans-serif;box-shadow:0 20px 60px #0008}#consent b{display:block;font-size:17px;margin-bottom:4px}#consent p{margin:0 0 14px;color:#d4d7e0}#consent a{color:#fff}#consent div{display:flex;gap:10px}#consent button{flex:1;min-height:46px;border-radius:10px;border:2px solid #fff;background:#fff;color:#111318;font:600 15px inherit;font-family:inherit;cursor:pointer}#consent button:focus-visible{outline:3px solid #ffe14a;outline-offset:2px}</style>' +
      '<b id="consent-t">May we count visits?</b><p>With your permission, Google Analytics sets cookies and tells us which pages are read. No ads, no selling of data. You can change this at any time under “Cookie settings” at the bottom of the page. <a href="/legal/privacy.html">Privacy policy</a></p><div><button type="button" data-v="no">Decline</button><button type="button" data-v="yes">Accept</button></div>';
    b.addEventListener('click', function (e) { var v = e.target.getAttribute && e.target.getAttribute('data-v'); if (!v) return; save(v); b.remove(); v === 'yes' ? start() : stop(); });
    document.body.appendChild(b);
  }
  var c = read();
  if (c === 'yes') start();
  else if (!c && !navigator.globalPrivacyControl) ask();
  document.addEventListener('click', function (e) { var a = e.target.closest && e.target.closest('[data-cookie-settings]'); if (a) { e.preventDefault(); ask(); } });
  if (!document.querySelector('[data-cookie-settings]')) { var f = document.querySelector('footer .footer-bottom') || document.querySelector('footer'); if (f) { var l = document.createElement('a'); l.href = '#'; l.textContent = 'Cookie settings'; l.setAttribute('data-cookie-settings', ''); f.appendChild(l); } }
})();
