/**
 * AgriNova - End-to-End Authentication Module
 * Separated Login / Registration / Password Recovery forms to avoid browser autofill conflicts,
 * reliable session persistence, profile synchronization, and in-app password updates.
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
            this.user = data.user;
            this.syncLandingButtons(true);
            if (sessionStorage.getItem('agrinova_in_workspace') === '1') {
              this.onAuthenticated(data.user, false);
              return;
            }
            this.showLandingView();
            return;
          }
        }
      } catch (e) {
        console.warn('[Auth] Session validation error:', e);
      }
      localStorage.removeItem('agrinova_token');
      sessionStorage.removeItem('agrinova_in_workspace');
      this.token = '';
    }
    this.syncLandingButtons(false);
    this.showLandingView();
  },

  syncLandingButtons(signedIn) {
    const signBtn = document.getElementById('ln-signin-btn');
    const regBtn = document.getElementById('ln-register-btn');
    const heroBtn = document.getElementById('ln-workspace-btn');
    const liveBtn = document.getElementById('ln-live-btn');
    const mSignBtn = document.getElementById('ln-m-signin-btn');
    const mRegBtn = document.getElementById('ln-m-register-btn');
    if (signBtn) {
      signBtn.textContent = signedIn ? 'Sign Out' : 'Log in';
      signBtn.onclick = signedIn ? () => this.logout(false) : () => this.openModal('login');
    }
    if (regBtn) {
      regBtn.textContent = signedIn ? 'Open Workspace' : 'Get Started';
      regBtn.onclick = signedIn ? () => this.enterWorkspace() : () => this.openModal('register');
    }
    if (heroBtn) {
      heroBtn.textContent = signedIn ? 'Open Farm Dashboard' : 'Open Farm Portal';
      heroBtn.onclick = signedIn ? () => this.enterWorkspace() : () => this.openModal('register');
    }
    if (liveBtn) {
      liveBtn.onclick = (e) => {
        e.preventDefault();
        this.enterWorkspaceTo('soil');
      };
    }
    if (mSignBtn) {
      mSignBtn.textContent = signedIn ? 'Sign Out' : 'Log in';
      mSignBtn.onclick = signedIn ? () => this.logout(false) : () => this.openModal('login');
    }
    if (mRegBtn) {
      mRegBtn.textContent = signedIn ? 'Open Workspace' : 'Get Started';
      mRegBtn.onclick = signedIn ? () => this.enterWorkspace() : () => this.openModal('register');
    }
  },

  enterWorkspaceTo(pageId) {
    this.pendingPage = pageId || null;
    if (this.user && this.token) {
      this.onAuthenticated(this.user, true);
    } else {
      this.openModal('login');
    }
  },

  enterWorkspace() {
    this.enterWorkspaceTo(null);
  },

  openLanding() {
    sessionStorage.removeItem('agrinova_in_workspace');
    this.syncLandingButtons(Boolean(this.user && this.token));
    this.showLandingView();
  },

  showLandingView() {
    const landing = document.getElementById('landing-view');
    const shell = document.getElementById('app-shell');
    if (landing) landing.style.display = 'block';
    if (shell) shell.style.display = 'none';
    if (window.cameraModule && window.cameraModule.stopLiveStream) {
      window.cameraModule.stopLiveStream();
    }
    if (window.landingModule && window.landingModule.init) {
      window.landingModule.init();
    }
  },

  openModal(mode = 'login') {
    this.switchMode(mode);
    const overlay = document.getElementById('auth-overlay');
    if (overlay) {
      overlay.classList.remove('unlocking');
      overlay.style.display = 'flex';
    }
    const focusId = mode === 'register'
      ? 'reg-fullname'
      : (mode === 'reset' ? 'reset-username' : 'auth-username');
    setTimeout(() => document.getElementById(focusId)?.focus(), 40);
  },

  closeModal() {
    const overlay = document.getElementById('auth-overlay');
    if (overlay) {
      overlay.style.display = 'none';
      overlay.classList.remove('unlocking');
    }
  },

  switchMode(mode) {
    this.mode = mode;
    const tabLogin = document.getElementById('tab-login');
    const tabReg = document.getElementById('tab-register');
    const loginForm = document.getElementById('auth-login-form');
    const regForm = document.getElementById('auth-register-form');
    const resetForm = document.getElementById('auth-reset-form');
    const errEl = document.getElementById('auth-error');
    const okEl = document.getElementById('auth-success');

    if (errEl) errEl.style.display = 'none';
    if (okEl) okEl.style.display = 'none';

    if (tabLogin) tabLogin.classList.toggle('active', mode === 'login');
    if (tabReg) tabReg.classList.toggle('active', mode === 'register');

    if (loginForm) loginForm.style.display = mode === 'login' ? 'block' : 'none';
    if (regForm) regForm.style.display = mode === 'register' ? 'block' : 'none';
    if (resetForm) resetForm.style.display = mode === 'reset' ? 'block' : 'none';
  },

  togglePasswordVisibility(inputId = 'auth-password', btnId = 'auth-pass-toggle') {
    const passEl = document.getElementById(inputId);
    const toggleBtn = document.getElementById(btnId);
    if (!passEl) return;
    const isHidden = passEl.type === 'password';
    passEl.type = isHidden ? 'text' : 'password';
    if (toggleBtn) toggleBtn.textContent = isHidden ? '🙈' : '👁️';
  },

  showError(msg) {
    const errEl = document.getElementById('auth-error');
    const okEl = document.getElementById('auth-success');
    if (okEl) okEl.style.display = 'none';
    if (errEl) {
      errEl.textContent = msg;
      errEl.style.display = 'block';
    }
  },

  showSuccess(msg) {
    const errEl = document.getElementById('auth-error');
    const okEl = document.getElementById('auth-success');
    if (errEl) errEl.style.display = 'none';
    if (okEl) {
      okEl.textContent = msg;
      okEl.style.display = 'block';
    }
  },

  async parseJsonSafe(res) {
    const txt = await res.text();
    try {
      return JSON.parse(txt);
    } catch (_) {
      return { status: 'error', message: res.ok ? 'Invalid server response' : `Server returned ${res.status}` };
    }
  },

  async handleLoginSubmit(e) {
    if (e) e.preventDefault();
    const errEl = document.getElementById('auth-error');
    if (errEl) errEl.style.display = 'none';

    const username = (document.getElementById('auth-username')?.value || '').trim();
    const password = document.getElementById('auth-password')?.value || '';

    if (!username || !password) {
      this.showError('Please enter your username (or email) and password.');
      return;
    }

    const submitBtn = document.getElementById('auth-submit-btn');
    const prevBtnText = submitBtn ? submitBtn.textContent : 'Sign In';
    if (submitBtn) {
      submitBtn.disabled = true;
      submitBtn.textContent = 'Signing In...';
    }

    try {
      const res = await fetch('/api/auth/login', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ username, password })
      });
      const data = await this.parseJsonSafe(res);
      if (!res.ok) {
        this.showError(data.message || 'Invalid username or password.');
        return;
      }
      this.token = data.token;
      localStorage.setItem('agrinova_token', this.token);
      this.onAuthenticated(data.user, true);
    } catch (err) {
      this.showError('Connection error: ' + err.message);
    } finally {
      if (submitBtn) {
        submitBtn.disabled = false;
        submitBtn.textContent = prevBtnText;
      }
    }
  },

  async handleRegisterSubmit(e) {
    if (e) e.preventDefault();
    const errEl = document.getElementById('auth-error');
    if (errEl) errEl.style.display = 'none';

    const fullName = (document.getElementById('reg-fullname')?.value || '').trim();
    const email = (document.getElementById('reg-email')?.value || '').trim();
    const farmName = (document.getElementById('reg-farmname')?.value || '').trim();
    const username = (document.getElementById('reg-username')?.value || '').trim();
    const password = document.getElementById('reg-password')?.value || '';
    const confirmPw = document.getElementById('reg-password-confirm')?.value || '';

    if (!username || !password) {
      this.showError('Please choose a username and password.');
      return;
    }
    if (username.length < 3) {
      this.showError('Username must be at least 3 characters.');
      return;
    }
    if (/\s/.test(username)) {
      this.showError('Username cannot contain spaces.');
      return;
    }
    if (password.length < 4) {
      this.showError('Password must be at least 4 characters.');
      return;
    }
    if (password !== confirmPw) {
      this.showError('Passwords do not match. Please enter the same password twice.');
      return;
    }
    if (email && !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email)) {
      this.showError('Please enter a valid email address.');
      return;
    }

    const submitBtn = document.getElementById('reg-submit-btn');
    const prevBtnText = submitBtn ? submitBtn.textContent : 'Create Account';
    if (submitBtn) {
      submitBtn.disabled = true;
      submitBtn.textContent = 'Creating Account...';
    }

    const currentTheme = document.documentElement.getAttribute('data-theme') || 'emerald';
    const currentLang = (window.i18n && window.i18n.currentLang) ? window.i18n.currentLang : 'en';

    try {
      const res = await fetch('/api/auth/register', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          username,
          full_name: fullName || username,
          password,
          email,
          farm_name: farmName,
          preferred_theme: currentTheme,
          preferred_lang: currentLang
        })
      });
      const data = await this.parseJsonSafe(res);
      if (!res.ok) {
        this.showError(data.message || 'Registration failed.');
        return;
      }
      this.token = data.token;
      localStorage.setItem('agrinova_token', this.token);
      this.onAuthenticated(data.user, true);
    } catch (err) {
      this.showError('Connection error: ' + err.message);
    } finally {
      if (submitBtn) {
        submitBtn.disabled = false;
        submitBtn.textContent = prevBtnText;
      }
    }
  },

  async handleResetSubmit(e) {
    if (e) e.preventDefault();
    const errEl = document.getElementById('auth-error');
    if (errEl) errEl.style.display = 'none';

    const username = (document.getElementById('reset-username')?.value || '').trim();
    const email = (document.getElementById('reset-email')?.value || '').trim();
    const newPassword = document.getElementById('reset-new-password')?.value || '';
    const confirmPassword = document.getElementById('reset-confirm-password')?.value || '';

    if (!username || !email) {
      this.showError('Enter both your registered username and email address.');
      return;
    }
    if (newPassword.length < 4) {
      this.showError('New password must be at least 4 characters.');
      return;
    }
    if (newPassword !== confirmPassword) {
      this.showError('New passwords do not match.');
      return;
    }

    const btn = document.getElementById('reset-submit-btn');
    const prevText = btn ? btn.textContent : 'Update Password';
    if (btn) {
      btn.disabled = true;
      btn.textContent = 'Updating...';
    }

    try {
      const res = await fetch('/api/auth/reset-password', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ username, email, new_password: newPassword })
      });
      const data = await this.parseJsonSafe(res);
      if (!res.ok) {
        this.showError(data.message || 'Could not reset password.');
        return;
      }
      const loginUser = document.getElementById('auth-username');
      const loginPass = document.getElementById('auth-password');
      if (loginUser) loginUser.value = username;
      if (loginPass) loginPass.value = newPassword;
      this.switchMode('login');
      this.showSuccess('Password updated! You can now sign in with your new password.');
    } catch (err) {
      this.showError('Connection error: ' + err.message);
    } finally {
      if (btn) {
        btn.disabled = false;
        btn.textContent = prevText;
      }
    }
  },

  async handleSubmit(e) {
    if (this.mode === 'register') return this.handleRegisterSubmit(e);
    if (this.mode === 'reset') return this.handleResetSubmit(e);
    return this.handleLoginSubmit(e);
  },

  onAuthenticated(user, animate = true) {
    this.user = user;
    sessionStorage.setItem('agrinova_in_workspace', '1');
    this.syncLandingButtons(true);
    const prof = user.profile || {};

    const landing = document.getElementById('landing-view');
    const shell = document.getElementById('app-shell');
    if (landing) landing.style.display = 'none';
    if (shell) shell.style.display = 'flex';

    const userBadge = document.getElementById('sidebar-user-name');
    if (userBadge) userBadge.textContent = user.full_name || user.username;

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
    if (window.soilModule && window.soilModule.fetchLiveSoilData) {
      window.soilModule.fetchLiveSoilData();
    }
    if (this.pendingPage && window.app && window.app.navigateTo) {
      const target = this.pendingPage;
      this.pendingPage = null;
      window.app.navigateTo(target);
    }

    const overlay = document.getElementById('auth-overlay');
    if (overlay) {
      if (animate) {
        overlay.classList.add('unlocking');
        setTimeout(() => {
          overlay.style.display = 'none';
          overlay.classList.remove('unlocking');
        }, 260);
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
      const data = await this.parseJsonSafe(res);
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

  async changePassword() {
    if (!this.token) return;
    const currentPassword = document.getElementById('prof-cur-pw')?.value || '';
    const newPassword = document.getElementById('prof-new-pw')?.value || '';
    const confirmPassword = document.getElementById('prof-confirm-pw')?.value || '';
    if (!currentPassword || !newPassword) {
      if (window.app) window.app.showToast('Enter your current and new password.');
      return;
    }
    if (newPassword.length < 4) {
      if (window.app) window.app.showToast('New password must be at least 4 characters.');
      return;
    }
    if (newPassword !== confirmPassword) {
      if (window.app) window.app.showToast('New passwords do not match.');
      return;
    }
    try {
      const res = await fetch('/api/auth/change-password', {
        method: 'POST',
        headers: this.getAuthHeaders({ 'Content-Type': 'application/json' }),
        body: JSON.stringify({ current_password: currentPassword, new_password: newPassword })
      });
      const data = await this.parseJsonSafe(res);
      if (!res.ok) {
        if (window.app) window.app.showToast('⚠️ ' + (data.message || 'Could not update password.'));
        return;
      }
      ['prof-cur-pw', 'prof-new-pw', 'prof-confirm-pw'].forEach((id) => {
        const el = document.getElementById(id);
        if (el) el.value = '';
      });
      if (window.app) window.app.showToast('✅ Password updated successfully!');
    } catch (err) {
      if (window.app) window.app.showToast('⚠️ Password change error: ' + err.message);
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
    this.showLandingView();
    this.openModal('login');
  },

  async logout(showPrompt = true) {
    try {
      if (this.token) {
        await fetch('/api/auth/logout', {
          method: 'POST',
          headers: this.getAuthHeaders()
        });
      }
    } catch (e) {}
    localStorage.removeItem('agrinova_token');
    sessionStorage.removeItem('agrinova_in_workspace');
    this.token = '';
    this.user = null;
    this.syncLandingButtons(false);
    ['auth-password', 'reg-password', 'reg-password-confirm', 'reset-new-password', 'reset-confirm-password'].forEach((id) => {
      const el = document.getElementById(id);
      if (el) {
        el.value = '';
        el.type = 'password';
      }
    });
    const errEl = document.getElementById('auth-error');
    if (errEl) errEl.style.display = 'none';
    const userBadge = document.getElementById('sidebar-user-name');
    if (userBadge) userBadge.textContent = 'Farmer';
    const histBox = document.getElementById('detection-history-list');
    if (histBox) histBox.innerHTML = '';
    this.showLandingView();
    if (showPrompt) {
      this.openModal('login');
    }
  }
};

window.authModule = authModule;
