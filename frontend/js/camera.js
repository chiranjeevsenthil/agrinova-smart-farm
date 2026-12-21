/**
 * AgriNova - Camera Module
 * Real-Time Live Video Streaming, Shutter Flash, Instant AI Field Scouting & Flash Toggle
 */

const cameraModule = {
  ip: '10.227.27.117',
  isOnline: false,
  flashOn: false,
  monitoringActive: true,
  lastCapturedUrl: '',
  isStreaming: false,
  reconnectTimer: null,
  autoWatchActive: true,
  autoWatchPollTimer: null,
  lastSeenAutoDefectId: 0,
  autoScoutActive: false,
  autoScoutTimer: null,
  isScouting: false,

  init() {
    this.checkStatus();
    setInterval(() => this.checkStatus(), 15000);
  },

  // Start / reload live video stream via backend multi-client fan-out hub with auto-recovery
  startLiveStream() {
    const streamImg = document.getElementById('cam-live-stream');
    const placeholder = document.getElementById('cam-placeholder');
    if (this.reconnectTimer) {
      clearTimeout(this.reconnectTimer);
      this.reconnectTimer = null;
    }

    if (!this.isOnline) {
      this.isStreaming = false;
      if (streamImg) {
        streamImg.onload = null;
        streamImg.onerror = null;
        streamImg.style.display = 'none';
        if (streamImg.src) streamImg.src = '';
      }
      if (placeholder) placeholder.style.display = 'block';
      this.startAutoDefectPolling();
      return;
    }

    if (streamImg) {
      this.isStreaming = true;
      if (placeholder) placeholder.style.display = 'none';
      streamImg.style.display = 'block';

      streamImg.onload = () => {
        if (placeholder) placeholder.style.display = 'none';
        streamImg.style.display = 'block';
      };

      streamImg.onerror = () => {
        if (!this.isStreaming) return;
        console.log('[Camera] Stream interrupted, auto-reconnecting...');
        if (placeholder) placeholder.style.display = 'block';
        streamImg.style.display = 'none';
        this.reconnectTimer = setTimeout(() => {
          if (this.isStreaming && this.isOnline && window.app && window.app.currentPage === 'camera') {
            streamImg.src = `/api/camera/stream?t=${Date.now()}`;
          }
        }, 2000);
      };

      streamImg.src = `/api/camera/stream?t=${Date.now()}`;
    }
    this.startAutoDefectPolling();
  },

  // Stop / pause live stream when navigating away to prevent background lag
  stopLiveStream() {
    this.isStreaming = false;
    this.stopAutoDefectPolling();
    if (this.reconnectTimer) {
      clearTimeout(this.reconnectTimer);
      this.reconnectTimer = null;
    }
    const streamImg = document.getElementById('cam-live-stream');
    if (streamImg) {
      streamImg.onload = null;
      streamImg.onerror = null;
      if (streamImg.src) streamImg.src = '';
    }
  },

  // Ping via single-origin backend API (avoids browser CORS / timeout hangs)
  async checkStatus() {
    try {
      const bRes = await fetch('/api/status');
      if (bRes.ok) {
        const bData = await bRes.json();
        const isCamUp = Boolean(bData.esp32_cam && bData.esp32_cam.status === 'online');
        if (bData.esp32_cam && bData.esp32_cam.ip) {
          this.ip = bData.esp32_cam.ip;
        }
        this.isOnline = isCamUp;
        this.updateStatusUI(isCamUp);
        return;
      }
    } catch (e) {}

    this.isOnline = false;
    this.updateStatusUI(false);
  },

  updateStatusUI(online) {
    const t = (k, fb) => (window.i18n ? window.i18n.t(k) : fb);
    const topDot = document.getElementById('top-cam-dot');
    const topText = document.getElementById('top-cam-text');
    const dashDot = document.getElementById('dash-cam-dot');
    const dashText = document.getElementById('dash-cam-status-text');
    const homeStatus = document.getElementById('home-cam-status');
    const viewDot = document.getElementById('cam-view-dot');
    const viewStatus = document.getElementById('cam-view-status');

    if (online) {
      if (topDot) topDot.className = 'status-dot online';
      if (topText) topText.textContent = t('online', 'Online');
      if (dashDot) dashDot.className = 'status-dot online';
      if (dashText) {
        dashText.textContent = t('live_badge', 'Live');
        dashText.style.color = '#059669';
      }
      if (homeStatus) homeStatus.textContent = t('online', 'Online');
      if (viewDot) viewDot.className = 'status-dot online';
      if (viewStatus) viewStatus.textContent = t('online', 'Online');
      if (window.app && window.app.currentPage === 'camera' && !this.isStreaming) {
        this.startLiveStream();
      }
    } else {
      if (topDot) topDot.className = 'status-dot offline';
      if (topText) topText.textContent = t('offline', 'Offline');
      if (dashDot) dashDot.className = 'status-dot offline';
      if (dashText) {
        dashText.textContent = t('offline', 'Offline');
        dashText.style.color = '#dc2626';
      }
      if (homeStatus) homeStatus.textContent = t('offline', 'Offline');
      if (viewDot) viewDot.className = 'status-dot offline';
      if (viewStatus) viewStatus.textContent = t('offline', 'Offline');
      if (window.app && window.app.currentPage === 'camera') {
        const streamImg = document.getElementById('cam-live-stream');
        const placeholder = document.getElementById('cam-placeholder');
        if (streamImg) {
          streamImg.style.display = 'none';
          if (streamImg.src) streamImg.src = '';
        }
        if (placeholder) placeholder.style.display = 'block';
        this.isStreaming = false;
      }
    }
  },

  refreshLanguageUI() {
    const t = (k, fb) => (window.i18n ? window.i18n.t(k) : fb);
    this.updateStatusUI(this.isOnline);
    const flashBtn = document.getElementById('flash-toggle-btn');
    if (flashBtn) {
      flashBtn.innerHTML = this.flashOn
        ? `<span>⚡</span> <span>${t('btn_flash_off', 'Turn OFF Flash')}</span>`
        : `<span>💡</span> <span>${t('btn_flash_on', 'Flash ON')}</span>`;
    }
    const autoBtn = document.getElementById('btn-auto-scout');
    if (autoBtn) {
      autoBtn.innerHTML = this.autoWatchActive
        ? `<span>👁️</span> <span>${t('btn_auto_watch_on', 'Auto-Capture on Defect: ON')}</span>`
        : `<span>👁️</span> <span>${t('btn_auto_watch_off', 'Auto-Capture on Defect: OFF')}</span>`;
    }
    const monBtn = document.getElementById('monitoring-toggle-btn');
    if (monBtn) {
      monBtn.textContent = this.monitoringActive
        ? t('cam_mon_active', 'Active (Running)')
        : t('cam_mon_paused', 'Paused (Stopped)');
    }
    if (this.lastScoutData) {
      this.displayScoutResult(this.lastScoutData);
    }
  },

  // Visual Shutter Flash Effect
  triggerShutterAnimation() {
    const shutter = document.getElementById('camera-shutter-flash');
    if (shutter) {
      shutter.classList.remove('flash');
      void shutter.offsetWidth; // Force CSS reflow
      shutter.classList.add('flash');
      setTimeout(() => shutter.classList.remove('flash'), 360);
    }
  },

  // Toggle Laser Scanning Line
  setLaserScan(active) {
    const laser = document.getElementById('camera-laser-scan');
    if (laser) {
      if (active) laser.classList.add('active');
      else laser.classList.remove('active');
    }
  },

  // ========================================================
  // CAPTURE & AI SCOUT (LIVE STREAM FIELD INSPECTION)
  // ========================================================
  async captureAndScout() {
    if (this.isScouting) return;
    this.isScouting = true;

    // Trigger visual camera shutter flash
    this.triggerShutterAnimation();
    this.setLaserScan(true);

    const hudPanel = document.getElementById('live-scout-result-panel');
    const btn = document.getElementById('btn-capture-scout');
    if (btn) {
      btn.disabled = true;
      btn.innerHTML = '<span>⚡</span> Checking Plant...';
    }

    app.showToast('Capturing image & checking plant health... 📸');

    try {
      const hdrs = window.authModule ? window.authModule.getAuthHeaders() : {};
      const res = await fetch('/api/camera/scout', { method: 'POST', headers: hdrs });
      if (!res.ok) throw new Error('Check unavailable');
      const data = await res.json();

      if (data.has_defect && data.image_stored) {
        this.lastCapturedUrl = data.image_data_url || '';
      }
      this.displayScoutResult(data);

      if (data.has_defect) {
        app.showToast(`🚨 Issue Found: ${data.primary_title} — Photo Saved!`);
        if (window.detectionModule && window.detectionModule.loadCatalogAndHistory) {
          window.detectionModule.loadCatalogAndHistory(document.getElementById('ai-catalog-search')?.value || '');
        }
        if (window.app && window.app.updateDashboardStats) {
          window.app.updateDashboardStats();
        }
      } else if (data.verdict === 'HEALTHY_PLANT') {
        app.showToast(`🌿 Healthy Plant — No photo captured/saved.`);
      } else {
        app.showToast(`⚠️ No disease or pest confirmed — photo not saved.`);
      }
    } catch (err) {
      console.error('[Camera Check Error]', err);
      app.showToast('Could not analyze photo right now.');
    } finally {
      this.isScouting = false;
      this.setLaserScan(false);
      if (btn) {
        btn.disabled = false;
        const lbl = window.i18n ? i18n.t('btn_capture_scout') : 'Capture Image';
        btn.innerHTML = `<span>📸</span> <span>${lbl}</span>`;
      }
    }
  },

  // Renders the Live AI Analysis Result Card & Agronomic Explanation
  displayScoutResult(data) {
    this.lastScoutData = data;
    const t = (k, fb) => (window.i18n ? window.i18n.t(k) : fb);
    const hudPanel = document.getElementById('live-scout-result-panel');
    if (!hudPanel) return;

    hudPanel.style.display = 'block';

    const isDefect = data.has_defect;
    const isHealthy = data.verdict === 'HEALTHY_PLANT';

    // Set HUD container classes
    hudPanel.className = `card ai-hud-card ${isDefect ? 'defect-alert' : (isHealthy ? 'healthy-alert' : '')}`;

    // Banner config
    let bannerClass = 'hud-verdict-banner ' + (isDefect ? 'defect' : (isHealthy ? 'healthy' : 'unreliable'));
    let bannerIcon = isDefect ? '🚨' : (isHealthy ? '🌿' : '🛡️');
    let bannerTitle = isDefect
      ? t('hud_defect', 'PLANT ISSUE DETECTED')
      : (isHealthy ? t('hud_healthy', 'HEALTHY PLANT') : t('hud_unreliable', 'UNCLEAR IMAGE — PLEASE RETAKE'));

    // Storage Pill (no internal disk paths shown)
    let storageHtml = data.image_stored
      ? `<span class="hud-storage-pill saved">📁 ${t('hud_saved', 'Saved to History')}</span>`
      : `<span class="hud-storage-pill discarded">🍃 ${t('hud_discarded', 'Healthy Photo Not Saved')}</span>`;

    // Symptoms and treatment extraction
    const d = data.disease || {};
    const p = data.pest || {};
    const diseaseName = d.diagnosis || 'Clean Foliage';
    const diseaseConf = d.confidence || 0;
    const diseaseSymptoms = d.symptoms || d.explanation || 'No disease lesions observed.';
    const diseaseTreatment = d.treatment || 'No chemical or fungicidal treatment required.';

    const pestName = p.pest_name || 'No Insect Pests';
    const pestRisk = p.risk_level || 'Low';
    const pestConf = p.confidence || 0;
    const pestDamage = p.damage || p.explanation || 'Leaves are intact with no insect chewing or stippling.';
    const pestControl = p.control || 'Routine field scouting recommended.';

    hudPanel.innerHTML = `
      <div class="${bannerClass}">
        <div style="display: flex; align-items: center; gap: 10px;">
          <span style="font-size: 22px;">${bannerIcon}</span>
          <div>
            <div style="font-size: 15px; font-weight: 800; letter-spacing: -0.3px;">${bannerTitle}</div>
            <div style="font-size: 12px; font-weight: 500; opacity: 0.9;">${data.primary_title} • ${data.timestamp}</div>
          </div>
        </div>
        <div>${storageHtml}</div>
      </div>

      <div class="grid-2" style="align-items: start;">
        <!-- Left: Captured Still Snapshot -->
        <div>
          <div style="border-radius: 12px; overflow: hidden; background: #000; position: relative; box-shadow: var(--shadow-sm); border: 1px solid var(--border);">
            <img src="${data.image_data_url}" alt="Captured frame" style="width: 100%; display: block; max-height: 250px; object-fit: contain;">
            <div style="position: absolute; bottom: 8px; right: 8px; background: rgba(0,0,0,0.7); color: #fff; font-size: 10px; font-weight: 700; padding: 2px 8px; border-radius: 4px;">
              ${data.timestamp}
            </div>
          </div>
          <div style="margin-top: 10px; display: flex; gap: 8px;">
            <button class="btn btn-outline btn-sm" style="flex: 1;" onclick="app.navigateTo('disease'); detectionModule.applyCameraImage('disease', '${data.image_data_url}');">
              🍃 ${t('hud_tab_disease', 'Full Disease Tab')}
            </button>
            <button class="btn btn-outline btn-sm" style="flex: 1;" onclick="app.navigateTo('pest'); detectionModule.applyCameraImage('pest', '${data.image_data_url}');">
              🐛 ${t('hud_tab_pest', 'Full Pest Tab')}
            </button>
          </div>
        </div>

        <!-- Right: Diagnostic Explanation & Agronomic Advice -->
        <div>
          <!-- Disease Diagnosis -->
          <div class="hud-subpanel" style="margin-bottom: 12px;">
            <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 6px;">
              <span style="font-size: 12px; font-weight: 700; color: var(--primary);">🔬 ${t('hud_pathology', 'CROP PATHOLOGY')}</span>
              <span style="font-size: 11px; font-weight: 800; color: ${diseaseConf < 70 ? '#ef4444' : (d.is_diseased ? '#dc2626' : '#10b981')};">
                ${diseaseConf}% ${t('lbl_confidence', 'Confidence')}
              </span>
            </div>
            <h4 style="font-size: 15px; font-weight: 800; color: var(--text-dark); margin-bottom: 4px;">${diseaseName}</h4>
            <p style="font-size: 12px; color: var(--text-muted); line-height: 1.5; margin-bottom: 6px;">
              <strong>${t('lbl_symptoms', 'Symptoms')}:</strong> ${diseaseSymptoms}
            </p>
            <div style="font-size: 12px; color: var(--primary-dark); background: var(--primary-subtle); padding: 8px 10px; border-radius: 6px; line-height: 1.5;">
              <strong>${t('lbl_treatment', 'Organic Care')}:</strong> ${diseaseTreatment}
            </div>
          </div>

          <!-- Pest Diagnosis -->
          <div class="hud-subpanel">
            <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 6px;">
              <span style="font-size: 12px; font-weight: 700; color: var(--warning);">🐛 ${t('hud_pest', 'INSECT & PEST ANALYSIS')}</span>
              <span style="font-size: 11px; font-weight: 800; color: ${p.is_pest ? '#dc2626' : '#10b981'};">
                ${t('lbl_risk', 'Risk Level')}: ${pestRisk} (${pestConf}%)
              </span>
            </div>
            <h4 style="font-size: 15px; font-weight: 800; color: var(--text-dark); margin-bottom: 4px;">${pestName}</h4>
            <p style="font-size: 12px; color: var(--text-muted); line-height: 1.5; margin-bottom: 6px;">
              <strong>${t('lbl_damage', 'Damage')}:</strong> ${pestDamage}
            </p>
            <div style="font-size: 12px; color: var(--warning-text); background: var(--warning-light); padding: 8px 10px; border-radius: 6px; line-height: 1.5;">
              <strong>${t('lbl_control', 'Organic Control')}:</strong> ${pestControl}
            </div>
          </div>
        </div>
      </div>
    `;

    // Update Dashboard Preview Card ONLY when pest or disease image is stored
    if (data.has_defect && data.image_stored) {
      const dashImg = document.getElementById('dash-ai-img');
      const dashPlaceholder = document.getElementById('dash-ai-img-placeholder');
      const dashCrop = document.getElementById('dash-ai-crop');
      const dashDesc = document.getElementById('dash-ai-desc');
      const dashConf = document.getElementById('dash-ai-conf');
      const dashTime = document.getElementById('dash-ai-time');

      if (dashImg && data.image_data_url) {
        dashImg.src = data.image_data_url;
        dashImg.style.display = 'block';
        if (dashPlaceholder) dashPlaceholder.style.display = 'none';
      }
      if (dashCrop) dashCrop.textContent = data.primary_title;
      if (dashDesc) dashDesc.textContent = (diseaseSymptoms || pestDamage).substring(0, 95) + '...';
      if (dashConf) dashConf.textContent = `${Math.max(diseaseConf, pestConf)}%`;
      if (dashTime) dashTime.textContent = data.timestamp;
    }
  },

  // ========================================================
  // FLASH LED CONTROLLER (FIXED WITH BACKEND PROXY & GLOW)
  // ========================================================
  async toggleFlash() {
    const btn = document.getElementById('flash-toggle-btn');
    const flashBadge = document.getElementById('camera-flash-indicator');
    
    this.flashOn = !this.flashOn;
    const state = this.flashOn ? 1 : 0;

    app.showToast(this.flashOn ? 'Turning Flash LED ON... 💡' : 'Turning Flash LED OFF... 💡');

    try {
      // 1. Primary: Use backend proxy to avoid client cross-origin CORS limitations
      const res = await fetch(`/api/camera/flash?state=${state}`);
      if (!res.ok) {
        // Fallback: Direct hardware fetch
        await fetch(`http://${this.ip}/flash?state=${state}`);
      }
    } catch (e) {
      try {
        await fetch(`http://${this.ip}/flash?state=${state}`);
      } catch (err2) {
        console.warn('[Flash Warning]', err2);
      }
    }

    // Update UI Elements in active language
    const t = (k, fb) => (window.i18n ? window.i18n.t(k) : fb);
    if (btn) {
      if (this.flashOn) {
        btn.innerHTML = `<span>⚡</span> <span>${t('btn_flash_off', 'Turn OFF Flash')}</span>`;
        btn.className = 'btn btn-flash-active';
      } else {
        btn.innerHTML = `<span>💡</span> <span>${t('btn_flash_on', 'Flash ON')}</span>`;
        btn.className = 'btn btn-outline';
      }
    }

    if (flashBadge) {
      if (this.flashOn) {
        flashBadge.classList.add('active');
      } else {
        flashBadge.classList.remove('active');
      }
    }

    app.showToast(this.flashOn ? 'Camera light turned ON 💡' : 'Camera light turned OFF');
  },

  // ========================================================
  // AUTO-CAPTURE WHEN PEST OR DISEASE APPEARS IN LIVE STREAM
  // ========================================================
  startAutoDefectPolling() {
    this.stopAutoDefectPolling();
    if (!this.autoWatchActive) return;
    this.autoWatchPollTimer = setInterval(() => this.pollAutoDefect(), 2500);
  },

  stopAutoDefectPolling() {
    if (this.autoWatchPollTimer) {
      clearInterval(this.autoWatchPollTimer);
      this.autoWatchPollTimer = null;
    }
  },

  async pollAutoDefect() {
    if (!this.autoWatchActive || (window.app && window.app.currentPage !== 'camera')) return;
    try {
      const res = await fetch('/api/camera/auto_defect');
      if (!res.ok) return;
      const data = await res.json();
      const defect = data.latest_defect;
      if (defect && defect.auto_seq_id && defect.auto_seq_id > this.lastSeenAutoDefectId) {
        this.lastSeenAutoDefectId = defect.auto_seq_id;
        this.lastCapturedUrl = defect.image_data_url || '';
        this.triggerShutterAnimation();
        this.displayScoutResult(defect);
        if (window.app) {
          app.showToast(`🚨 Auto-Captured Defect: ${defect.primary_title} — Saved!`);
          app.loadNotifications();
        }
      }
    } catch (e) {}
  },

  async toggleAutoScout() {
    const btn = document.getElementById('btn-auto-scout');
    this.autoWatchActive = !this.autoWatchActive;

    try {
      await fetch('/api/camera/auto_watch', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ enabled: this.autoWatchActive })
      });
    } catch (e) {}

    const t = (k, fb) => (window.i18n ? window.i18n.t(k) : fb);
    if (this.autoWatchActive) {
      if (btn) {
        btn.className = 'btn btn-primary';
        btn.innerHTML = `<span>👁️</span> <span>${t('btn_auto_watch_on', 'Auto-Capture on Defect: ON')}</span>`;
      }
      this.startAutoDefectPolling();
      app.showToast(t('btn_auto_watch_on', 'Auto-Capture ON'));
    } else {
      if (btn) {
        btn.className = 'btn btn-outline';
        btn.innerHTML = `<span>👁️</span> <span>${t('btn_auto_watch_off', 'Auto-Capture on Defect: OFF')}</span>`;
      }
      this.stopAutoDefectPolling();
      app.showToast(t('btn_auto_watch_off', 'Auto-Capture OFF'));
    }
  },

  // Toggle periodic 3-hour monitoring
  toggleMonitoring() {
    const t = (k, fb) => (window.i18n ? window.i18n.t(k) : fb);
    const btn = document.getElementById('monitoring-toggle-btn');
    this.monitoringActive = !this.monitoringActive;
    if (btn) {
      btn.textContent = this.monitoringActive ? t('cam_mon_active', 'Active (Running)') : t('cam_mon_paused', 'Paused (Stopped)');
      btn.className = this.monitoringActive ? 'btn btn-primary btn-sm' : 'btn btn-outline btn-sm';
    }
    app.showToast(this.monitoringActive ? t('cam_mon_active', '3-Hour Monitoring Started') : t('cam_mon_paused', 'Monitoring Paused'));
  }
};

window.cameraModule = cameraModule;
