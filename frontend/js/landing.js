/**
 * AgriNova - Wellbeing-OS Inspired Landing Controller
 * Minimal liquid-glass navigation bar, hover dropdowns, and mobile menu.
 */

const landingModule = {
  initialized: false,

  init() {
    if (this.initialized) return;
    const rootEl = document.getElementById('landing-view');
    if (!rootEl) return;
    this.initialized = true;

    const navItems = [
      ['Detection', [
        ['Leaf Disease Scan', 'disease'],
        ['Pest Detection', 'pest'],
        ['Live Field Camera', 'camera']
      ]],
      ['Field Monitoring', [
        ['Soil Moisture', 'soil'],
        ['Air Temp & Humidity', 'soil'],
        ['Irrigation Guide', 'soil']
      ]],
      ['Alerts & Guidance', [
        ['Phone Push Alerts', 'notifications'],
        ['AI Farm Assistant', 'assistant']
      ]],
      ['Dashboard', 'home']
    ];

    const chev = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="m6 9 6 6 6-6"/></svg>';
    const itemsBox = document.getElementById('wo-items');
    const mobileMenu = document.getElementById('wo-mm');
    let mobileHtml = '';

    if (itemsBox) {
      itemsBox.innerHTML = '';
      navItems.forEach(([label, target]) => {
        const dd = document.createElement('div');
        dd.className = 'wo-dd';
        if (Array.isArray(target)) {
          dd.innerHTML = `<button type="button" class="wo-nb">${label}${chev}</button><div class="wo-menu liquid-glass">${target.map(([subLabel, page]) => `<a href="#" data-jump-page="${page}">${subLabel}</a>`).join('')}</div>`;
          dd.addEventListener('mouseenter', () => dd.classList.add('open'));
          dd.addEventListener('mouseleave', () => dd.classList.remove('open'));
          dd.querySelector('.wo-nb')?.addEventListener('click', () => dd.classList.toggle('open'));
          dd.querySelectorAll('[data-jump-page]').forEach((a) => {
            a.addEventListener('click', (e) => {
              e.preventDefault();
              dd.classList.remove('open');
              if (window.authModule) window.authModule.enterWorkspaceTo(a.dataset.jumpPage);
            });
          });
          mobileHtml += `<div class="wo-mg"><button type="button" class="wo-mt">${label}</button>${target.map(([s, p]) => `<a class="wo-ms" href="#" data-jump-page="${p}">${s}</a>`).join('')}</div>`;
        } else {
          dd.innerHTML = `<a class="wo-nb" href="#" data-jump-page="${target}">${label}</a>`;
          dd.querySelector('[data-jump-page]')?.addEventListener('click', (e) => {
            e.preventDefault();
            if (window.authModule) window.authModule.enterWorkspaceTo(target);
          });
          mobileHtml += `<div class="wo-mg"><a class="wo-mt" href="#" data-jump-page="${target}">${label}</a></div>`;
        }
        itemsBox.appendChild(dd);
      });
    }

    if (mobileMenu) {
      mobileMenu.innerHTML = `${mobileHtml}<div class="wo-mf">
        <button type="button" class="wo-mt" id="ln-m-signin-btn" onclick="authModule.openModal('login')">Log in</button>
        <button type="button" class="wo-try liquid-glass" id="ln-m-register-btn" onclick="authModule.openModal('register')">Get Started</button>
      </div>`;
      mobileMenu.querySelectorAll('[data-jump-page]').forEach((a) => {
        a.addEventListener('click', (e) => {
          e.preventDefault();
          mobileMenu.classList.remove('open');
          document.getElementById('wo-mb')?.classList.remove('open');
          if (window.authModule) window.authModule.enterWorkspaceTo(a.dataset.jumpPage);
        });
      });
    }

    const mb = document.getElementById('wo-mb');
    if (mb && mobileMenu) {
      mb.addEventListener('click', () => {
        mb.classList.toggle('open');
        mobileMenu.classList.toggle('open');
      });
    }
  }
};

window.landingModule = landingModule;
