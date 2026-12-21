/**
 * AgriNova - Soil Monitoring Module
 * Handles Live Soil Moisture Gauge, History Charts, Raw ADC Telemetry, and Alert Thresholds
 */

const soilModule = {
  currentMoisture: null,
  hasLoadedReading: false,
  sensorStatus: 'offline',
  sensorValid: false,
  threshold: 30,
  lastReading: null,
  lastStats: null,
  lastDht: null,
  lastAdvice: null,
  miniChart: null,
  fullChart: null,
  cropKey: 'tomato',
  growthStage: 'vegetative',
  cropProfiles: {
    tomato: { name: 'Tomato', min: 45, max: 70, tip: 'Keep root moisture steady; avoid dry spells that stress fruiting plants.' },
    rice: { name: 'Rice (Paddy)', min: 65, max: 90, tip: 'Keep paddy soil consistently wet during active growth and grain filling.' },
    wheat: { name: 'Wheat', min: 35, max: 60, tip: 'Water well at root and flowering stages while avoiding standing water.' },
    corn: { name: 'Corn (Maize)', min: 45, max: 70, tip: 'Even root moisture supports strong leaf growth and cob development.' },
    potato: { name: 'Potato', min: 55, max: 75, tip: 'Steady moisture supports smooth tubers; avoid waterlogged soil.' },
    chili: { name: 'Chili / Pepper', min: 40, max: 65, tip: 'Moderate moisture supports flowering without causing root rot.' },
    cotton: { name: 'Cotton', min: 35, max: 60, tip: 'Maintain moderate moisture during flowering and boll formation.' },
    banana: { name: 'Banana', min: 60, max: 80, tip: 'Shallow roots dry fast and need regular watering to stay moist.' },
    okra: { name: 'Okra (Ladies Finger)', min: 40, max: 65, tip: 'Water steadily during pod growth and avoid soggy soil.' },
    onion: { name: 'Onion', min: 45, max: 70, tip: 'Light, regular watering helps bulb sizing; reduce near harvest.' },
    sugarcane: { name: 'Sugarcane', min: 55, max: 80, tip: 'Keep soil evenly moist during tillering and rapid stem growth.' },
    groundnut: { name: 'Groundnut (Peanut)', min: 30, max: 55, tip: 'Prefers well-drained moderately moist soil without over-watering.' },
    grape: { name: 'Grape', min: 35, max: 60, tip: 'Moderate root moisture supports fruit quality without soggy roots.' },
    apple: { name: 'Apple', min: 45, max: 70, tip: 'Provide steady root moisture during flowering and fruit growth.' }
  },

  // Chronological data points
  history: [],

  init() {
    this.initCharts();
    this.fetchLiveSoilData();
    setInterval(() => this.fetchLiveSoilData(), 10000);
  },

  refreshLanguageUI() {
    if (this.hasLoadedReading) {
      this.updateGaugeUI(this.currentMoisture, this.lastReading, this.lastStats);
    }
  },

  onViewActivated() {
    setTimeout(() => {
      if (this.miniChart) {
        this.miniChart.resize();
        this.miniChart.update('none');
      }
      if (this.fullChart) {
        this.fullChart.resize();
        this.fullChart.update('none');
      }
    }, 30);
    this.fetchLiveSoilData();
  },

  async fetchLiveSoilData() {
    try {
      const hdrs = window.authModule ? window.authModule.getAuthHeaders() : {};
      const res = await fetch('/api/soil/history?limit=15', { headers: hdrs });
      if (!res.ok) return;
      const json = await res.json();
      if (json.status === 'success') {
        if (json.threshold !== undefined) {
          this.threshold = json.threshold;
          const display = document.getElementById('threshold-val-display');
          if (display) display.textContent = `${this.threshold}%`;
          const slider = document.getElementById('threshold-slider');
          if (slider && !slider.matches(':active')) slider.value = this.threshold;
        }

        if (json.crop_profiles) {
          this.cropProfiles = json.crop_profiles;
        }
        if (json.crop_watering) {
          this.lastAdvice = json.crop_watering;
          this.cropKey = json.crop_watering.crop_key || this.cropKey;
          this.growthStage = json.crop_watering.growth_stage || this.growthStage;
          const cropSel = document.getElementById('soil-crop-select');
          if (cropSel && !cropSel.matches(':focus')) cropSel.value = this.cropKey;
          const stageSel = document.getElementById('soil-stage-select');
          if (stageSel && !stageSel.matches(':focus')) stageSel.value = this.growthStage;
          const minIn = document.getElementById('crop-min-input');
          const maxIn = document.getElementById('crop-max-input');
          if (minIn && !minIn.matches(':focus')) minIn.value = json.crop_watering.required_min_pct;
          if (maxIn && !maxIn.matches(':focus')) maxIn.value = json.crop_watering.required_max_pct;
        }

        this.sensorStatus = json.sensor_status || 'offline';
        this.sensorValid = Boolean(json.sensor_valid);
        this.lastDht = json.dht11 || null;
        this.updateDhtUI(this.lastDht);

        const chron = json.readings || [];
        this.history = chron.map(r => ({ time: r.time_label, val: r.moisture_pct }));

        const latest = json.live_reading || (chron.length ? chron[chron.length - 1] : null);
        if (latest && this.sensorValid && latest.moisture_pct !== undefined) {
          this.updateGaugeUI(Number(latest.moisture_pct), latest, json.stats || null);
        } else {
          this.hasLoadedReading = false;
          this.currentMoisture = null;
          this.lastReading = latest;
          this.lastStats = json.stats || null;
          this.updateUnavailableSoilUI(json.sensor_error || 'Soil sensor offline or invalid reading');
        }

        const labels = chron.map(r => r.time_label);
        const vals = chron.map(r => r.moisture_pct);

        if (this.miniChart) {
          this.miniChart.data.labels = labels;
          this.miniChart.data.datasets[0].data = vals;
          this.miniChart.update('none');
        }
        if (this.fullChart) {
          this.fullChart.data.labels = labels;
          this.fullChart.data.datasets[0].data = vals;
          this.fullChart.data.datasets[1].data = labels.map(() => this.threshold);
          this.fullChart.data.datasets[1].label = `Alert Threshold (${this.threshold}%)`;
          this.fullChart.update('none');
        }
      }
    } catch (e) {
      console.warn('[Soil] History fetch error:', e);
    }
  },

  updateUnavailableSoilUI(errMsg) {
    const gaugeBox = document.querySelector('.circular-gauge');
    const gaugeNum = document.getElementById('soil-gauge-number');
    const statusText = document.getElementById('soil-status-text');
    const homePct = document.getElementById('home-soil-pct');
    const dashTag = document.getElementById('dash-moisture-tag');
    const dashVal = document.getElementById('dash-moisture-val');
    const rawAdcEl = document.getElementById('soil-raw-adc');
    const mvEl = document.getElementById('soil-voltage-mv');

    if (gaugeBox) {
      gaugeBox.style.setProperty('--moisture-val', 0);
      gaugeBox.style.setProperty('--gauge-color', '#94a3b8');
    }
    if (gaugeNum) gaugeNum.textContent = '--%';
    if (homePct) homePct.textContent = '--%';
    if (dashVal) dashVal.textContent = '--%';
    if (rawAdcEl) rawAdcEl.textContent = this.lastReading?.raw_adc ?? '--';
    if (mvEl) mvEl.textContent = this.lastReading?.voltage_mv ?? '--';

    const label = this.sensorStatus === 'invalid' ? '⚠️ Reading Needs Check' : 'Offline';
    if (statusText) {
      statusText.textContent = label;
      statusText.className = 'moisture-status-tag status-dry';
    }
    if (dashTag) {
      dashTag.textContent = label;
      dashTag.className = 'moisture-status-tag status-dry';
    }
    this.updateCropWaterUI(null);
  },

  updateDhtUI(dht) {
    const tempEl = document.getElementById('dht-temp-val');
    const humEl = document.getElementById('dht-hum-val');
    const badgeEl = document.getElementById('dht-live-badge');
    const updEl = document.getElementById('dht-last-updated');
    const msgEl = document.getElementById('dht-status-msg');
    const dashTemp = document.getElementById('dash-dht-temp');
    const dashHum = document.getElementById('dash-dht-hum');
    const dashSt = document.getElementById('dash-dht-status');

    if (dht && dht.valid && dht.temperature_c !== null && dht.humidity_pct !== null) {
      const tStr = `${Number(dht.temperature_c).toFixed(1)}°C`;
      const hStr = `${Number(dht.humidity_pct).toFixed(1)}%`;
      if (tempEl) tempEl.textContent = tStr;
      if (humEl) humEl.textContent = hStr;
      if (dashTemp) dashTemp.textContent = tStr;
      if (dashHum) dashHum.textContent = hStr;
      if (updEl) updEl.textContent = dht.time_label || dht.timestamp || '--';
      if (badgeEl) {
        badgeEl.textContent = 'Online';
        badgeEl.style.background = '#d1fae5';
        badgeEl.style.color = '#065f46';
      }
      if (dashSt) {
        dashSt.textContent = `Air Weather: Online (${dht.time_label || ''})`;
        dashSt.style.color = '#059669';
      }
      if (msgEl) msgEl.textContent = 'Live ambient temperature and humidity around your crops.';
    } else {
      const isErr = dht && dht.status === 'sensor_error';
      if (tempEl) tempEl.textContent = '--°C';
      if (humEl) humEl.textContent = '--%';
      if (dashTemp) dashTemp.textContent = '--°C';
      if (dashHum) dashHum.textContent = '--%';
      if (updEl) updEl.textContent = (dht && (dht.time_label || dht.timestamp)) || '--';
      if (badgeEl) {
        badgeEl.textContent = isErr ? 'Needs Check' : 'Offline';
        badgeEl.style.background = isErr ? '#fee2e2' : '#f1f5f9';
        badgeEl.style.color = isErr ? '#991b1b' : '#475569';
      }
      if (dashSt) {
        dashSt.textContent = isErr ? 'Air Weather: Needs Check' : 'Air Weather: Offline';
        dashSt.style.color = isErr ? '#dc2626' : '#64748b';
      }
      if (msgEl) {
        msgEl.textContent = isErr ? 'Air weather monitor needs a quick check.' : 'Waiting for live air temperature & humidity reading.';
      }
    }
  },

  // Update moisture gauge, trend pill, calibration badge, and live ADC telemetry
  updateGaugeUI(val, latestReading = null, stats = null) {
    const t = (k, fb) => (window.i18n ? window.i18n.t(k) : fb);
    const pctNum = Number(val);
    const pctDisplay = pctNum.toFixed(1);
    this.currentMoisture = pctNum;
    if (latestReading) this.lastReading = latestReading;
    if (stats) this.lastStats = stats;

    const gaugeBox = document.querySelector('.circular-gauge');
    const gaugeNum = document.getElementById('soil-gauge-number');
    const statusText = document.getElementById('soil-status-text');
    const homePct = document.getElementById('home-soil-pct');
    const topSoilText = document.getElementById('top-soil-text');
    const dashTag = document.getElementById('dash-moisture-tag');
    const dashVal = document.getElementById('dash-moisture-val');
    const dashUpd = document.getElementById('dash-moisture-updated');
    const lastUpdEl = document.getElementById('soil-last-updated');
    const trendPill = document.getElementById('soil-trend-pill');
    const windowStatsEl = document.getElementById('soil-window-stats');

    if (gaugeBox) {
      gaugeBox.style.setProperty('--moisture-val', Math.min(100, Math.max(0, pctNum)));
      const ringColor = pctNum < this.threshold ? '#ef4444' : (pctNum > 75 ? '#0284c7' : '#059669');
      gaugeBox.style.setProperty('--gauge-color', ringColor);
    }
    if (gaugeNum) gaugeNum.textContent = `${pctDisplay}%`;
    if (homePct) homePct.textContent = `${pctDisplay}%`;
    if (dashVal) dashVal.textContent = `${pctDisplay}%`;
    if (topSoilText && (!window.app || window.app.lastSoilOnline !== false)) {
      topSoilText.textContent = `${pctDisplay}%`;
    }

    this.hasLoadedReading = true;
    if (this.lastReading) {
      if (lastUpdEl && this.lastReading.time_label) {
        lastUpdEl.textContent = this.lastReading.time_label;
      }
      if (dashUpd && this.lastReading.time_label) {
        dashUpd.textContent = this.lastReading.time_label;
      }
    }

    if (this.lastStats) {
      if (trendPill) {
        if (this.lastStats.trend === 'rising') {
          trendPill.textContent = t('soil_trend_rising', '↗ Rising');
          trendPill.style.background = '#d1fae5';
          trendPill.style.color = '#065f46';
        } else if (this.lastStats.trend === 'drying') {
          trendPill.textContent = t('soil_trend_drying', '↘ Drying');
          trendPill.style.background = '#fee2e2';
          trendPill.style.color = '#991b1b';
        } else {
          trendPill.textContent = t('soil_trend_steady', '→ Steady');
          trendPill.style.background = '#f1f5f9';
          trendPill.style.color = '#334155';
        }
      }
      if (windowStatsEl) {
        windowStatsEl.textContent = `${this.lastStats.min_pct}% – ${this.lastStats.max_pct}%`;
      }
    }

    let statusLabel = t('soil_status_opt', 'Optimal Root Moisture (40% - 75%)');
    let shortLabel = t('soil_short_opt', 'Optimal');
    let statusClass = 'moisture-status-tag status-optimal';

    if (pctNum < this.threshold) {
      statusLabel = `${t('soil_status_low', '⚠️ Low Moisture')} (< ${this.threshold}%)`;
      shortLabel = t('soil_short_low', 'Low');
      statusClass = 'moisture-status-tag status-dry';
    } else if (pctNum < 40) {
      statusLabel = t('soil_status_mod', 'Moderate Moisture (Monitor Soon)');
      shortLabel = t('soil_short_mod', 'Moderate');
      statusClass = 'moisture-status-tag status-optimal';
    } else if (pctNum > 75) {
      statusLabel = t('soil_status_wet', 'Saturated / Wet (> 75%)');
      shortLabel = t('soil_short_wet', 'Wet / Saturated');
      statusClass = 'moisture-status-tag status-wet';
    }

    if (statusText) {
      statusText.textContent = statusLabel;
      statusText.className = statusClass;
    }
    if (dashTag) {
      dashTag.textContent = `${shortLabel} (${pctDisplay}%)`;
      dashTag.className = statusClass;
    }

    this.updateCropWaterUI(pctNum);
  },

  updateCropWaterUI(pctNum = this.currentMoisture) {
    const cropSel = document.getElementById('soil-crop-select');
    if (cropSel && cropSel.value && this.cropProfiles[cropSel.value]) {
      this.cropKey = cropSel.value;
    }
    const stageSel = document.getElementById('soil-stage-select');
    if (stageSel && stageSel.value) {
      this.growthStage = stageSel.value;
    }

    const advice = this.lastAdvice || {};
    const profile = this.cropProfiles[this.cropKey] || this.cropProfiles.tomato;
    const reqMin = Number(advice.required_min_pct ?? profile.min);
    const reqMax = Number(advice.required_max_pct ?? profile.max);

    const reqRangeEl = document.getElementById('soil-req-range');
    if (reqRangeEl) reqRangeEl.textContent = `${reqMin}% – ${reqMax}%`;

    const decisionBox = document.getElementById('soil-water-decision');
    const headlineEl = document.getElementById('soil-water-headline');
    const tipEl = document.getElementById('soil-crop-tip');
    const dhtCtxEl = document.getElementById('soil-dht-context');
    const dashLbl = document.getElementById('dash-crop-water-label');
    const dashPill = document.getElementById('dash-water-needed-pill');

    if (dashLbl) {
      dashLbl.textContent = `${profile.name} (${this.growthStage}) • Target: ${reqMin}%–${reqMax}%`;
    }

    let headline = 'Moisture Optimal';
    let borderColor = '#059669';
    let bgColor = 'var(--primary-subtle)';
    let pillText = '✅ Moisture Optimal';
    let pillBg = '#d1fae5';
    let pillColor = '#065f46';
    let reasonText = profile.tip;

    if (pctNum === null || pctNum === undefined || !this.sensorValid) {
      headline = '⚠️ Unable to Calculate – Check Connection';
      borderColor = '#d97706';
      bgColor = 'rgba(245, 158, 11, 0.10)';
      pillText = '⚠️ Needs Check';
      pillBg = '#fef3c7';
      pillColor = '#92400e';
      reasonText = 'Live moisture reading is unavailable right now. Check field monitor connection before watering.';
    } else {
      const cur = Number(pctNum);
      const curStr = cur.toFixed(1);
      if (cur < reqMin) {
        const deficit = (reqMin - cur).toFixed(1);
        headline = `💧 Water Needed — ${profile.name}`;
        borderColor = '#dc2626';
        bgColor = 'var(--danger-light)';
        pillText = `💧 Water Needed (+${deficit}%)`;
        pillBg = '#fee2e2';
        pillColor = '#991b1b';
        reasonText = `Current moisture (${curStr}%) is ${deficit}% below ${profile.name} target (${reqMin}%–${reqMax}%). ${profile.tip}`;
      } else if (cur > reqMax) {
        headline = `🌊 Soil Too Wet — Pause Watering`;
        borderColor = '#0284c7';
        bgColor = 'var(--info-light)';
        pillText = '🌊 Soil Too Wet';
        pillBg = '#e0f2fe';
        pillColor = '#075985';
        reasonText = `Current moisture (${curStr}%) exceeds upper target (${reqMax}%) for ${profile.name}. Pause irrigation to avoid root rot.`;
      } else {
        headline = `✅ Moisture Optimal — ${profile.name}`;
        reasonText = `Current moisture (${curStr}%) is inside the target range (${reqMin}%–${reqMax}%) for ${profile.name}. ${profile.tip}`;
      }
    }

    if (headlineEl) headlineEl.textContent = headline;
    if (tipEl) tipEl.textContent = reasonText;
    if (dhtCtxEl) {
      if (advice.env_context) {
        dhtCtxEl.textContent = `🌡️ ${advice.env_context}`;
        dhtCtxEl.style.display = 'block';
      } else {
        dhtCtxEl.style.display = 'none';
      }
    }
    if (decisionBox) {
      decisionBox.style.borderLeftColor = borderColor;
      decisionBox.style.background = bgColor;
    }
    if (dashPill) {
      dashPill.textContent = pillText;
      dashPill.style.background = pillBg;
      dashPill.style.color = pillColor;
    }
  },

  async updateCropConfig(syncThreshold = true) {
    const cropSel = document.getElementById('soil-crop-select');
    if (cropSel && this.cropProfiles[cropSel.value]) {
      this.cropKey = cropSel.value;
    }
    const stageSel = document.getElementById('soil-stage-select');
    if (stageSel && stageSel.value) {
      this.growthStage = stageSel.value;
    }

    const profile = this.cropProfiles[this.cropKey] || this.cropProfiles.tomato;
    const payload = {
      soil_crop_type: this.cropKey,
      soil_growth_stage: this.growthStage
    };

    if (syncThreshold) {
      const clampedThreshold = Math.min(60, Math.max(15, Number(profile.min)));
      this.threshold = clampedThreshold;
      payload.moisture_threshold = clampedThreshold;
      const display = document.getElementById('threshold-val-display');
      if (display) display.textContent = `${this.threshold}%`;
      const slider = document.getElementById('threshold-slider');
      if (slider) slider.value = this.threshold;
      this.updateChartThreshold();
    }

    try {
      const hdrs = window.authModule
        ? window.authModule.getAuthHeaders({ 'Content-Type': 'application/json' })
        : { 'Content-Type': 'application/json' };
      await fetch('/api/settings', {
        method: 'POST',
        headers: hdrs,
        body: JSON.stringify(payload)
      });
      await this.fetchLiveSoilData();
      if (window.app && window.app.showToast) {
        window.app.showToast(`🌾 Updated crop: ${profile.name} (${this.growthStage})`);
      }
    } catch (e) {}
  },

  async saveCustomCropRange() {
    const minVal = Number(document.getElementById('crop-min-input')?.value);
    const maxVal = Number(document.getElementById('crop-max-input')?.value);
    if (!Number.isFinite(minVal) || !Number.isFinite(maxVal) || minVal < 5 || maxVal > 98 || maxVal - minVal < 5) {
      app.showToast('⚠️ Enter valid Min% and Max% (Max at least 5% above Min).');
      return;
    }
    const hdrs = window.authModule ? window.authModule.getAuthHeaders({ 'Content-Type': 'application/json' }) : { 'Content-Type': 'application/json' };
    await fetch('/api/settings', {
      method: 'POST',
      headers: hdrs,
      body: JSON.stringify({
        [`crop_min_${this.cropKey}`]: String(Math.round(minVal)),
        [`crop_max_${this.cropKey}`]: String(Math.round(maxVal))
      })
    });
    await this.fetchLiveSoilData();
    app.showToast(`✅ Saved custom target ${Math.round(minVal)}%–${Math.round(maxVal)}% for ${this.cropKey}`);
  },

  async resetCropRange() {
    const hdrs = window.authModule ? window.authModule.getAuthHeaders({ 'Content-Type': 'application/json' }) : { 'Content-Type': 'application/json' };
    await fetch('/api/settings', {
      method: 'POST',
      headers: hdrs,
      body: JSON.stringify({
        [`crop_min_${this.cropKey}`]: '',
        [`crop_max_${this.cropKey}`]: ''
      })
    });
    await this.fetchLiveSoilData();
    app.showToast('Restored default crop moisture range.');
  },

  async saveManualCalibration() {
    const dryVal = Number(document.getElementById('cal-dry-input')?.value);
    const wetVal = Number(document.getElementById('cal-wet-input')?.value);
    if (!Number.isFinite(dryVal) || !Number.isFinite(wetVal)) {
      app.showToast('Enter numeric Dry and Wet baseline values (0–4095).');
      return;
    }
    const hdrs = window.authModule ? window.authModule.getAuthHeaders({ 'Content-Type': 'application/json' }) : { 'Content-Type': 'application/json' };
    const res = await fetch('/api/soil/calibrate', {
      method: 'POST',
      headers: hdrs,
      body: JSON.stringify({ point: 'manual', dry_adc: dryVal, wet_adc: wetVal })
    });
    const data = await res.json();
    if (res.ok && data.status === 'success') {
      app.showToast('✅ Soil moisture calibration updated.');
      await this.fetchLiveSoilData();
    } else {
      app.showToast(`⚠️ ${data.message || 'Calibration failed'}`);
    }
  },

  // Update Alert Threshold
  async updateThreshold(newVal) {
    this.threshold = parseInt(newVal, 10);
    const display = document.getElementById('threshold-val-display');
    if (display) display.textContent = `${this.threshold}%`;

    this.updateGaugeUI(this.currentMoisture);
    this.updateChartThreshold();

    try {
      await fetch('/api/settings', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ moisture_threshold: this.threshold })
      });
    } catch (err) {
      console.warn('[Soil] Failed to save threshold:', err);
    }
  },

  // Initialize Historical Charts with Chart.js
  initCharts() {
    if (typeof Chart === 'undefined') return;

    const miniCtx = document.getElementById('soilMiniChart');
    const fullCtx = document.getElementById('soilFullChart');

    const labels = this.history.map(item => item.time);
    const data = this.history.map(item => item.val);

    if (miniCtx) {
      this.miniChart = new Chart(miniCtx, {
        type: 'line',
        data: {
          labels: labels,
          datasets: [{
            label: 'Soil Moisture (%)',
            data: data,
            borderColor: '#059669',
            backgroundColor: 'rgba(16, 185, 129, 0.12)',
            fill: true,
            tension: 0.35,
            pointRadius: 4,
            pointBackgroundColor: '#059669'
          }]
        },
        options: {
          responsive: true,
          maintainAspectRatio: false,
          plugins: { legend: { display: false } },
          scales: {
            y: { min: 0, max: 100, ticks: { callback: v => v + '%' } },
            x: { grid: { display: false } }
          }
        }
      });
    }

    if (fullCtx) {
      this.fullChart = new Chart(fullCtx, {
        type: 'line',
        data: {
          labels: labels,
          datasets: [
            {
              label: 'Moisture Level (%)',
              data: data,
              borderColor: '#059669',
              backgroundColor: 'rgba(16, 185, 129, 0.1)',
              fill: true,
              tension: 0.3,
              pointRadius: 5
            },
            {
              label: `Alert Threshold (${this.threshold}%)`,
              data: labels.map(() => this.threshold),
              borderColor: '#ef4444',
              borderDash: [5, 5],
              fill: false,
              pointRadius: 0
            }
          ]
        },
        options: {
          responsive: true,
          maintainAspectRatio: false,
          plugins: {
            legend: { position: 'top' },
            tooltip: {
              callbacks: {
                label: ctx => `${ctx.dataset.label}: ${ctx.parsed.y}%`
              }
            }
          },
          scales: {
            y: { min: 0, max: 100, ticks: { callback: v => v + '%' } }
          }
        }
      });
    }
    this.refreshThemeColors();
  },

  updateChartThreshold() {
    if (this.fullChart) {
      const len = this.fullChart.data.labels.length;
      this.fullChart.data.datasets[1].data = Array(len).fill(this.threshold);
      this.fullChart.data.datasets[1].label = `Alert Threshold (${this.threshold}%)`;
      this.fullChart.update();
    }
  },

  refreshThemeColors() {
    const cs = getComputedStyle(document.documentElement);
    const tickColor = cs.getPropertyValue('--text-muted').trim() || '#475569';
    const gridColor = cs.getPropertyValue('--border').trim() || '#d4e3db';
    const primary = cs.getPropertyValue('--primary').trim() || '#059669';

    [this.miniChart, this.fullChart].forEach(chart => {
      if (!chart) return;
      if (chart.data.datasets[0]) {
        chart.data.datasets[0].borderColor = primary;
        chart.data.datasets[0].pointBackgroundColor = primary;
      }
      if (chart.options.plugins?.legend?.labels) {
        chart.options.plugins.legend.labels.color = tickColor;
      }
      if (chart.options.scales) {
        Object.values(chart.options.scales).forEach(scale => {
          if (scale.ticks) scale.ticks.color = tickColor;
          if (scale.grid) scale.grid.color = gridColor;
        });
      }
      chart.update('none');
    });
  },

  refreshReading() {
    this.fetchLiveSoilData();
    app.showToast('Soil moisture refreshed! 💧');
  },

  async calibratePoint(point) {
    try {
      const hdrs = window.authModule
        ? window.authModule.getAuthHeaders({ 'Content-Type': 'application/json' })
        : { 'Content-Type': 'application/json' };
      const res = await fetch('/api/soil/calibrate', {
        method: 'POST',
        headers: hdrs,
        body: JSON.stringify({ point })
      });
      const data = await res.json();
      if (res.ok && data.status === 'success') {
        if (point === 'reset') {
          app.showToast('Soil moisture settings reset to default.');
        } else {
          app.showToast(point === 'dry' ? 'Dry soil setting saved.' : 'Wet soil setting saved.');
        }
        if (data.moisture_pct !== undefined) {
          this.updateGaugeUI(Number(data.moisture_pct));
        }
        setTimeout(() => this.fetchLiveSoilData(), 800);
      } else {
        app.showToast(point === 'wet' ? 'Please dip the probe in water or wet soil first.' : 'Could not update soil moisture setting.');
      }
    } catch (e) {
      app.showToast('Could not update soil moisture setting.');
    }
  }
};

window.soilModule = soilModule;
