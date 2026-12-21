/**
 * AgriNova - Advanced AI Agronomy Assistant Module
 * Connects to live Flask telemetry/chatbot API, supports photo disease scanning,
 * voice dictation, dynamic follow-up chips, and local session persistence.
 */

const assistantModule = {
  STORAGE_KEY: 'agrinova_chat_history_v1',
  isBusy: false,
  recognition: null,
  isListening: false,

  init() {
    const input = document.getElementById('chat-input');
    if (input) {
      input.addEventListener('keydown', (e) => {
        if (e.key === 'Enter' && !e.shiftKey) {
          e.preventDefault();
          this.handleSend(e);
        }
      });
      input.addEventListener('paste', (e) => {
        const items = e.clipboardData && e.clipboardData.items;
        if (!items) return;
        for (const item of items) {
          if (item.type && item.type.startsWith('image/')) {
            e.preventDefault();
            const file = item.getAsFile();
            if (file) this.processImageFile(file, 'pasted-leaf.png');
            break;
          }
        }
      });
    }

    const voiceBtn = document.getElementById('chat-voice-btn');
    const SpeechRec = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (!SpeechRec && voiceBtn) {
      voiceBtn.style.display = 'none';
    }

    this.restoreHistory();
  },

  async handleSend(e) {
    if (e) e.preventDefault();
    if (this.isBusy) return;

    const input = document.getElementById('chat-input');
    if (!input) return;

    const query = input.value.trim();
    if (!query) return;

    this.addMessage(this.escapeHtml(query), 'user');
    input.value = '';
    await this.askBackend({ message: query });
  },

  async sendQuickPrompt(text) {
    if (this.isBusy || !text) return;
    this.addMessage(this.escapeHtml(text), 'user');
    await this.askBackend({ message: text });
  },

  async scanLiveCamera() {
    if (this.isBusy) return;
    this.addMessage('📸 Scan live field camera frame for diseases &amp; pests', 'user');
    await this.askBackend({ message: 'Scan live camera frame', use_live_camera: true });
  },

  async handleImageUpload(fileInput) {
    if (this.isBusy || !fileInput || !fileInput.files || !fileInput.files[0]) return;
    const file = fileInput.files[0];
    fileInput.value = '';
    this.processImageFile(file, file.name);
  },

  processImageFile(file, displayName) {
    if (this.isBusy || !file) return;
    const reader = new FileReader();
    reader.onload = async (ev) => {
      const safeName = this.escapeHtml(displayName || 'leaf-photo.jpg');
      const thumbHtml = `<img class="chat-thumb" src="${ev.target.result}" alt="Uploaded leaf"><div>Uploaded <strong>${safeName}</strong> for Plant Health Analysis</div>`;
      this.addMessage(thumbHtml, 'user');

      const formData = new FormData();
      formData.append('image', file);
      formData.append('message', `Analyze uploaded photo: ${displayName || 'leaf'}`);
      await this.askBackendForm(formData);
    };
    reader.readAsDataURL(file);
  },

  refreshLanguageUI() {
    const t = (k, fb) => (window.i18n ? window.i18n.t(k) : fb);
    const welcomeEl = document.getElementById('chat-welcome-bubble');
    if (welcomeEl) welcomeEl.textContent = t('chat_welcome', welcomeEl.textContent);

    const chipsBox = document.getElementById('chat-quick-chips');
    if (chipsBox && !this.hasDynamicFollowups) {
      const defaults = [
        t('chip_farm_status', '📊 Live Farm Status'),
        t('chip_early_blight', '🍅 Early Blight'),
        t('chip_irrigation', '💧 Irrigation Guide'),
        t('chip_deficiencies', '🧪 Deficiencies'),
        t('chip_organic_spray', '🌿 Organic Spray')
      ];
      this.renderFollowupChips(defaults, false);
    }
  },

  sanitizeBotReply(raw) {
    return String(raw || '')
      .replace(/ESP32-CAM/gi, 'Plant Camera')
      .replace(/ESP32-WROOM-32E/gi, 'Soil Monitor')
      .replace(/DHT11/gi, 'Air Weather')
      .replace(/GPIO\s*\d+/gi, 'Field Channel')
      .replace(/Raw ADC|ADC/gi, 'Signal')
      .replace(/Soil Moisture Sensor/gi, 'Soil Moisture')
      .replace(/Soil Sensor/gi, 'Soil Moisture')
      .replace(/Sensor de Suelo/gi, 'Humedad del Suelo')
      .replace(/Guardrail \(<70%\)/gi, 'Unclear Image')
      .replace(/AI Model Prediction/gi, 'Plant Health Analysis')
      .replace(/Model Confidence/gi, 'Prediction Confidence')
      .replace(/ESP32/gi, 'Field Device');
  },

  async askBackend(payload) {
    this.isBusy = true;
    const typingEl = this.showTypingIndicator();
    const lang = window.i18n ? window.i18n.currentLang : 'en';
    try {
      const hdrs = window.authModule
        ? window.authModule.getAuthHeaders({ 'Content-Type': 'application/json' })
        : { 'Content-Type': 'application/json' };
      const res = await fetch('/api/assistant/chat', {
        method: 'POST',
        headers: hdrs,
        body: JSON.stringify({ ...payload, lang })
      });
      const data = await res.json();
      if (typingEl) typingEl.remove();

      let html = this.sanitizeBotReply(data.reply || 'No response received.');
      if (data.image_data_url) {
        html = `<img class="chat-thumb" src="${data.image_data_url}" alt="Camera scan">` + html;
      }
      this.addMessage(html, 'bot', true);
      if (Array.isArray(data.followups) && data.followups.length > 0) {
        this.renderFollowupChips(data.followups, true);
      }
      if (data.category === 'image_scan' && window.app && window.app.loadNotifications) {
        window.app.loadNotifications();
      }
    } catch (err) {
      if (typingEl) typingEl.remove();
      this.addMessage(`⚠️ Could not connect right now (${this.escapeHtml(err.message)}).`, 'bot', false);
    } finally {
      this.isBusy = false;
    }
  },

  async askBackendForm(formData) {
    this.isBusy = true;
    const typingEl = this.showTypingIndicator();
    const lang = window.i18n ? window.i18n.currentLang : 'en';
    formData.append('lang', lang);
    try {
      const hdrs = window.authModule ? window.authModule.getAuthHeaders() : {};
      const res = await fetch('/api/assistant/chat', {
        method: 'POST',
        headers: hdrs,
        body: formData
      });
      const data = await res.json();
      if (typingEl) typingEl.remove();
      this.addMessage(this.sanitizeBotReply(data.reply || 'Analysis complete.'), 'bot', true);
      if (Array.isArray(data.followups) && data.followups.length > 0) {
        this.renderFollowupChips(data.followups, true);
      }
      if (data.category === 'image_scan' && window.app && window.app.loadNotifications) {
        window.app.loadNotifications();
      }
    } catch (err) {
      if (typingEl) typingEl.remove();
      this.addMessage(`⚠️ Photo check failed: ${this.escapeHtml(err.message)}`, 'bot', false);
    } finally {
      this.isBusy = false;
    }
  },

  toggleVoiceInput() {
    const SpeechRec = window.SpeechRecognition || window.webkitSpeechRecognition;
    const btn = document.getElementById('chat-voice-btn');
    const input = document.getElementById('chat-input');
    if (!SpeechRec || !input) return;

    if (this.isListening && this.recognition) {
      this.recognition.stop();
      return;
    }

    const rec = new SpeechRec();
    this.recognition = rec;
    rec.lang = (window.i18n && window.i18n.currentLang === 'ta') ? 'ta-IN'
      : (window.i18n && window.i18n.currentLang === 'hi') ? 'hi-IN'
      : 'en-US';
    rec.interimResults = false;
    rec.maxAlternatives = 1;

    this.isListening = true;
    if (btn) btn.textContent = '🔴';

    rec.onresult = (event) => {
      const transcript = event.results[0][0].transcript;
      input.value = transcript;
      this.handleSend();
    };
    rec.onerror = () => {
      this.isListening = false;
      if (btn) btn.textContent = '🎤';
    };
    rec.onend = () => {
      this.isListening = false;
      if (btn) btn.textContent = '🎤';
    };
    rec.start();
  },

  renderFollowupChips(items, isDynamic = true) {
    this.hasDynamicFollowups = isDynamic;
    const box = document.getElementById('chat-quick-chips');
    if (!box) return;
    box.innerHTML = items.map(text => {
      const safe = this.escapeHtml(text);
      return `<button type="button" class="chip" data-prompt="${safe}">${safe}</button>`;
    }).join('');
    box.querySelectorAll('button.chip').forEach(btn => {
      btn.addEventListener('click', () => this.sendQuickPrompt(btn.getAttribute('data-prompt')));
    });
  },

  showTypingIndicator() {
    const container = document.getElementById('chat-messages');
    if (!container) return null;
    const el = document.createElement('div');
    el.className = 'chat-bubble bot';
    el.innerHTML = '<em>🌿 Checking your farm status &amp; crop care guide...</em>';
    container.appendChild(el);
    container.scrollTop = container.scrollHeight;
    return el;
  },

  addMessage(content, sender, save = true) {
    const container = document.getElementById('chat-messages');
    if (!container) return;

    const bubble = document.createElement('div');
    bubble.className = `chat-bubble ${sender}`;
    bubble.innerHTML = content;

    if (sender === 'bot') {
      const meta = document.createElement('div');
      meta.className = 'chat-meta-row';
      const copyBtn = document.createElement('button');
      copyBtn.type = 'button';
      copyBtn.className = 'chat-copy-btn';
      copyBtn.textContent = '📋 Copy';
      copyBtn.onclick = () => {
        navigator.clipboard?.writeText(bubble.innerText.replace('📋 Copy', '').trim());
        copyBtn.textContent = '✓ Copied';
        setTimeout(() => { copyBtn.textContent = '📋 Copy'; }, 1500);
      };
      meta.appendChild(copyBtn);
      bubble.appendChild(meta);
    }

    container.appendChild(bubble);
    container.scrollTop = container.scrollHeight;

    if (save) {
      this.saveMessage(content, sender);
    }
  },

  saveMessage(content, sender) {
    try {
      const raw = localStorage.getItem(this.STORAGE_KEY);
      const list = raw ? JSON.parse(raw) : [];
      // Skip storing huge base64 thumbnails in localStorage
      if (content.includes('data:image/') && content.length > 80000) {
        list.push({ sender, content: '<em>[Analyzed plant image in previous session]</em>' });
      } else {
        list.push({ sender, content });
      }
      localStorage.setItem(this.STORAGE_KEY, JSON.stringify(list.slice(-30)));
    } catch (e) {}
  },

  restoreHistory() {
    try {
      const raw = localStorage.getItem(this.STORAGE_KEY);
      if (!raw) return;
      const list = JSON.parse(raw);
      if (!Array.isArray(list) || list.length === 0) return;
      const container = document.getElementById('chat-messages');
      if (!container) return;
      container.innerHTML = '';
      list.forEach(m => this.addMessage(m.content, m.sender, false));
    } catch (e) {}
  },

  async loadFromServer() {
    if (!window.authModule || !window.authModule.token) return;
    try {
      const res = await fetch('/api/user/chat?limit=40', {
        headers: window.authModule.getAuthHeaders()
      });
      if (!res.ok) return;
      const data = await res.json();
      const msgs = data.messages || [];
      if (msgs.length === 0) return;
      const container = document.getElementById('chat-messages');
      if (!container) return;
      container.innerHTML = '';
      msgs.forEach(m => this.addMessage(m.content, m.sender, false));
      localStorage.setItem(this.STORAGE_KEY, JSON.stringify(msgs.map(m => ({ sender: m.sender, content: m.content }))));
    } catch (e) {}
  },

  async clearHistory() {
    try { localStorage.removeItem(this.STORAGE_KEY); } catch (e) {}
    if (window.authModule && window.authModule.token) {
      try {
        await fetch('/api/user/chat', {
          method: 'DELETE',
          headers: window.authModule.getAuthHeaders()
        });
        window.authModule.loadUserActivity();
      } catch (e) {}
    }
    const container = document.getElementById('chat-messages');
    if (container) {
      container.innerHTML = `<div class="chat-bubble bot">👋 Chat cleared! Ask about your live farm status, diseases, pests, irrigation, or attach a crop photo.</div>`;
    }
  },

  escapeHtml(str) {
    return String(str)
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;');
  }
};

window.assistantModule = assistantModule;
