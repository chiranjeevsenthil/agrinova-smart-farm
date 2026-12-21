/**
 * AgriNova - Interactive Landing Showcase Controller
 * Adapts the Flowmead meadow-and-automation interaction pattern to AgriNova
 * with zero external media dependencies and automatic pause when workspace opens.
 */

const landingModule = {
  rafId: null,
  initialized: false,

  init() {
    if (this.initialized) return;
    const rootEl = document.getElementById('landing-view');
    if (!rootEl) return;
    this.initialized = true;

    const D = document;
    const $ = (s, r) => (r || rootEl).querySelector(s);
    const $$ = (s, r) => [].slice.call((r || rootEl).querySelectorAll(s));
    const reduce = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    const unitPx = () => Math.min(window.innerWidth / 144, 11.2);

    rootEl.classList.add('ln-js');
    requestAnimationFrame(() => requestAnimationFrame(() => rootEl.classList.add('ln-in')));

    // Prevent dummy '#' links inside preview mockup from scrolling
    $$('.ln-dash a[href="#"]').forEach((a) => {
      a.addEventListener('click', (e) => e.preventDefault());
    });

    // Trusted crop marquee ticker
    const crops = [
      ['Tomato', '<circle cx="12" cy="13" r="6" stroke-width="2.2"/><path d="M12 7c0-2 2-3 4-3" stroke-width="2.2"/>'],
      ['Paddy Rice', '<path d="M12 20V6M12 10l-4-2M12 13l4-2M12 16l-4-2" stroke-width="2.2"/>'],
      ['Wheat', '<path d="M12 21V5M9 8l3 2 3-2M9 12l3 2 3-2M9 16l3 2 3-2" stroke-width="2.1"/>'],
      ['Maize', '<ellipse cx="12" cy="12" rx="4.5" ry="7.5" stroke-width="2.2"/><path d="M8 14c-1.5 2-1 5 4 6M16 14c1.5 2 1 5-4 6" stroke-width="2"/>'],
      ['Potato', '<ellipse cx="12" cy="12" rx="7" ry="5" stroke-width="2.2"/><circle cx="9.5" cy="11" r="0.9" fill="currentColor"/><circle cx="14.5" cy="13" r="0.9" fill="currentColor"/>'],
      ['Chili Pepper', '<path d="M15 6c1 3 1 9-4 13-2 1.5-4.5 1-5-1 2.5-2 4.5-6 5-11z" stroke-width="2.2"/><path d="M13 6c0-1.5 1.5-2.5 3-2" stroke-width="2.2"/>'],
      ['Cotton', '<circle cx="9" cy="13" r="3.5" stroke-width="2.1"/><circle cx="15" cy="13" r="3.5" stroke-width="2.1"/><circle cx="12" cy="8.5" r="3.5" stroke-width="2.1"/>'],
      ['Banana', '<path d="M6 17c5 1 11-3 12-11-2 4-7 7-12 7z" stroke-width="2.2"/>']
    ];
    const track = $('#ln-track');
    if (track) {
      const ul = '<ul>' + crops.map((c) => `<li><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round">${c[1]}</svg>${c[0]}</li>`).join('') + '</ul>';
      track.innerHTML = ul + ul + ul + ul;
    }

    // Shared pointer coordinates
    let mx = 0.5;
    let my = 0.4;
    let hasPointer = false;
    window.addEventListener('pointermove', (e) => {
      mx = e.clientX / Math.max(1, window.innerWidth);
      my = e.clientY / Math.max(1, window.innerHeight);
      hasPointer = true;
    }, { passive: true });

    // Interactive Preview Dashboard: tilt, draggable crop steps, zoom
    const dash = $('#ln-dash');
    const stage = $('#ln-stage');
    const nodes = $$('.ln-node', stage);
    let zoom = 0.84;
    let crx = 0;
    let cry = 0;
    const home = nodes.map((n) => [parseFloat(n.dataset.x || '0'), parseFloat(n.dataset.y || '0')]);
    let pos = home.map((p) => p.slice());

    const placeNodes = () => {
      if (!stage) return;
      const r = unitPx();
      nodes.forEach((n, i) => {
        n.style.transform = `translate(${(pos[i][0] * r).toFixed(1)}px, ${(pos[i][1] * r).toFixed(1)}px)`;
      });
      linkNodes();
    };

    const getPort = (i, side) => {
      const n = nodes[i];
      if (!n) return [0, 0];
      const r = unitPx();
      const w = n.offsetWidth;
      const h = n.offsetHeight;
      const x = pos[i][0] * r;
      const y = pos[i][1] * r;
      return side === 'r' ? [x + w, y + h / 2] : [x, y + h / 2];
    };

    const makeCurve = (a, b) => {
      const dx = Math.max(28, Math.abs(b[0] - a[0]) * 0.5);
      return `M${a[0]} ${a[1]} C${a[0] + dx} ${a[1]} ${b[0] - dx} ${b[1]} ${b[0]} ${b[1]}`;
    };

    const linkNodes = () => {
      const c1 = $('#ln-c1');
      const c2 = $('#ln-c2');
      if (c1 && nodes.length >= 2) c1.setAttribute('d', makeCurve(getPort(0, 'r'), getPort(1, 'l')));
      if (c2 && nodes.length >= 3) c2.setAttribute('d', makeCurve(getPort(0, 'r'), getPort(2, 'l')));
    };

    let savedTimer = null;
    const markDirty = () => {
      const s = $('#ln-saved-text');
      if (!s) return;
      s.textContent = 'Updating...';
      clearTimeout(savedTimer);
      savedTimer = setTimeout(() => { s.textContent = 'Synced live'; }, 850);
    };

    nodes.forEach((n, i) => {
      let sx = 0;
      let sy = 0;
      let ox = 0;
      let oy = 0;
      n.addEventListener('pointerdown', (e) => {
        try { n.setPointerCapture(e.pointerId); } catch (_) {}
        n.classList.add('drag');
        sx = e.clientX;
        sy = e.clientY;
        ox = pos[i][0];
        oy = pos[i][1];
        const hint = $('#ln-hint');
        if (hint) hint.style.opacity = '0';
        markDirty();
      });
      n.addEventListener('pointermove', (e) => {
        if (!n.classList.contains('drag')) return;
        const r = unitPx() * zoom;
        pos[i][0] = Math.max(0, Math.min(54, ox + (e.clientX - sx) / r));
        pos[i][1] = Math.max(7, Math.min(31, oy + (e.clientY - sy) / r));
        placeNodes();
      });
      const up = () => n.classList.remove('drag');
      n.addEventListener('pointerup', up);
      n.addEventListener('pointercancel', up);
    });

    const setZoom = (z) => {
      zoom = Math.max(0.64, Math.min(1.12, z));
      const zv = $('#ln-zv');
      if (zv) zv.textContent = `${Math.round(zoom * 100)}%`;
      if (stage) stage.style.transform = `scale(${(zoom / 0.84).toFixed(3)})`;
    };

    const zi = $('#ln-zi');
    const zo = $('#ln-zo');
    const undo = $('#ln-undo');
    const pub = $('#ln-pub');
    if (zi) zi.addEventListener('click', () => setZoom(zoom + 0.1));
    if (zo) zo.addEventListener('click', () => setZoom(zoom - 0.1));
    if (undo) undo.addEventListener('click', () => {
      pos = home.map((p) => p.slice());
      setZoom(0.84);
      placeNodes();
      markDirty();
    });
    if (pub) pub.addEventListener('click', function () {
      const on = this.classList.toggle('done');
      this.textContent = on ? 'Monitoring Active ✓' : 'Enable Alerts';
    });

    placeNodes();
    if (D.fonts && D.fonts.ready) D.fonts.ready.then(placeNodes);
    window.addEventListener('resize', placeNodes);

    // Card 1: Springy linked orbs (Soil Moisture & Air Weather sync)
    const k1 = $('#ln-k1');
    const orbs = $$('.ln-orb', k1);
    const ol = $('#ln-ol');
    const orbHome = [[18.5, 10.5], [28.0, 18.2]];
    const orbState = orbHome.map((p) => ({ x: p[0], y: p[1], vx: 0, vy: 0, hx: p[0], hy: p[1], held: false }));
    let k1In = false;
    let k1Mouse = [0, 0];

    if (k1) {
      k1.addEventListener('pointerenter', () => { k1In = true; });
      k1.addEventListener('pointerleave', () => { k1In = false; });
      k1.addEventListener('pointermove', (e) => {
        const b = k1.getBoundingClientRect();
        const r = unitPx();
        k1Mouse = [(e.clientX - b.left) / r, (e.clientY - b.top) / r];
      });
      orbs.forEach((el, i) => {
        el.addEventListener('pointerdown', (e) => {
          try { el.setPointerCapture(e.pointerId); } catch (_) {}
          orbState[i].held = true;
          el.classList.add('drag');
        });
        const up = () => {
          orbState[i].held = false;
          el.classList.remove('drag');
        };
        el.addEventListener('pointerup', up);
        el.addEventListener('pointercancel', up);
      });
    }

    const stepOrbs = (dt) => {
      if (!k1 || orbs.length < 2 || !ol) return;
      const r = unitPx();
      const targetLen = 12.2;
      orbState.forEach((o) => {
        if (o.held) {
          o.vx = ((k1Mouse[0] - o.x) / dt) * 0.02;
          o.vy = ((k1Mouse[1] - o.y) / dt) * 0.02;
          o.x = k1Mouse[0];
          o.y = k1Mouse[1];
          return;
        }
        let ax = (o.hx - o.x) * 38;
        let ay = (o.hy - o.y) * 38;
        if (k1In) {
          const dx = k1Mouse[0] - o.x;
          const dy = k1Mouse[1] - o.y;
          const d = Math.sqrt(dx * dx + dy * dy) + 0.01;
          const f = Math.max(0, 1 - d / 20) * 65;
          ax += (dx / d) * f;
          ay += (dy / d) * f;
        }
        const damp = Math.pow(0.02, dt);
        o.vx = (o.vx + ax * dt) * damp;
        o.vy = (o.vy + ay * dt) * damp;
        o.x += o.vx * dt;
        o.y += o.vy * dt;
      });
      const a = orbState[0];
      const b = orbState[1];
      const dx = b.x - a.x;
      const dy = b.y - a.y;
      const d = Math.sqrt(dx * dx + dy * dy) || 1;
      const err = ((d - targetLen) / d) * 0.5;
      const wa = a.held ? 0 : (b.held ? 1 : 0.5);
      const wb = b.held ? 0 : (a.held ? 1 : 0.5);
      a.x += dx * err * wa * 1.2;
      a.y += dy * err * wa * 1.2;
      b.x -= dx * err * wb * 1.2;
      b.y -= dy * err * wb * 1.2;
      orbState.forEach((o, i) => {
        orbs[i].style.transform = `translate(${(o.x * r).toFixed(1)}px, ${(o.y * r).toFixed(1)}px)`;
      });
      ol.setAttribute('x1', (a.x * r).toFixed(1));
      ol.setAttribute('y1', (a.y * r).toFixed(1));
      ol.setAttribute('x2', (b.x * r).toFixed(1));
      ol.setAttribute('y2', (b.y * r).toFixed(1));
    };

    // Card 2: Interactive workflow pulse
    const k2 = $('#ln-k2');
    const fol = $('#ln-fol');
    const folText = $('#ln-folT');
    const fns = $$('.ln-fn', k2);
    const fls = $$('.ln-fl', k2);
    const folPos = { x: 56, y: 19, tx: 56, ty: 19 };
    const badges = ['healthy crop', 'scan verified', 'save alert'];
    let k2In = false;

    if (k2) {
      k2.addEventListener('pointerenter', () => { k2In = true; });
      k2.addEventListener('pointerleave', () => {
        k2In = false;
        folPos.tx = 56;
        folPos.ty = 19;
        fns.forEach((f) => f.classList.remove('hot'));
      });
      k2.addEventListener('pointermove', (e) => {
        const b = k2.getBoundingClientRect();
        const r = unitPx();
        folPos.tx = (e.clientX - b.left) / r + 1.1;
        folPos.ty = (e.clientY - b.top) / r + 1.1;
      });
      fns.forEach((f, i) => {
        f.addEventListener('pointerenter', () => {
          fns.forEach((g, j) => g.classList.toggle('hot', j === i));
          if (folText) folText.textContent = badges[i % badges.length];
          fls.forEach((l, j) => {
            if (j < i) {
              l.classList.remove('go');
              void l.offsetWidth;
              l.classList.add('go');
            }
          });
        });
      });
      let pulseI = 0;
      if (!reduce && fls.length > 0) {
        setInterval(() => {
          if (k2In || rootEl.style.display === 'none') return;
          const l = fls[pulseI % fls.length];
          l.classList.remove('go');
          void l.offsetWidth;
          l.classList.add('go');
          pulseI += 1;
        }, 1600);
      }
    }

    // Card 3: Scrubbed Moisture & Yield Stability chart
    const chart = $('#ln-chart');
    let cw = 0;
    let ch = 0;
    let cp = 0.62;
    let ct = 0.62;
    const fy = (u) => 0.72 - 0.3 * Math.pow(u, 2.2) - 0.035 * Math.sin(u * 5.2) * (1 - u);
    const drawChart = () => {
      if (!chart) return;
      cw = chart.clientWidth;
      ch = chart.clientHeight;
      if (cw <= 0 || ch <= 0) return;
      let d = '';
      const n = 60;
      for (let i = 0; i <= n; i += 1) {
        const u = i / n;
        d += `${i ? 'L' : 'M'}${(u * cw).toFixed(1)} ${(fy(u) * ch).toFixed(1)}`;
      }
      const curve = $('#ln-curve');
      const area = $('#ln-area');
      if (curve) curve.setAttribute('d', d);
      if (area) area.setAttribute('d', `${d}L${cw} ${ch}L0 ${ch}Z`);
    };

    if (chart) {
      chart.addEventListener('pointerleave', () => { ct = 0.62; });
      chart.addEventListener('pointermove', (e) => {
        const b = chart.getBoundingClientRect();
        ct = Math.max(0.03, Math.min(0.98, (e.clientX - b.left) / Math.max(1, b.width)));
      });
      drawChart();
      window.addEventListener('resize', drawChart);
    }

    // Intersection reveal for cards
    const cards = $$('.ln-card');
    if ('IntersectionObserver' in window) {
      const io = new IntersectionObserver((entries) => {
        entries.forEach((en) => {
          if (en.isIntersecting) {
            en.target.classList.add('on');
            io.unobserve(en.target);
          }
        });
      }, { rootMargin: '0px 0px -8% 0px' });
      cards.forEach((c) => io.observe(c));
    } else {
      cards.forEach((c) => c.classList.add('on'));
    }

    // Main animation loop (automatically sleeps while workspace is open)
    let last = performance.now();
    const loop = (now) => {
      const dt = Math.min(0.033, (now - last) / 1000) || 0.016;
      last = now;

      if (rootEl.style.display !== 'none') {
        const r = unitPx();
        if (dash) {
          const trx = hasPointer ? (my - 0.6) * -6.5 : 0;
          const tryVal = hasPointer ? (mx - 0.5) * 8.5 : 0;
          crx += (trx - crx) * 0.08;
          cry += (tryVal - cry) * 0.08;
          const ty = -Math.abs(cry) * 0.12 - (hasPointer ? (1 - my) * 1.2 : 0);
          dash.style.setProperty('--rx', `${crx.toFixed(3)}deg`);
          dash.style.setProperty('--ry', `${cry.toFixed(3)}deg`);
          dash.style.setProperty('--ty', `${ty.toFixed(3)}rem`);
        }
        if (k1 && k1.getBoundingClientRect().top < window.innerHeight) {
          stepOrbs(dt);
        }
        if (fol) {
          folPos.x += (folPos.tx - folPos.x) * 0.2;
          folPos.y += (folPos.ty - folPos.y) * 0.2;
          fol.style.transform = `translate(${(folPos.x * r).toFixed(1)}px, ${(folPos.y * r).toFixed(1)}px)`;
        }
        if (chart && cw > 0 && ch > 0) {
          cp += (ct - cp) * 0.14;
          const x = cp * cw;
          const y = fy(cp) * ch;
          const dot = $('#ln-dot');
          const lead = $('#ln-lead');
          const pct = $('#ln-pct');
          const vl = $('#ln-vl');
          if (dot) dot.style.transform = `translate(${x.toFixed(1)}px, ${y.toFixed(1)}px)`;
          if (lead) {
            lead.style.transform = `translate(${x.toFixed(1)}px, ${y.toFixed(1)}px)`;
            lead.textContent = `${Math.round(42 + cp * 36)}% Moisture`;
          }
          if (pct) pct.textContent = `+${Math.round(6 + cp * 22)}%`;
          if (vl) {
            vl.setAttribute('x1', x.toFixed(1));
            vl.setAttribute('x2', x.toFixed(1));
            vl.setAttribute('y1', y.toFixed(1));
            vl.setAttribute('y2', ch.toFixed(1));
          }
        }
      }
      this.rafId = requestAnimationFrame(loop);
    };
    this.rafId = requestAnimationFrame(loop);
  }
};

window.landingModule = landingModule;
