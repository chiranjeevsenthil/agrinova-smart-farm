/**
 * AgriNova - End-to-End Authentication Module
 * Handles Sign In, Registration, Session Persistence, and Logout
 */

const authModule = {
  token: localStorage.getItem('agrinova_token') || '',
  user: null,
  mode: 'login',

  getAuthHeaders(extra = {}) {
    const h = { ...extra };
    if (this.token) h['Authorization'] = `Bearer ${this.token}`;
    return h;
  },

  async init() {
    if (this.token) {
      try {
        const res = await fetch('/api/auth/me', {
          headers: this.getAuthHeaders()
        });
        if (res.ok) {
          const data = await res.json();
          if (data.authenticated && data.user) {
            this.onAuthenticated(data.user, false);
            return;
          }
        }
      } catch (e) {
        console.warn('[Auth] Session validation error:', e);
      }
      localStorage.removeItem('agrinova_token');
      this.token = '';
    }
    this.showLoginScreen();
  },

  switchMode(mode) {
    this.mode = mode;
    const tabLogin = document.getElementById('tab-login');
    const tabReg = document.getElementById('tab-register');
    const nameGroup = document.getElementById('auth-fullname-group');
    const emailGroup = document.getElementById('auth-email-group');
    const farmGroup = document.getElementById('auth-farm-group');
    const submitBtn = document.getElementById('auth-submit-btn');
    const errEl = document.getElementById('auth-error');

    if (errEl) errEl.style.display = 'none';
    if (mode === 'register') {
      if (tabLogin) tabLogin.classList.remove('active');
      if (tabReg) tabReg.classList.add('active');
      if (nameGroup) nameGroup.style.display = 'block';
      if (emailGroup) emailGroup.style.display = 'block';
      if (farmGroup) farmGroup.style.display = 'block';
      if (submitBtn) submitBtn.textContent = window.i18n ? i18n.t('btn_register') : 'Create Account';
    } else {
      if (tabReg) tabReg.classList.remove('active');
      if (tabLogin) tabLogin.classList.add('active');
      if (nameGroup) nameGroup.style.display = 'none';
      if (emailGroup) emailGroup.style.display = 'none';
      if (farmGroup) farmGroup.style.display = 'none';
      if (submitBtn) submitBtn.textContent = window.i18n ? i18n.t('btn_signin') : 'Sign In';
    }
  },

  showError(msg) {
    const errEl = document.getElementById('auth-error');
    if (errEl) {
      errEl.textContent = msg;
      errEl.style.display = 'block';
    }
  },

  async handleSubmit(e) {
    if (e) e.preventDefault();
    const username = (document.getElementById('auth-username')?.value || '').trim();
    const password = document.getElementById('auth-password')?.value || '';
    const fullName = (document.getElementById('auth-fullname')?.value || '').trim();
    const email = (document.getElementById('auth-email')?.value || '').trim();
    const farmName = (document.getElementById('auth-farmname')?.value || '').trim();

    if (!username || !password) {
      this.showError('Please enter username and password.');
      return;
    }

    const endpoint = this.mode === 'register' ? '/api/auth/register' : '/api/auth/login';
    const currentTheme = document.documentElement.getAttribute('data-theme') || 'emerald';
    const currentLang = (window.i18n && window.i18n.currentLang) ? window.i18n.currentLang : 'en';
    const payload = this.mode === 'register'
      ? {
          username,
          full_name: fullName || username,
          password,
          email,
          farm_name: farmName,
          preferred_theme: currentTheme,
          preferred_lang: currentLang
        }
      : { username, password };

    try {
      const res = await fetch(endpoint, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload)
      });
      const data = await res.json();
      if (!res.ok) {
        this.showError(data.message || 'Authentication failed');
        return;
      }
      this.token = data.token;
      localStorage.setItem('agrinova_token', this.token);
      this.onAuthenticated(data.user, true);
    } catch (err) {
      this.showError('Connection error: ' + err.message);
    }
  },

  onAuthenticated(user, animate = true) {
    this.user = user;
    const prof = user.profile || {};

    const userBadge = document.getElementById('sidebar-user-name');
    if (userBadge) userBadge.textContent = user.full_name || user.username;

    // Sync user's DB-stored language & theme preferences
    if (prof.preferred_theme && window.app && window.app.setTheme) {
      window.app.setTheme(prof.preferred_theme, false, false);
    }
    if (prof.preferred_lang && window.i18n && window.i18n.setLanguage) {
      window.i18n.setLanguage(prof.preferred_lang, false, false);
    }

    this.populateProfileForm(user);
    this.loadUserActivity();
    if (window.assistantModule && window.assistantModule.loadFromServer) {
      window.assistantModule.loadFromServer();
    }
    if (window.detectionModule && window.detectionModule.loadCatalogAndHistory) {
      window.detectionModule.loadCatalogAndHistory('');
    }
    if (window.app && window.app.updateDashboardStats) {
      window.app.updateDashboardStats();
    }
    if (window.app && window.app.loadMobileAlertConfig) {
      window.app.loadMobileAlertConfig();
    }

    const overlay = document.getElementById('auth-overlay');
    if (overlay) {
      if (animate) {
        overlay.classList.add('unlocking');
        setTimeout(() => {
          overlay.style.display = 'none';
          overlay.classList.remove('unlocking');
        }, 380);
      } else {
        overlay.style.display = 'none';
      }
    }
    if (animate && window.app && window.app.showToast) {
      window.app.showToast(`Welcome, ${user.full_name || user.username}!`);
    }
  },

  populateProfileForm(user) {
    if (!user) return;
    const p = user.profile || {};
    const setVal = (id, val) => {
      const el = document.getElementById(id);
      if (el) el.value = val ?? '';
    };
    setVal('prof-username', user.username || '');
    setVal('prof-fullname', user.full_name || '');
    setVal('prof-email', p.email || '');
    setVal('prof-phone', p.phone || '');
    setVal('prof-farmname', p.farm_name || '');
    setVal('prof-farmlocation', p.farm_location || '');
    setVal('prof-farmsize', p.farm_size_acres ? String(p.farm_size_acres) : '');
    setVal('prof-crops', p.primary_crops || '');
    setVal('prof-soiltype', p.soil_type || '');
  },

  async saveProfile() {
    if (!this.token) {
      if (window.app) window.app.showToast('Please sign in first.');
      return;
    }
    const val = (id) => (document.getElementById(id)?.value || '').trim();
    const payload = {
      full_name: val('prof-fullname'),
      email: val('prof-email'),
      phone: val('prof-phone'),
      farm_name: val('prof-farmname'),
      farm_location: val('prof-farmlocation'),
      farm_size_acres: val('prof-farmsize') || '0',
      primary_crops: val('prof-crops'),
      soil_type: val('prof-soiltype')
    };
    try {
      const res = await fetch('/api/user/profile', {
        method: 'PUT',
        headers: this.getAuthHeaders({ 'Content-Type': 'application/json' }),
        body: JSON.stringify(payload)
      });
      const data = await res.json();
      if (!res.ok) {
        if (window.app) window.app.showToast(data.message || 'Could not save profile.');
        return;
      }
      this.user = data.user;
      const userBadge = document.getElementById('sidebar-user-name');
      if (userBadge) userBadge.textContent = data.user.full_name || data.user.username;
      this.populateProfileForm(data.user);
      if (window.app && window.app.updateDashboardStats) {
        window.app.updateDashboardStats();
      }
      if (window.app) window.app.showToast('✅ Farm profile saved!');
    } catch (err) {
      if (window.app) window.app.showToast('Profile save error: ' + err.message);
    }
  },

  async savePreference(prefs) {
    if (!this.token) return;
    try {
      await fetch('/api/user/preferences', {
        method: 'POST',
        headers: this.getAuthHeaders({ 'Content-Type': 'application/json' }),
        body: JSON.stringify(prefs)
      });
    } catch (e) {}
  },

  async loadUserActivity() {
    if (!this.token) return;
    try {
      const res = await fetch('/api/user/activity', { headers: this.getAuthHeaders() });
      if (!res.ok) return;
      const data = await res.json();
      const s = data.summary || {};

      const setTxt = (id, v) => {
        const el = document.getElementById(id);
        if (el) el.textContent = v;
      };
      setTxt('db-stat-users', s.total_registered_users ?? '--');
      setTxt('db-stat-chats', s.chat_messages ?? '--');
      setTxt('db-stat-scans', s.user_scans ?? '--');
      setTxt('db-stat-feedback', s.feedback_submitted ?? '--');

      const logBox = document.getElementById('user-activity-list');
      if (logBox) {
        const logs = data.logs || [];
        if (logs.length === 0) {
          logBox.innerHTML = `<div style="color: var(--text-muted); font-size: 12.5px;">No activity recorded yet.</div>`;
        } else {
          logBox.innerHTML = logs.slice(0, 8).map(l => `
            <div style="display:flex; justify-content:space-between; gap:10px; padding:7px 0; border-bottom:1px solid var(--border); font-size:12.5px;">
              <div><strong>${this.escapeHtml(l.action)}</strong> — <span style="color:var(--text-muted);">${this.escapeHtml(l.details || '')}</span></div>
              <span style="color:var(--text-muted); white-space:nowrap; font-size:11px;">${this.escapeHtml(l.time_local || '')}</span>
            </div>
          `).join('');
        }
      }

      const accBox = document.getElementById('db-users-table');
      if (accBox) {
        const users = data.registered_users || [];
        accBox.innerHTML = users.map(u => `
          <div style="display:flex; justify-content:space-between; align-items:center; gap:10px; padding:8px 10px; border:1px solid var(--border); border-radius:8px; font-size:12.5px; background:var(--surface-soft, rgba(16,185,129,0.04));">
            <div>
              <strong>${this.escapeHtml(u.full_name || u.username)}</strong>
              <span style="color:var(--text-muted);">(@${this.escapeHtml(u.username)})</span>
              ${u.farm_name ? `<div style="font-size:11.5px; color:var(--primary-dark);">🌾 ${this.escapeHtml(u.farm_name)}${u.farm_location ? ' • ' + this.escapeHtml(u.farm_location) : ''}</div>` : ''}
            </div>
            <div style="text-align:right; font-size:11px; color:var(--text-muted);">
              <div>${this.escapeHtml((u.preferred_lang || 'en').toUpperCase())} / ${this.escapeHtml(u.preferred_theme || 'emerald')}</div>
              <div>${u.last_login_local ? 'Last: ' + this.escapeHtml(u.last_login_local) : 'Created: ' + this.escapeHtml(u.created_local || '')}</div>
            </div>
          </div>
        `).join('');
      }
    } catch (e) {}
  },

  escapeHtml(str) {
    return String(str)
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;');
  },

  showLoginScreen() {
    const overlay = document.getElementById('auth-overlay');
    if (overlay) {
      overlay.style.display = 'flex';
    }
  },

  async logout() {
    try {
      if (this.token) {
        await fetch('/api/auth/logout', {
          method: 'POST',
          headers: this.getAuthHeaders()
        });
      }
    } catch (e) {}
    localStorage.removeItem('agrinova_token');
    this.token = '';
    this.user = null;
    this.showLoginScreen();
  }
};

window.authModule = authModule;
