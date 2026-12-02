// Turns embedded Instagram and X posts into the real posts, using each platform's official
// embed script. The scripts load only on pages that actually contain such a post.
// Call HLEmbeds.load() again after adding posts to a page (the homepage does this).
window.HLEmbeds = (() => {
  const loaded = {};
  function addScript(name, src, onReady) {
    if (loaded[name]) { onReady(); return; }
    loaded[name] = true;
    const s = document.createElement('script');
    s.src = src; s.async = true; s.charset = 'utf-8';
    document.body.appendChild(s);
  }
  function load() {
    if (document.querySelector('blockquote.twitter-tweet')) {
      addScript('x', 'https://platform.twitter.com/widgets.js',
        () => window.twttr && window.twttr.widgets && window.twttr.widgets.load());
    }
    if (document.querySelector('blockquote.instagram-media')) {
      addScript('instagram', 'https://www.instagram.com/embed.js',
        () => window.instgrm && window.instgrm.Embeds.process());
    }
  }
  document.addEventListener('DOMContentLoaded', load);
  return { load };
})();
