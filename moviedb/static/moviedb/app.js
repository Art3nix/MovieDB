/* MovieDB: small progressive enhancements. Everything works without this file. */
(() => {
  const reduceMotion = matchMedia('(prefers-reduced-motion: reduce)');

  // "/" jumps to search (keyboard action: instant, no animation)
  const searchInput = document.querySelector('.search input');
  addEventListener('keydown', (event) => {
    if (event.key !== '/' || event.metaKey || event.ctrlKey || event.altKey) return;
    if (event.target.closest('input, textarea, select, [contenteditable]')) return;
    event.preventDefault();
    searchInput?.focus();
  });

  // Home shelves: previous/next buttons + edge fades that follow the scroll position
  document.querySelectorAll('[data-shelf]').forEach((shelf) => {
    const track = shelf.querySelector('.shelf__track');
    const prev = shelf.querySelector('[data-dir="prev"]');
    const next = shelf.querySelector('[data-dir="next"]');
    if (!track || !prev || !next) return;

    const update = () => {
      const canPrev = track.scrollLeft > 1;
      const canNext = track.scrollLeft < track.scrollWidth - track.clientWidth - 1;
      prev.disabled = !canPrev;
      next.disabled = !canNext;
      track.toggleAttribute('data-can-prev', canPrev);
      track.toggleAttribute('data-can-next', canNext);
    };
    const scrollByPage = (direction) => track.scrollBy({
      left: direction * track.clientWidth * 0.85,
      behavior: reduceMotion.matches ? 'auto' : 'smooth',
    });

    prev.addEventListener('click', () => scrollByPage(-1));
    next.addEventListener('click', () => scrollByPage(1));
    track.addEventListener('scroll', update, { passive: true });
    new ResizeObserver(update).observe(track);
    update();
  });

  // Date watched: default to today (local time), and don't allow the future
  const now = new Date();
  const today = new Date(now.getTime() - now.getTimezoneOffset() * 60000).toISOString().slice(0, 10);
  document.querySelectorAll('input[type="date"][data-default-today]').forEach((input) => {
    input.max = today;
    if (!input.value) input.value = today;
  });

  // Register: the "retype password" field has to match
  const password = document.querySelector('[data-password]');
  const confirm = document.querySelector('[data-password-confirm]');
  if (password && confirm) {
    const check = () => confirm.setCustomValidity(confirm.value === password.value ? '' : 'Passwords do not match');
    password.addEventListener('input', check);
    confirm.addEventListener('input', check);
  }
})();
