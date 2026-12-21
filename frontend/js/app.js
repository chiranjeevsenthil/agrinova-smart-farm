/**
 * AgriNova - Main Application Controller (SPA Router & Global State)
 */

const app = {
  currentPage: 'home',
  txPacketCount: 0,
  lastCamOnline: null,
  lastSoilOnline: null,
  seenNotifIds: new Set(),
  notifBaselineLoaded: false,

  t(key, fallback) {
    return window.i18n ? window.i18n.t(key) : (fallback || key);
  },

  updatePageHeading() {
    const heading = document.getElementById('page-heading');
    if (heading) heading.textContent = this.t(`title_${this.currentPage}`, this.currentPage);
  },

  applyStatusTexts() {
    const camDot = document.getElementById('top-cam-dot');
    const camText = document.getElementById('top-cam-text');
    if (this.lastCamOnline !== null) {
      if (camDot) camDot.className = `status-dot ${this.lastCamOnline ? 'online' : 'offline'}`;
      if (camText) camText.textContent = this.lastCamOnline ? this.t('online', 'Online') : this.t('offline', 'Offline');
    }

    const soilDot = document.getElementById('top-soil-dot');
    const soilText = document.getElementById('top-soil-text');
    const dashSoilDot = document.getElementById('dash-soil-dot');
    const dashSoilText = document.getElementById('dash-soil-status-text');
    const soilBadge = document.getElementById('soil-board-live-badge');
    const sysCam = document.getElementById('sys-cam-status');
    const sysSoil = document.getElementById('sys-soil-status');

    if (this.lastCamOnline !== null) {
      if (sysCam) {
        sysCam.textContent = this.lastCamOnline ? this.t('online', 'Online') : this.t('offline', 'Offline');
        sysCam.style.color = this.lastCamOnline ? '#059669' : '#ef4444';
      }
    }

    if (this.lastSoilOnline === true) {
      if (soilDot) soilDot.className = 'status-dot online';
      if (soilText) {
        const hasVal = window.soilModule && window.soilModule.hasLoadedReading;
        soilText.textContent = hasVal
          ? `${Number(window.soilModule.currentMoisture || 0).toFixed(1)}%`
          : this.t('online', 'Online');
      }
      if (dashSoilDot) dashSoilDot.className = 'status-dot online';
      if (dashSoilText) {
        dashSoilText.textContent = this.t('connected', 'Connected');
        dashSoilText.style.color = '#059669';
      }
      if (soilBadge) {
        soilBadge.textContent = this.t('online', 'Online');
        soilBadge.style.color = '#059669';
      }
      if (sysSoil) {
        sysSoil.textContent = this.t('online', 'Online');
        sysSoil.style.color = '#059669';
      }
    } else if (this.lastSoilOnline === false) {
      if (soilDot) soilDot.className = 'status-dot offline';
      if (soilText) soilText.textContent = this.t('offline', 'Offline');
      if (dashSoilDot) dashSoilDot.className = 'status-dot offline';
      if (dashSoilText) {
        dashSoilText.textContent = this.t('offline_waiting', 'Offline');
        dashSoilText.style.color = '#ef4444';
      }
      if (soilBadge) {
        soilBadge.textContent = this.t('offline_waiting', 'Offline');
        soilBadge.style.color = '#ef4444';
      }
      if (sysSoil) {
        sysSoil.textContent = this.t('offline', 'Offline');
        sysSoil.style.color = '#ef4444';
      }
    }
  },

  init() {
    this.initTheme();
    this.setupNavigation();
    this.setupMobileToggle();
    this.initToastContainer();

    if (window.i18n) window.i18n.init();
    if (window.authModule) window.authModule.init();

    this.checkGlobalStatus();
    this.loadNotifications();
    this.loadMobileAlertConfig();
    this.updateDashboardStats();
    setInterval(() => this.checkGlobalStatus(), 8000);
    setInterval(() => this.loadNotifications(), 15000);
    setInterval(() => this.updateDashboardStats(), 20000);

    // Initialize submodules
    if (window.cameraModule) window.cameraModule.init();
    if (window.soilModule) window.soilModule.init();
    if (window.detectionModule) window.detectionModule.init();
    if (window.assistantModule) window.assistantModule.init();

    if (window.i18n) window.i18n.refreshDynamicViews();
    console.log('[AgriNova] Frontend Initialized Successfully.');
  },

  initTheme() {
    const saved = localStorage.getItem('agrinova_theme') || 'emerald';
    this.setTheme(saved, false, false);
  },

  setTheme(theme, notify = true, persistDb = true) {
    const valid = ['emerald', 'midnight', 'harvest'].includes(theme) ? theme : 'emerald';
    document.documentElement.setAttribute('data-theme', valid);
    localStorage.setItem('agrinova_theme', valid);

    const sel = document.getElementById('theme-selector');
    if (sel && sel.value !== valid) sel.value = valid;

    if (window.soilModule && window.soilModule.refreshThemeColors) {
      window.soilModule.refreshThemeColors();
    }
    if (persistDb && window.authModule && window.authModule.savePreference) {
      window.authModule.savePreference({ preferred_theme: valid });
    }
    if (notify && this.showToast) {
      this.showToast(`🎨 Theme: ${valid.charAt(0).toUpperCase() + valid.slice(1)}`);
    }
  },

  async checkGlobalStatus() {
    try {
      const res = await fetch('/api/status');
      if (!res.ok) return;
      const data = await res.json();

      // Increment live transaction pulse counter
      this.txPacketCount += 1;
      const txEl = document.getElementById('tx-packet-count');
      if (txEl) txEl.textContent = `${this.txPacketCount}`;

      // Update ESP32-CAM Status & Sync Live IP
      if (data.esp32_cam && data.esp32_cam.ip && window.cameraModule && window.cameraModule.ip !== data.esp32_cam.ip) {
        window.cameraModule.ip = data.esp32_cam.ip;
        if (this.currentPage === 'camera') window.cameraModule.startLiveStream();
      }
      this.lastCamOnline = Boolean(data.esp32_cam && data.esp32_cam.status === 'online');
      this.lastSoilOnline = Boolean(data.soil_board && data.soil_board.status === 'online');
      if (data.soil_board?.last_reading?.moisture_pct !== undefined && window.soilModule && !window.soilModule.hasLoadedReading && data.soil_board?.valid) {
        window.soilModule.sensorStatus = data.soil_board.status;
        window.soilModule.sensorValid = true;
        window.soilModule.updateGaugeUI(Number(data.soil_board.last_reading.moisture_pct), data.soil_board.last_reading);
      }
      if (data.dht11 && window.soilModule && window.soilModule.updateDhtUI) {
        window.soilModule.updateDhtUI(data.dht11);
      }
      this.applyStatusTexts();
    } catch (e) {
      console.warn('[AgriNova] Status check error:', e);
    }
  },

  // Setup sidebar navigation clicks
  setupNavigation() {
    const navLinks = document.querySelectorAll('.nav-link');
    navLinks.forEach(link => {
      link.addEventListener('click', (e) => {
        e.preventDefault();
        const targetPage = link.getAttribute('data-page');
        this.navigateTo(targetPage);
      });
    });
  },

  // Switch SPA page view
  navigateTo(pageId) {
    const activeView = document.getElementById(`view-${pageId}`);
    if (!activeView) return;

    this.currentPage = pageId;

    // Update active view
    const views = document.querySelectorAll('.page-view');
    views.forEach(v => v.classList.remove('active'));
    activeView.classList.add('active');

    // Update active nav link
    const links = document.querySelectorAll('.nav-link');
    links.forEach(l => {
      l.classList.remove('active');
      if (l.getAttribute('data-page') === pageId) {
        l.classList.add('active');
      }
    });

    // Update topbar heading in active language
    this.updatePageHeading();

    // Only stream live video when on the camera tab to keep the website fast
    if (window.cameraModule) {
      if (pageId === 'camera') {
        window.cameraModule.startLiveStream();
      } else {
        window.cameraModule.stopLiveStream();
      }
    }

    if ((pageId === 'home' || pageId === 'dashboard' || pageId === 'soil') && window.soilModule && window.soilModule.onViewActivated) {
      window.soilModule.onViewActivated();
    }

    // Close mobile sidebar if open
    const sidebar = document.getElementById('sidebar');
    if (sidebar) sidebar.classList.remove('open');

    // Scroll to top
    window.scrollTo({ top: 0 });
  },

  setupMobileToggle() {
    const toggleBtn = document.getElementById('mobile-toggle');
    const sidebar = document.getElementById('sidebar');

    if (toggleBtn && sidebar) {
      toggleBtn.addEventListener('click', () => {
        sidebar.classList.toggle('open');
      });
    }
  },

  // Toast Notification System
  initToastContainer() {
    let container = document.getElementById('toast-container');
    if (!container) {
      container = document.createElement('div');
      container.id = 'toast-container';
      container.style.cssText = `
        position: fixed;
        bottom: 24px;
        right: 24px;
        display: flex;
        flex-direction: column;
        gap: 8px;
        z-index: 9999;
      `;
      document.body.appendChild(container);
    }
  },

  showToast(message, duration = 3500) {
    const container = document.getElementById('toast-container');
    if (!container) return;

    const toast = document.createElement('div');
    toast.style.cssText = `
      background: rgba(18, 20, 26, 0.92);
      backdrop-filter: blur(12px);
      color: #ffffff;
      border: 1px solid rgba(255, 255, 255, 0.16);
      padding: 10px 18px;
      border-radius: 999px;
      font-size: 13px;
      font-weight: 500;
      box-shadow: 0 4px 16px rgba(0,0,0,0.15);
      animation: fadeIn 0.3s ease-in-out;
      display: flex;
      align-items: center;
      gap: 10px;
    `;
    toast.innerHTML = `<span>🌱</span><span>${message}</span>`;
    container.appendChild(toast);

    setTimeout(() => {
      toast.style.opacity = '0';
      toast.style.transform = 'translateY(8px)';
      toast.style.transition = 'all 0.3s ease';
      setTimeout(() => toast.remove(), 300);
    }, duration);
  },

  async loadNotifications() {
    try {
      const res = await fetch('/api/notifications?limit=15');
      if (!res.ok) return;
      const data = await res.json();
      const notifs = data.notifications || [];

      const list = document.getElementById('notif-container');
      const dashNotifs = document.getElementById('dash-recent-notifs');
      const badge = document.getElementById('notif-badge');
      const homeAlerts = document.getElementById('home-alerts-count');

      if (badge) {
        badge.textContent = notifs.length;
        badge.style.display = notifs.length > 0 ? 'inline-block' : 'none';
      }
      if (homeAlerts) homeAlerts.textContent = notifs.length;

      const cleanAlertMsg = (msg) => String(msg || '')
        .replace(/ESP32-CAM/gi, 'Plant Camera')
        .replace(/ESP32-WROOM-32E/gi, 'Soil Monitor')
        .replace(/Sri Eshwar IoT-U1\.0/gi, 'Soil Monitor')
        .replace(/GC2145 2MP Sensor/gi, 'HD Crop Lens')
        .replace(/DHT11/gi, 'Air Weather')
        .replace(/GPIO\s*\d+/gi, 'Field Channel')
        .replace(/Soil Moisture Sensor/gi, 'Soil Moisture')
        .replace(/Soil Sensor/gi, 'Soil Moisture')
        .replace(/Auto-Captured Defect:/gi, 'Detected Plant Issue:')
        .replace(/Photo archived\./gi, 'Photo saved to history.');

      if (this.notifBaselineLoaded) {
        const freshAlerts = notifs.filter(n => n.id && !this.seenNotifIds.has(n.id) && (n.type === 'alert' || n.type === 'warning'));
        if (freshAlerts.length > 0) {
          const newest = freshAlerts[0];
          this.triggerBrowserPushNotification(cleanAlertMsg(newest.title), cleanAlertMsg(newest.message));
        }
      }
      notifs.forEach(n => { if (n.id) this.seenNotifIds.add(n.id); });
      this.notifBaselineLoaded = true;

      if (dashNotifs) {
        if (notifs.length === 0) {
          dashNotifs.innerHTML = `<div style="color: var(--text-muted); font-size: 13px;">${this.t('no_alerts', 'No recent notifications')}</div>`;
        } else {
          dashNotifs.innerHTML = notifs.slice(0, 4).map(n => {
            const cls = n.type === 'alert' || n.type === 'warning' ? 'warning' : (n.type === 'success' ? 'success' : 'info');
            const icon = cls === 'warning' ? '⚠️' : (cls === 'success' ? '✅' : '🌱');
            return `
              <div style="display:flex; justify-content:space-between; align-items:flex-start; gap:10px; padding:8px 10px; border-radius:8px; background:var(--bg-elevated); border:1px solid var(--border); font-size:12.5px;">
                <div><strong>${icon} ${cleanAlertMsg(n.title)}</strong><div style="font-size:11.5px; color:var(--text-muted);">${cleanAlertMsg(n.message)}</div></div>
                <span style="font-size:11px; color:var(--text-muted); white-space:nowrap;">${(n.timestamp || '').slice(11, 16) || ''}</span>
              </div>
            `;
          }).join('');
        }
      }

      if (list) {
        if (notifs.length === 0) {
          list.innerHTML = `
            <div style="text-align: center; padding: 40px; color: var(--text-muted);">
              <div style="font-size: 32px; margin-bottom: 8px;">🔕</div>
              <p>${this.t('no_alerts', 'No active notifications')}</p>
            </div>
          `;
        } else {
          list.innerHTML = notifs.map(n => {
            const cls = n.type === 'alert' || n.type === 'warning' ? 'warning' : (n.type === 'success' ? 'success' : 'info');
            const icon = cls === 'warning' ? '⚠️' : (cls === 'success' ? '✅' : '🌱');
            return `
              <div class="notif-item ${cls}">
                <span class="notif-icon">${icon}</span>
                <div class="notif-body">
                  <h5>${cleanAlertMsg(n.title)}</h5>
                  <p>${cleanAlertMsg(n.message)}</p>
                </div>
                <span class="notif-time">${n.timestamp || ''}</span>
              </div>
            `;
          }).join('');
        }
      }
    } catch (e) {
      console.warn('[AgriNova] Notifications fetch error:', e);
    }
  },

  async clearNotifications() {
    try {
      await fetch('/api/notifications/clear', { method: 'POST' });
    } catch (e) {}
    await this.loadNotifications();
    this.showToast('All notifications cleared.');
  },

  async updateDashboardStats() {
    try {
      const hdrs = window.authModule ? window.authModule.getAuthHeaders() : {};
      const res = await fetch('/api/ai/history?limit=15', { headers: hdrs });
      if (!res.ok) return;
      const data = await res.json();
      const events = data.events || [];

      const cropsCsv = window.authModule?.user?.profile?.primary_crops || '';
      const fieldItems = cropsCsv.split(',').map(s => s.trim()).filter(Boolean);
      const totalFields = Math.max(1, fieldItems.length || 3);

      const diseaseAlerts = events.filter(e => e.is_diseased).length;
      const pestAlerts = events.filter(e => e.is_pest).length;
      const latest = events[0] || null;
      const unhealthyCount = (latest && (latest.is_diseased || latest.is_pest)) ? 1 : 0;
      const healthyFields = Math.max(0, totalFields - unhealthyCount);

      const setTxt = (id, v) => {
        const el = document.getElementById(id);
        if (el) el.textContent = v;
      };
      setTxt('dash-total-fields', totalFields);
      setTxt('dash-healthy-fields', healthyFields);
      setTxt('dash-disease-alerts', diseaseAlerts);
      setTxt('dash-pest-alerts', pestAlerts);

      const dashImg = document.getElementById('dash-ai-img');
      const dashPh = document.getElementById('dash-ai-img-placeholder');
      if (latest) {
        const label = latest.pest_label || latest.disease_label || 'Healthy Crop';
        setTxt('dash-ai-crop', label);
        setTxt('dash-ai-conf', `${Number(latest.confidence || 0).toFixed(1)}%`);
        setTxt('dash-ai-time', latest.time_label || latest.timestamp || '');
        const desc = document.getElementById('dash-ai-desc');
        if (desc) {
          desc.textContent = latest.is_diseased
            ? 'Disease signs found in recent plant check.'
            : (latest.is_pest ? 'Pest signs found in recent plant check.' : 'Leaves look healthy in latest check.');
        }
        if (latest.image_path && dashImg) {
          dashImg.src = '/' + latest.image_path.replace(/^\/+/, '');
          dashImg.style.display = 'block';
          if (dashPh) dashPh.style.display = 'none';
        } else {
          if (dashImg) {
            dashImg.removeAttribute('src');
            dashImg.style.display = 'none';
          }
          if (dashPh) dashPh.style.display = 'flex';
        }
      } else {
        setTxt('dash-ai-crop', this.t('awaiting_scan', 'No Recent Check'));
        setTxt('dash-ai-conf', '--%');
        setTxt('dash-ai-time', '--');
        setTxt('dash-ai-desc', this.t('awaiting_scan_desc', 'Capture or upload a leaf photo for Plant Health Analysis.'));
        if (dashImg) {
          dashImg.removeAttribute('src');
          dashImg.style.display = 'none';
        }
        if (dashPh) dashPh.style.display = 'flex';
      }
    } catch (e) {}
  },

  async saveSettings() {
    const camIp = document.getElementById('setting-cam-ip');
    if (camIp && camIp.value) {
      const ipVal = camIp.value.trim();
      window.cameraModule.ip = ipVal;
      try {
        const hdrs = window.authModule
          ? window.authModule.getAuthHeaders({ 'Content-Type': 'application/json' })
          : { 'Content-Type': 'application/json' };
        await fetch('/api/settings', {
          method: 'POST',
          headers: hdrs,
          body: JSON.stringify({ camera_ip: ipVal })
        });
      } catch (e) {}
      window.cameraModule.checkStatus();
      window.cameraModule.startLiveStream();
    }
    this.showToast('Camera connection updated! ⚙️');
  },

  triggerBrowserPushNotification(title, body) {
    if (navigator.vibrate) {
      try { navigator.vibrate([180, 90, 180]); } catch (e) {}
    }
    if (!('Notification' in window) || Notification.permission !== 'granted') return;
    try {
      const n = new Notification(title || 'AgriNova Crop Alert', {
        body: body || 'Plant issue detected in your field.',
        tag: 'agrinova-crop-alert'
      });
      n.onclick = () => {
        window.focus();
        this.navigateTo('notifications');
        n.close();
      };
    } catch (e) {}
  },

  async enableBrowserNotifications(interactive = true) {
    if (!('Notification' in window)) {
      if (interactive) this.showToast('Browser notifications are not supported on this device.');
      return;
    }
    if (Notification.permission === 'granted') {
      if (interactive) {
        this.triggerBrowserPushNotification('AgriNova Alerts Enabled', 'You will receive instant alerts here whenever crop disease or pests are detected.');
        this.showToast('✅ Device push alerts are active!');
      }
      return;
    }
    if (Notification.permission === 'denied') {
      if (interactive) this.showToast('⚠️ Please allow Notifications in your phone/browser site settings.');
      return;
    }
    const perm = await Notification.requestPermission();
    if (perm === 'granted') {
      this.triggerBrowserPushNotification('AgriNova Alerts Enabled', 'Your device will notify you immediately if crop disease or pests are detected.');
      this.showToast('✅ Device push alerts enabled!');
    } else if (interactive) {
      this.showToast('Notifications permission was not granted.');
    }
  },

  async loadMobileAlertConfig() {
    try {
      const hdrs = window.authModule ? window.authModule.getAuthHeaders() : {};
      const res = await fetch('/api/mobile-alerts/config', { headers: hdrs });
      if (!res.ok) return;
      const data = await res.json();

      const enEl = document.getElementById('mobile-alert-enabled');
      const topicEl = document.getElementById('mobile-push-topic');
      const hookEl = document.getElementById('mobile-webhook-url');
      const openLink = document.getElementById('mobile-push-open-link');
      const badge = document.getElementById('mobile-alert-badge');

      if (enEl && !enEl.matches(':focus')) enEl.checked = Boolean(data.enabled);
      if (topicEl && !topicEl.matches(':focus')) topicEl.value = data.push_topic || '';
      if (hookEl && !hookEl.matches(':focus')) hookEl.value = data.webhook_url || '';
      if (openLink && data.push_url) openLink.href = data.push_url;
      if (badge) {
        badge.textContent = data.enabled ? this.t('active', 'Active') : this.t('offline', 'Off');
        badge.style.background = data.enabled ? 'var(--primary-subtle)' : 'var(--bg-elevated)';
        badge.style.color = data.enabled ? 'var(--primary-dark)' : 'var(--text-muted)';
      }

      const aTopic = document.getElementById('alerts-push-topic');
      const aLink = document.getElementById('alerts-push-open-link');
      const aBadge = document.getElementById('alerts-phone-badge');
      if (aTopic) aTopic.textContent = data.push_topic || 'agrinova-alerts';
      if (aLink && data.push_url) aLink.href = data.push_url;
      if (aBadge) {
        aBadge.textContent = data.enabled ? 'Phone Push Ready' : 'Alerts Paused';
        aBadge.style.background = data.enabled ? 'var(--primary-subtle)' : 'var(--bg-elevated)';
        aBadge.style.color = data.enabled ? 'var(--primary-dark)' : 'var(--text-muted)';
      }
      this.renderMobileAlertLogs(data.recent_logs || []);
    } catch (e) {}
  },

  renderMobileAlertLogs(logs) {
    const html = (!logs || logs.length === 0)
      ? 'No mobile alerts dispatched yet. Use "Send to Phone" or trigger a field check.'
      : logs.slice(0, 5).map(l => {
          const ok = l.status === 'sent';
          const icon = ok ? '✅' : '⚠️';
          const ch = l.channel === 'mobile_push' ? 'Mobile Push' : (l.channel === 'sms' ? 'SMS' : 'Gateway');
          return `<div style="display:flex; justify-content:space-between; gap:8px; padding:4px 0; border-bottom:1px solid var(--border);">
            <span>${icon} <strong>${ch}</strong> — ${l.title}</span>
            <span style="color:var(--text-muted); white-space:nowrap;">${l.time_label || ''}</span>
          </div>`;
        }).join('');
    ['mobile-alert-logs-list', 'alerts-delivery-logs'].forEach(id => {
      const box = document.getElementById(id);
      if (box) box.innerHTML = html;
    });
  },

  async saveMobileAlertConfig() {
    const enabled = Boolean(document.getElementById('mobile-alert-enabled')?.checked);
    const push_topic = (document.getElementById('mobile-push-topic')?.value || '').trim();
    const webhook_url = (document.getElementById('mobile-webhook-url')?.value || '').trim();
    const phone = (document.getElementById('prof-phone')?.value || '').trim();
    try {
      const hdrs = window.authModule
        ? window.authModule.getAuthHeaders({ 'Content-Type': 'application/json' })
        : { 'Content-Type': 'application/json' };
      const res = await fetch('/api/mobile-alerts/config', {
        method: 'POST',
        headers: hdrs,
        body: JSON.stringify({ enabled, push_topic, webhook_url, phone })
      });
      if (res.ok) {
        const data = await res.json();
        const openLink = document.getElementById('mobile-push-open-link');
        if (openLink && data.push_url) openLink.href = data.push_url;
        this.renderMobileAlertLogs(data.recent_logs || []);
        this.showToast('📱 Mobile alert settings saved!');
      }
    } catch (e) {
      this.showToast('⚠️ Could not save mobile alert settings.');
    }
  },

  async testMobileAlert() {
    const push_topic = (document.getElementById('mobile-push-topic')?.value || '').trim();
    const webhook_url = (document.getElementById('mobile-webhook-url')?.value || '').trim();
    const phone = (document.getElementById('prof-phone')?.value || '').trim();
    this.showToast('📱 Sending test alert to your mobile...');
    try {
      const hdrs = window.authModule
        ? window.authModule.getAuthHeaders({ 'Content-Type': 'application/json' })
        : { 'Content-Type': 'application/json' };
      const res = await fetch('/api/mobile-alerts/test', {
        method: 'POST',
        headers: hdrs,
        body: JSON.stringify({ push_topic, webhook_url, phone })
      });
      const data = await res.json();
      this.renderMobileAlertLogs(data.recent_logs || []);
      await this.loadNotifications();
      const sentAny = (data.results || []).some(r => r.status === 'sent');
      if (sentAny) {
        this.showToast('✅ Mobile test alert delivered! Check your phone.');
      } else {
        this.showToast('🔔 Alert logged locally (subscribe to your Push Channel or add SMS gateway for phone delivery).');
      }
    } catch (e) {
      this.showToast('⚠️ Failed to send test alert.');
    }
  },

  copyMobilePushLink() {
    const url = document.getElementById('mobile-push-open-link')?.href
      || document.getElementById('alerts-push-open-link')?.href || '';
    if (!url) return;
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(url).then(() => {
        this.showToast('📋 Phone push link copied! Open it in ntfy or your mobile browser.');
      }).catch(() => this.showToast(url));
    } else {
      this.showToast(url);
    }
  },

  copyAlertsTopic() {
    const topic = (document.getElementById('alerts-push-topic')?.textContent || '').trim();
    if (!topic) return;
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(topic).then(() => {
        this.showToast(`📋 Topic "${topic}" copied! Paste it into the ntfy app on your phone.`);
      }).catch(() => this.showToast(topic));
    } else {
      this.showToast(topic);
    }
  },

  fillPhoneAlertPreset(title, message) {
    const tEl = document.getElementById('phone-alert-title');
    const mEl = document.getElementById('phone-alert-msg');
    if (tEl) tEl.value = title;
    if (mEl) mEl.value = message;
  },

  async sendCustomPhoneAlert() {
    const title = (document.getElementById('phone-alert-title')?.value || 'AgriNova Farm Alert').trim();
    const message = (document.getElementById('phone-alert-msg')?.value || '').trim();
    const push_topic = (document.getElementById('mobile-push-topic')?.value || '').trim();
    const webhook_url = (document.getElementById('mobile-webhook-url')?.value || '').trim();
    const phone = (document.getElementById('prof-phone')?.value || '').trim();

    if (!message) {
      this.showToast('⚠️ Enter an alert message to send to your phone.');
      document.getElementById('phone-alert-msg')?.focus();
      return;
    }

    const btn = document.getElementById('btn-send-phone-alert');
    if (btn) btn.disabled = true;
    this.showToast('📤 Sending alert to your phone...');
    try {
      const hdrs = window.authModule
        ? window.authModule.getAuthHeaders({ 'Content-Type': 'application/json' })
        : { 'Content-Type': 'application/json' };
      const res = await fetch('/api/mobile-alerts/send', {
        method: 'POST',
        headers: hdrs,
        body: JSON.stringify({ title, message, push_topic, webhook_url, phone })
      });
      const data = await res.json();
      if (!res.ok) {
        this.showToast(`⚠️ ${data.error || 'Could not send phone alert.'}`);
        return;
      }
      this.renderMobileAlertLogs(data.recent_logs || []);
      await this.loadNotifications();
      const sentAny = (data.results || []).some(r => r.status === 'sent');
      if (sentAny) {
        this.showToast('✅ Alert sent to your phone push channel!');
      } else {
        this.showToast('🔔 Alert saved. Open your Push Topic on your phone to receive live pushes.');
      }
    } catch (e) {
      this.showToast('⚠️ Could not reach alert service.');
    } finally {
      if (btn) btn.disabled = false;
    }
  }
};

window.app = app;

// Launch on DOM ready
document.addEventListener('DOMContentLoaded', () => {
  app.init();
});
