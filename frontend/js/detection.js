/**
 * AgriNova - Plant Disease & Pest Detection Module
 * Handles Image Upload, ESP32-CAM Import, and AI Inference Display
 */

const detectionModule = {
  currentDiseaseImg: null,
  currentPestImg: null,

  // Knowledge database for disease results
  diseaseDatabase: {
    'Tomato___Early_blight': {
      name: 'Tomato – Early Blight (Alternaria solani)',
      crop: 'Tomato',
      confidence: 93.4,
      symptoms: 'Concentric dark brown rings with target-board appearance on older leaves. Lower foliage turns yellow and prematurely drops.',
      treatment: 'Apply organic copper-based fungicide or neem oil solution every 7–10 days. Prune lower infected leaves, water at the soil base to avoid leaf wetness, and rotate crops.'
    },
    'Tomato___Late_blight': {
      name: 'Tomato – Late Blight (Phytophthora infestans)',
      crop: 'Tomato',
      confidence: 91.8,
      symptoms: 'Large, dark water-soaked lesions on leaves and stems with white fungal mold under damp conditions. Can rapidly devastate crops.',
      treatment: 'Destroy and discard heavily infected plants immediately. Apply bio-fungicide containing Bacillus subtilis. Ensure wide spacing for air circulation.'
    },
    'Tomato___healthy': {
      name: 'Tomato – Healthy Leaf',
      crop: 'Tomato',
      confidence: 96.5,
      symptoms: 'Vibrant green foliage with no fungal spots, bacterial lesions, or viral chlorosis.',
      treatment: 'Maintain balanced watering and ensure consistent sunlight. No fungicide needed. Image discarded to save storage.'
    },
    'Potato___Early_blight': {
      name: 'Potato – Early Blight (Alternaria solani)',
      crop: 'Potato',
      confidence: 89.2,
      symptoms: 'Dark brown, angular spots with yellow halos across lower leaves.',
      treatment: 'Apply neem extract or organic copper spray. Ensure proper hill soil mounding and adequate potassium nutrition.'
    },
    'Pepper__bell___Bacterial_spot': {
      name: 'Bell Pepper – Bacterial Spot (Xanthomonas)',
      crop: 'Bell Pepper',
      confidence: 90.1,
      symptoms: 'Small, circular, water-soaked dark spots on foliage that turn necrotic with yellow margins.',
      treatment: 'Apply copper sulfate bactericide. Avoid overhead sprinkler irrigation. Use disease-free certified seeds.'
    },
    'uncertain': {
      name: 'Unable to identify reliably',
      crop: 'Unknown / Low Confidence',
      confidence: 52.3,
      symptoms: 'The image does not clearly match any supported crop disease class, or the photo has low lighting / blur.',
      treatment: 'Please capture a well-lit, close-up photo of a single leaf against a neutral background.'
    }
  },

  // Knowledge database for pest results
  pestDatabase: {
    'aphids': {
      name: 'Aphids (Greenflies / Blackflies)',
      risk: 'High',
      confidence: 94.0,
      damage: 'Small soft-bodied insects clustering beneath leaves and growing tips. Sucks plant sap, causing leaf curling and sticky honeydew with sooty mold.',
      control: 'Spray with organic insecticidal soap or diluted neem oil (5ml per liter of water with a drop of liquid soap). Introduce natural predators like ladybugs.'
    },
    'whiteflies': {
      name: 'Whiteflies (Aleyrodidae)',
      risk: 'Medium to High',
      confidence: 88.5,
      damage: 'Tiny moth-like white insects fluttering when foliage is disturbed. Causes leaf yellowing, premature leaf fall, and transmits plant viruses.',
      control: 'Install yellow sticky traps around crop rows. Spray underside of leaves with neem oil or cold-pressed horticultural oil early in the morning.'
    },
    'caterpillars': {
      name: 'Caterpillar / Armyworm',
      risk: 'Severe',
      confidence: 92.1,
      damage: 'Irregular holes chewed through leaves, severed seedlings, and dark droppings on foliage.',
      control: 'Hand-pick caterpillars from leaves in the early morning. Apply biological control Bacillus thuringiensis (Bt spray) which is harmless to humans.'
    },
    'healthy': {
      name: 'No Pest Infestation Detected',
      risk: 'None',
      confidence: 97.2,
      damage: 'Leaves are intact with no insect bites, sap-sucking damage, or insect eggs.',
      control: 'Continue periodic monitoring. Maintain companion plants like marigold to deter incoming pests.'
    }
  },

  init() {
    this.setupDropzone('disease-dropzone', 'disease');
    this.setupDropzone('pest-dropzone', 'pest');
    this.loadCatalogAndHistory('');
  },

  lastDiseaseResult: null,
  lastPestResult: null,
  catalogFilter: 'all',

  setCatalogFilter(cat) {
    this.catalogFilter = cat || 'all';
    const q = document.getElementById('ai-catalog-search')?.value || '';
    this.loadCatalogAndHistory(q);
  },

  searchCatalog(q) {
    clearTimeout(this._searchTimer);
    this._searchTimer = setTimeout(() => this.loadCatalogAndHistory(q), 220);
  },

  async loadCatalogAndHistory(query = '') {
    try {
      const hdrs = window.authModule ? window.authModule.getAuthHeaders() : {};
      const [catRes, histRes] = await Promise.all([
        fetch(`/api/ai/catalog?q=${encodeURIComponent(query)}`),
        fetch('/api/ai/history?limit=15', { headers: hdrs })
      ]);
      const cat = catRes.ok ? await catRes.json() : null;
      const hist = histRes.ok ? await histRes.json() : null;

      const pill = document.getElementById('ai-db-stats-pill');
      if (pill && hist && hist.analytics) {
        const a = hist.analytics;
        pill.textContent = `${a.catalog_diseases} Crop Conditions • ${a.catalog_pests} Pests`;
      }

      const histBox = document.getElementById('detection-history-list');
      if (histBox && hist) {
        const events = hist.events || [];
        const clearBtn = document.getElementById('btn-clear-saved-photos');
        const hasPhotos = events.some(ev => Boolean(ev.image_path));
        if (clearBtn) clearBtn.style.display = hasPhotos ? 'inline-flex' : 'none';

        if (events.length === 0) {
          histBox.innerHTML = `<div class="info-panel">No plant health checks recorded yet.</div>`;
        } else {
          const delLabel = window.i18n ? window.i18n.t('btn_delete', 'Delete') : 'Delete';
          histBox.innerHTML = events.slice(0, 9).map(ev => {
            const label = ev.pest_label || ev.disease_label || 'Plant Check';
            const statusColor = ev.is_diseased ? '#dc2626' : (ev.is_pest ? '#d97706' : '#059669');
            const badgeText = ev.is_diseased ? 'Disease Alert' : (ev.is_pest ? 'Pest Alert' : 'Checked');
            const cleanPath = ev.image_path ? ev.image_path.replace(/^\/+/, '') : '';
            const safeAttrPath = cleanPath.replace(/'/g, "\\'");
            const imgHtml = cleanPath
              ? `<img src="/${cleanPath}" alt="Saved affected plant" style="width:100%; height:110px; object-fit:cover; border-radius:8px; margin-bottom:8px;">`
              : `<div style="width:100%; height:64px; border-radius:8px; background:var(--primary-subtle); display:flex; align-items:center; justify-content:center; font-size:22px; margin-bottom:8px;">🌿</div>`;
            const deleteBtnHtml = cleanPath
              ? `<button type="button" class="btn btn-outline btn-sm" onclick="detectionModule.deleteSavedImage(${ev.id}, '${safeAttrPath}')" style="padding:3px 8px; font-size:11px; color:#dc2626; border-color:rgba(220,38,38,0.35);">🗑️ ${delLabel}</button>`
              : '';
            return `
              <div class="info-panel" data-event-id="${ev.id}" style="line-height:1.45; display:flex; flex-direction:column; justify-content:space-between;">
                <div>
                  ${imgHtml}
                  <div style="display:flex; justify-content:space-between; align-items:center; font-size:11px; font-weight:800;">
                    <span style="color:${statusColor};">${badgeText}</span>
                    <span style="color:var(--text-muted);">${ev.time_label || ''}</span>
                  </div>
                  <div style="font-size:13px; font-weight:800; color:var(--text-dark); margin:3px 0;">${label}</div>
                </div>
                <div style="display:flex; justify-content:space-between; align-items:center; gap:8px; margin-top:6px;">
                  <span style="font-size:11.5px; color:var(--text-muted);">Prediction Confidence: <strong>${Number(ev.confidence || 0).toFixed(1)}%</strong></span>
                  ${deleteBtnHtml}
                </div>
              </div>
            `;
          }).join('');
        }
      }

      const container = document.getElementById('ai-catalog-results');
      if (container && cat) {
        const filter = this.catalogFilter || 'all';
        const allDiseases = (cat.diseases || []).filter(d => d.is_diseased);
        const nutrientList = allDiseases.filter(d => (d.label_key || '').startsWith('Nutrient___')).slice(0, 8);
        const diseaseOnly = allDiseases.filter(d => !(d.label_key || '').startsWith('Nutrient___'));

        const dList = filter === 'pests' ? []
          : (filter === 'nutrients' ? nutrientList
          : (filter === 'diseases' ? diseaseOnly.slice(0, 10) : diseaseOnly.slice(0, 8)));
        const pList = (filter === 'diseases' || filter === 'nutrients') ? []
          : (cat.pests || []).slice(0, filter === 'pests' ? 12 : 4);

        const cards = [
          ...dList.map(d => `
            <div class="info-panel" style="line-height: 1.5;">
              <div style="font-size: 11px; font-weight: 800; color: var(--primary); text-transform: uppercase;">🍃 ${d.crop} • ${d.severity || 'Moderate'}</div>
              <div style="font-size: 13.5px; font-weight: 800; color: var(--text-dark); margin: 3px 0;">${d.display_name}</div>
              <div style="font-size: 12px; color: var(--text-muted); margin-bottom: 4px;">${d.symptoms}</div>
              <div style="font-size: 11.5px; color: var(--primary-dark);"><strong>Organic:</strong> ${d.organic_treatment || d.treatment}</div>
            </div>
          `),
          ...pList.map(p => `
            <div class="info-panel" style="line-height: 1.5;">
              <div style="font-size: 11px; font-weight: 800; color: var(--warning); text-transform: uppercase;">🐛 Pest • Risk: ${p.risk_level}</div>
              <div style="font-size: 13.5px; font-weight: 800; color: var(--text-dark); margin: 3px 0;">${p.pest_name}</div>
              <div style="font-size: 12px; color: var(--text-muted); margin-bottom: 4px;">${p.damage}</div>
              <div style="font-size: 11.5px; color: var(--warning-text);"><strong>Bio-Control:</strong> ${p.organic_control || p.treatment}</div>
            </div>
          `)
        ];
        container.innerHTML = cards.length > 0
          ? cards.join('')
          : `<div class="info-panel">No matching crop guides found.</div>`;
      }
    } catch (e) {
      console.warn('[AI Catalog] Fetch warning:', e);
    }
  },

  async submitFeedback(isAccurate, kind) {
    const rec = kind === 'pest' ? this.lastPestResult : this.lastDiseaseResult;
    if (!rec) return;
    const predicted = kind === 'pest' ? rec.pest_name : rec.diagnosis;
    let corrected = null;
    if (!isAccurate) {
      corrected = prompt('Enter correct crop disease or pest name (optional):', '') || null;
    }
    try {
      const hdrs = window.authModule
        ? window.authModule.getAuthHeaders({ 'Content-Type': 'application/json' })
        : { 'Content-Type': 'application/json' };
      const res = await fetch('/api/ai/feedback', {
        method: 'POST',
        headers: hdrs,
        body: JSON.stringify({
          event_id: rec.event_id,
          predicted_label: predicted,
          is_accurate: isAccurate,
          corrected_label: corrected
        })
      });
      if (res.ok) {
        const data = await res.json().catch(() => ({}));
        if (data.trained_from_sample) {
          app.showToast(isAccurate ? '👍 Helpful feedback saved & plant analysis trained!' : '✏️ Correction saved & plant analysis updated!');
        } else {
          app.showToast(isAccurate ? '👍 Feedback recorded!' : '✏️ Correction saved!');
        }
        this.loadCatalogAndHistory(document.getElementById('ai-catalog-search')?.value || '');
      }
    } catch (e) {}
  },

  _pendingDelete: null,

  deleteSavedImage(eventId, imagePath = '') {
    if (!eventId) return;
    this._pendingDelete = { mode: 'single', id: eventId, imagePath: imagePath || '' };
    const msgEl = document.getElementById('delete-modal-msg');
    if (msgEl) {
      msgEl.textContent = window.i18n
        ? window.i18n.t('confirm_delete_msg', 'Are you sure you want to delete this image?')
        : 'Are you sure you want to delete this image?';
    }
    const modal = document.getElementById('delete-image-modal');
    if (modal) {
      modal.style.display = 'flex';
    }
  },

  clearSavedImages() {
    this._pendingDelete = { mode: 'all' };
    const msgEl = document.getElementById('delete-modal-msg');
    if (msgEl) {
      msgEl.textContent = window.i18n
        ? window.i18n.t('confirm_delete_all_msg', 'Are you sure you want to delete all saved images?')
        : 'Are you sure you want to delete all saved images?';
    }
    const modal = document.getElementById('delete-image-modal');
    if (modal) {
      modal.style.display = 'flex';
    }
  },

  cancelDeleteImage() {
    this._pendingDelete = null;
    const modal = document.getElementById('delete-image-modal');
    if (modal) {
      modal.style.display = 'none';
    }
  },

  async confirmDeleteImage() {
    if (!this._pendingDelete) return;
    const pending = this._pendingDelete;
    const confirmBtn = document.getElementById('btn-confirm-delete');
    if (confirmBtn) confirmBtn.disabled = true;

    try {
      const hdrs = window.authModule ? window.authModule.getAuthHeaders() : {};
      const url = pending.mode === 'all'
        ? '/api/ai/saved-images'
        : `/api/ai/history/${encodeURIComponent(pending.id)}`;
      const res = await fetch(url, {
        method: 'DELETE',
        headers: hdrs
      });
      const data = await res.json().catch(() => ({}));
      this.cancelDeleteImage();

      if (res.ok && data.status === 'success') {
        const deletedPath = (data.deleted_image_path || pending.imagePath || '').replace(/^\/+/, '');
        [
          ['disease-preview-img', 'disease-preview-box'],
          ['pest-preview-img', 'pest-preview-box']
        ].forEach(([imgId, boxId]) => {
          const imgEl = document.getElementById(imgId);
          const boxEl = document.getElementById(boxId);
          const src = imgEl ? (imgEl.getAttribute('src') || '') : '';
          if (imgEl && (pending.mode === 'all' || (deletedPath && src.includes(deletedPath)))) {
            imgEl.removeAttribute('src');
            if (boxEl) boxEl.style.display = 'none';
          }
        });
        await this.loadCatalogAndHistory(document.getElementById('ai-catalog-search')?.value || '');
        if (window.app && window.app.updateDashboardStats) {
          await window.app.updateDashboardStats();
        }
        app.showToast(
          pending.mode === 'all'
            ? '✅ All saved images deleted successfully.'
            : '✅ Image deleted successfully.'
        );
      } else {
        app.showToast(`⚠️ ${data.message || 'Unable to delete image.'}`);
      }
    } catch (e) {
      this.cancelDeleteImage();
      app.showToast('⚠️ Error deleting image. Please try again.');
    } finally {
      if (confirmBtn) confirmBtn.disabled = false;
    }
  },

  setupDropzone(zoneId, type) {
    const zone = document.getElementById(zoneId);
    if (!zone) return;
    ['dragenter', 'dragover'].forEach(ev => {
      zone.addEventListener(ev, (e) => {
        e.preventDefault();
        zone.classList.add('drag-over');
      });
    });
    ['dragleave', 'drop'].forEach(ev => {
      zone.addEventListener(ev, (e) => {
        e.preventDefault();
        zone.classList.remove('drag-over');
      });
    });
    zone.addEventListener('drop', (e) => {
      const file = e.dataTransfer && e.dataTransfer.files && e.dataTransfer.files[0];
      if (file) this.handleFileUpload({ target: { files: [file] } }, type);
    });
  },

  // Handle local file upload
  handleFileUpload(event, type) {
    const file = event.target.files[0];
    if (!file) return;

    const reader = new FileReader();
    reader.onload = (e) => {
      const imgUrl = e.target.result;
      if (type === 'disease') {
        this.currentDiseaseImg = imgUrl;
        const box = document.getElementById('disease-preview-box');
        const img = document.getElementById('disease-preview-img');
        if (box && img) {
          img.src = imgUrl;
          box.style.display = 'block';
        }
      } else {
        this.currentPestImg = imgUrl;
        const box = document.getElementById('pest-preview-box');
        const img = document.getElementById('pest-preview-img');
        if (box && img) {
          img.src = imgUrl;
          box.style.display = 'block';
        }
      }
    };
    reader.readAsDataURL(file);
  },

  // Use photo from Plant Camera
  useCameraImage(type) {
    if (!cameraModule.lastCapturedUrl) {
      app.showToast('Capturing photo from Plant Camera...');
      cameraModule.captureSnapshot().then(() => {
        if (cameraModule.lastCapturedUrl) {
          this.applyCameraImage(type, cameraModule.lastCapturedUrl);
        }
      });
    } else {
      this.applyCameraImage(type, cameraModule.lastCapturedUrl);
    }
  },

  applyCameraImage(type, url) {
    if (type === 'disease') {
      this.currentDiseaseImg = url;
      const box = document.getElementById('disease-preview-box');
      const img = document.getElementById('disease-preview-img');
      if (box && img) {
        img.src = url;
        box.style.display = 'block';
      }
      app.showToast('Plant Camera photo loaded! 🍃');
    } else {
      this.currentPestImg = url;
      const box = document.getElementById('pest-preview-box');
      const img = document.getElementById('pest-preview-img');
      if (box && img) {
        img.src = url;
        box.style.display = 'block';
      }
      app.showToast('Plant Camera photo loaded! 🐛');
    }
  },

  // Run Plant Health Analysis
  async runDiseaseInference() {
    if (!this.currentDiseaseImg) {
      app.showToast('Please upload an image first');
      return;
    }

    const scanLine = document.getElementById('disease-scan-line');
    const runBtn = document.getElementById('btn-run-disease');
    if (scanLine) scanLine.classList.add('active');
    if (runBtn) { runBtn.disabled = true; runBtn.textContent = '⚡ Analyzing Plant...'; }
    app.showToast('Analyzing plant leaf photo... 🍃');

    try {
      let bodyData;
      let headers = {};
      const cropHint = (document.getElementById('disease-crop-hint')?.value || 'auto').trim();

      if (this.currentDiseaseImg.startsWith('data:')) {
        bodyData = JSON.stringify({ image: this.currentDiseaseImg, crop_hint: cropHint });
        headers['Content-Type'] = 'application/json';
      } else {
        const blob = await fetch(this.currentDiseaseImg).then(r => r.blob());
        const formData = new FormData();
        formData.append('image', blob, 'leaf.jpg');
        formData.append('crop_hint', cropHint);
        bodyData = formData;
      }

      const finalHeaders = window.authModule ? window.authModule.getAuthHeaders(headers) : headers;
      const res = await fetch('/api/ai/disease', {
        method: 'POST',
        headers: finalHeaders,
        body: bodyData
      });

      if (!res.ok) throw new Error('Check unavailable');
      const data = await res.json();
      this.lastDiseaseResult = data;

      const fbBar = document.getElementById('disease-feedback-bar');
      if (fbBar) fbBar.style.display = 'flex';
      this.loadCatalogAndHistory(document.getElementById('ai-catalog-search')?.value || '');
      if (window.app && window.app.updateDashboardStats) window.app.updateDashboardStats();
      if (window.app && window.app.loadNotifications) window.app.loadNotifications();
      if (data.is_diseased && window.app && window.app.loadMobileAlertConfig) {
        setTimeout(() => window.app.loadMobileAlertConfig(), 1400);
      }

      const nameEl = document.getElementById('result-disease-name');
      const confEl = document.getElementById('result-disease-conf');
      const barEl = document.getElementById('disease-conf-bar');
      const symEl = document.getElementById('result-disease-symptoms');
      const treatEl = document.getElementById('result-disease-treatment');

      if (nameEl) nameEl.textContent = data.diagnosis;
      if (confEl) {
        confEl.textContent = `${data.confidence}%`;
        confEl.style.color = (data.confidence < 70 || !data.is_reliable) ? '#ef4444' : (data.is_diseased ? '#dc2626' : '#059669');
      }
      if (barEl) {
        barEl.style.width = `${Math.min(100, Math.max(0, data.confidence || 0))}%`;
        barEl.style.background = (data.confidence < 70 || !data.is_reliable) ? '#ef4444' : (data.is_diseased ? '#f59e0b' : 'var(--primary-gradient)');
      }
      if (symEl) symEl.textContent = data.symptoms || data.explanation || 'No symptoms detected.';
      if (treatEl) treatEl.textContent = data.treatment || 'Maintain regular crop care.';

      const diffBox = document.getElementById('disease-differential-box');
      if (diffBox) {
        const matches = data.differential_matches || data.related_catalog_matches || [];
        if (matches.length > 0) {
          diffBox.innerHTML = `<div style="font-size:11.5px; font-weight:800; color:var(--primary-dark); margin-bottom:4px;">🌿 Related Crop Conditions:</div>`
            + matches.map(m => `<div style="font-size:12px; color:var(--text-body); margin-bottom:2px;">• <strong>${m.display_name}</strong></div>`).join('');
          diffBox.style.display = 'block';
        } else {
          diffBox.style.display = 'none';
        }
      }

      // Update Dashboard Preview Card
      const dashCrop = document.getElementById('dash-ai-crop');
      const dashDesc = document.getElementById('dash-ai-desc');
      const dashConf = document.getElementById('dash-ai-conf');
      if (dashCrop) dashCrop.textContent = data.diagnosis;
      if (dashDesc) dashDesc.textContent = (data.symptoms || data.explanation || '').substring(0, 85) + '...';
      if (dashConf) dashConf.textContent = `${data.confidence}%`;

      if (data.status === 'rejected' || data.image_action === 'rejected') {
        app.showToast('🚫 Image Rejected — Human detected without a plant.');
      } else if (data.status === 'discarded' || data.image_action === 'discarded') {
        app.showToast('🗑️ Image Discarded — No plant or crop foliage detected.');
      } else if (data.is_reliable === false || data.confidence < 70) {
        app.showToast('⚠️ Photo unclear — please capture a close-up leaf photo.');
      } else if (data.is_diseased && data.image_stored) {
        app.showToast(`🚨 ${data.diagnosis} (${data.confidence}%) — Saved & Mobile Alert Sent`);
      } else {
        app.showToast(`🌿 ${data.diagnosis} (${data.confidence}%) — Healthy (not saved)`);
      }
    } catch (err) {
      console.error(err);
      app.showToast('Plant analysis could not be completed.');
    } finally {
      if (scanLine) scanLine.classList.remove('active');
      if (runBtn) { runBtn.disabled = false; runBtn.textContent = (window.i18n ? i18n.t('btn_run_disease') : 'Analyze Plant'); }
    }
  },

  // Run Pest Identification
  async runPestInference() {
    if (!this.currentPestImg) {
      app.showToast('Please upload a plant image first');
      return;
    }

    const scanLine = document.getElementById('pest-scan-line');
    const runBtn = document.getElementById('btn-run-pest');
    if (scanLine) scanLine.classList.add('active');
    if (runBtn) { runBtn.disabled = true; runBtn.textContent = '⚡ Checking Pests...'; }
    app.showToast('Checking photo for plant pests... 🐛');

    try {
      let bodyData;
      let headers = {};

      if (this.currentPestImg.startsWith('data:')) {
        bodyData = JSON.stringify({ image: this.currentPestImg });
        headers['Content-Type'] = 'application/json';
      } else {
        const blob = await fetch(this.currentPestImg).then(r => r.blob());
        const formData = new FormData();
        formData.append('image', blob, 'pest.jpg');
        bodyData = formData;
      }

      const finalHeaders = window.authModule ? window.authModule.getAuthHeaders(headers) : headers;
      const res = await fetch('/api/ai/pest', {
        method: 'POST',
        headers: finalHeaders,
        body: bodyData
      });

      if (!res.ok) throw new Error('Check unavailable');
      const data = await res.json();

      const nameEl = document.getElementById('result-pest-name');
      const riskEl = document.getElementById('result-pest-risk');
      const barEl = document.getElementById('pest-conf-bar');
      const dmgEl = document.getElementById('result-pest-damage');
      const ctrlEl = document.getElementById('result-pest-control');

      if (nameEl) nameEl.textContent = data.pest_name;
      if (riskEl) {
        riskEl.textContent = `${data.risk_level} (${data.confidence}%)`;
        riskEl.style.color = (data.confidence < 70 || !data.is_reliable) ? '#ef4444' : (data.is_pest ? '#dc2626' : '#059669');
      }
      if (barEl) {
        barEl.style.width = `${Math.min(100, Math.max(0, data.confidence || 0))}%`;
        barEl.style.background = (data.confidence < 70 || !data.is_reliable) ? '#ef4444' : (data.is_pest ? '#f59e0b' : 'var(--primary-gradient)');
      }
      if (dmgEl) dmgEl.textContent = data.damage || data.explanation || 'No pest damage found.';
      if (ctrlEl) ctrlEl.textContent = data.control || 'Continue routine field checks.';
      if (window.app && window.app.updateDashboardStats) window.app.updateDashboardStats();
      if (window.app && window.app.loadNotifications) window.app.loadNotifications();
      if (data.is_pest && window.app && window.app.loadMobileAlertConfig) {
        setTimeout(() => window.app.loadMobileAlertConfig(), 1400);
      }
      this.loadCatalogAndHistory(document.getElementById('ai-catalog-search')?.value || '');

      if (data.status === 'rejected' || data.image_action === 'rejected') {
        app.showToast('🚫 Image Rejected — Human detected without a plant.');
      } else if (data.status === 'discarded' || data.image_action === 'discarded') {
        app.showToast('🗑️ Image Discarded — No plant or crop foliage detected.');
      } else if (data.is_reliable === false || data.confidence < 70) {
        app.showToast('⚠️ Photo unclear — please capture a clearer plant photo.');
      } else if (data.is_pest && data.image_stored) {
        app.showToast(`🐛 ${data.pest_name} (${data.confidence}%) — Saved & Mobile Alert Sent`);
      } else {
        app.showToast(`🌿 ${data.pest_name} (${data.confidence}%) — Not saved`);
      }
    } catch (err) {
      console.error(err);
      app.showToast('Pest check could not be completed.');
    } finally {
      if (scanLine) scanLine.classList.remove('active');
      if (runBtn) { runBtn.disabled = false; runBtn.textContent = (window.i18n ? i18n.t('btn_run_pest') : 'Identify Pest'); }
    }
  }
};

window.detectionModule = detectionModule;
