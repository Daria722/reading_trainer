document.addEventListener('DOMContentLoaded', () => {
  const toggleBtn = document.getElementById('review-toggle');
  if (toggleBtn) {
    const targetSelector = toggleBtn.getAttribute('data-target');
    const targetEl = targetSelector ? document.querySelector(targetSelector) : null;
    const showText = toggleBtn.getAttribute('data-show-text') || toggleBtn.textContent.trim();
    const hideText = toggleBtn.getAttribute('data-hide-text') || 'Скрыть разбор';

    toggleBtn.addEventListener('click', () => {
      if (!targetEl) return;
      const expanded = toggleBtn.getAttribute('aria-expanded') === 'true';
      const nextState = !expanded;
      toggleBtn.setAttribute('aria-expanded', String(nextState));
      targetEl.hidden = !nextState;
      toggleBtn.textContent = nextState ? hideText : showText;
    });
  }

  document.querySelectorAll('.hint-btn').forEach((btn) => {
    const targetSelector = btn.getAttribute('data-target');
    const panel = targetSelector ? document.querySelector(targetSelector) : null;
    if (!panel) return;

    btn.addEventListener('click', () => {
      const expanded = btn.getAttribute('aria-expanded') === 'true';
      const nextState = !expanded;
      btn.setAttribute('aria-expanded', String(nextState));
      btn.classList.toggle('collapsed', !nextState);
      panel.hidden = !nextState;
    });
  });
});