// Only controlled campaign slugs cross pages. Never copy location.search or referrer.
(() => {
  if (navigator.doNotTrack === '1') return;
  const key = 'sarela.campaign';
  const clean = input => {
    const tags = {};
    for (const name of ['utm_source','utm_medium','utm_campaign','utm_content']) {
      const value = String(input[name] || '').toLowerCase();
      if (/^[a-z][a-z0-9_-]{0,47}$/.test(value)) tags[name] = value;
    }
    return tags;
  };
  let tags = clean(Object.fromEntries(new URLSearchParams(location.search)));
  try {
    if (Object.keys(tags).length) {
      sessionStorage.setItem(key, JSON.stringify({tags, expires:Date.now()+600000}));
    } else {
      const saved = JSON.parse(sessionStorage.getItem(key));
      if (saved?.expires > Date.now()) tags = clean(saved.tags);
    }
  } catch {}
  window.sarelaTags = tags;
})();
