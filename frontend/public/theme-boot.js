/* Theme preload for first paint (external script, CSP-friendly) */
(function () {
  var key = 'emview.theme'
  var pref = localStorage.getItem(key)
  if (pref !== 'light' && pref !== 'dark' && pref !== 'system') {
    pref = 'system'
  }
  var prefersDark = window.matchMedia
    && window.matchMedia('(prefers-color-scheme: dark)').matches
  var applied = (pref === 'light' || pref === 'dark')
    ? pref
    : (prefersDark ? 'dark' : 'light')
  var root = document.documentElement
  root.setAttribute('data-theme', applied)
  root.style.colorScheme = applied
  var bootBg = applied === 'light' ? '#f3f1ec' : '#05070b'
  var bootText = applied === 'light' ? '#2c3338' : '#f8fafc'
  root.style.backgroundColor = bootBg
  root.style.color = bootText
})()
