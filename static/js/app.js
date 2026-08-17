(() => {
  const intro = document.getElementById('veyraIntro');
  if (intro && !document.documentElement.classList.contains('veyra-intro-seen')) {
    document.body.style.overflow = 'hidden';
    window.setTimeout(() => {
      intro.classList.add('is-leaving');
      document.body.style.overflow = '';
      try { sessionStorage.setItem('veyra_intro_seen', '1'); } catch (e) {}
      window.setTimeout(() => intro.remove(), 480);
    }, 1850);
  }

  window.setTimeout(() => {
    document.querySelectorAll('.flash').forEach(el => {
      el.style.transition = 'opacity .35s, transform .35s';
      el.style.opacity = '0';
      el.style.transform = 'translateY(-8px)';
      window.setTimeout(() => el.remove(), 400);
    });
  }, 3500);
})();

// Veyra v6: navegación cinematográfica y profundidad suave del hero.
(() => {
  const hero = document.querySelector('.hero');
  if (hero && !window.matchMedia('(prefers-reduced-motion: reduce)').matches) {
    let ticking = false;
    const updateHero = () => {
      const y = Math.min(window.scrollY * 0.12, 55);
      hero.style.backgroundPosition = `center calc(22% + ${y}px)`;
      ticking = false;
    };
    window.addEventListener('scroll', () => {
      if (!ticking) { requestAnimationFrame(updateHero); ticking = true; }
    }, { passive: true });
  }
})();
