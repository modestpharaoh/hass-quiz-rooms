/* Home Assistant Sidebar Admin Panel Web Component (<quizrooms-admin-panel>)
   Authenticated via hass.fetchWithAuth and hass.callService.
   Includes Live Room Monitor, TV Remote Control, Pack Importer (.json/.zip), and Light/Dark/Auto theme pill. */

const THEME_KEY = "quizrooms_theme";
const ADMIN_TAB_KEY = "quizrooms_admin_tab";

class QuizRoomsAdminPanel extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this._hass = null;
    this._state = null;
    this._pollTimer = null;
    this._themeMode = this._loadThemeMode();
    this._activeTab = this._loadActiveTab();
    this._uploadStatus = null;
    this._pendingFile = null;
    this._overwrite = false;
    this._showDocs = false;
    this._stageDraft = null;
    this._stageDirty = false;
    this._stageRendered = false;
    this._lastStageSig = null;
    this._scheduleDraft = null;
    this._scheduleDirty = false;
    this._savingSchedule = false;
    this._lastScheduleSig = null;
    this._lastPacksSig = null;
    this._lightFilter = "";
    this._packSearch = "";
    this._packFilter = "all";
    this._packAgeFilter = "all";
    this._expandedPackId = null;
    this._loadingPreviewId = null;
    this._packPreviewCache = {};
    this._qrRoomCode = null;
    this._mql = window.matchMedia("(prefers-color-scheme: dark)");
    this._onMediaChange = () => this._applyTheme();
  }

  set hass(hass) {
    const first = !this._hass;
    this._hass = hass;
    if (first) {
      this._renderShell();
      this._applyTheme();
      this._fetchState();
      this._startPolling();
    }
  }

  _startPolling() {
    if (!this._pollTimer && this._hass) {
      this._pollTimer = setInterval(() => this._fetchState(), 4000);
    }
  }

  connectedCallback() {
    if (this._mql.addEventListener) this._mql.addEventListener("change", this._onMediaChange);
    this._startPolling();
  }

  disconnectedCallback() {
    if (this._pollTimer) {
      clearInterval(this._pollTimer);
      this._pollTimer = null;
    }
    if (this._bannerTimer) {
      clearTimeout(this._bannerTimer);
      this._bannerTimer = null;
    }
    this._qrRoomCode = null;
    if (this._mql.removeEventListener) this._mql.removeEventListener("change", this._onMediaChange);
  }

  _loadThemeMode() {
    try {
      const saved = localStorage.getItem(THEME_KEY);
      return ["auto", "light", "dark"].includes(saved) ? saved : "auto";
    } catch (_) {
      return "auto";
    }
  }

  _loadActiveTab() {
    try {
      const saved = localStorage.getItem(ADMIN_TAB_KEY);
      return ["live", "stage", "schedule", "packs"].includes(saved) ? saved : "live";
    } catch (_) {
      return "live";
    }
  }

  _setActiveTab(tab) {
    if (!["live", "stage", "schedule", "packs"].includes(tab)) return;
    this._activeTab = tab;
    try { localStorage.setItem(ADMIN_TAB_KEY, tab); } catch (_) {}
    this._applyActiveTab();
  }

  _applyActiveTab() {
    if (!this.shadowRoot) return;
    const panels = {
      live: this.shadowRoot.getElementById("admin-live-mount"),
      stage: this.shadowRoot.getElementById("admin-stage-mount"),
      schedule: this.shadowRoot.getElementById("admin-schedule-mount"),
      packs: this.shadowRoot.getElementById("admin-packs-mount"),
    };
    Object.entries(panels).forEach(([key, el]) => {
      if (el) el.classList.toggle("hidden", key !== this._activeTab);
    });
    this.shadowRoot.querySelectorAll(".tab-btn").forEach((btn) => {
      const active = btn.dataset.tab === this._activeTab;
      btn.classList.toggle("active", active);
      btn.setAttribute("aria-selected", String(active));
    });
  }

  _setThemeMode(mode) {
    this._themeMode = mode;
    try { localStorage.setItem(THEME_KEY, mode); } catch (_) {}
    this._applyTheme();
  }

  _applyTheme() {
    const host = this.shadowRoot && this.shadowRoot.getElementById("panel-root");
    if (!host) return;
    let resolved = this._themeMode;
    if (resolved === "auto") {
      const haDark = this._hass && this._hass.themes && this._hass.themes.darkMode;
      resolved = typeof haDark === "boolean" ? (haDark ? "dark" : "light") : (this._mql.matches ? "dark" : "light");
    }
    host.dataset.theme = resolved;
    this.shadowRoot.querySelectorAll(".theme-pill button").forEach((btn) => {
      btn.setAttribute("aria-pressed", String(btn.dataset.mode === this._themeMode));
    });
  }

  _getOrInitStageDraft() {
    if (!this._stageDraft) {
      const stage = this._getStageData();
      this._stageDraft = JSON.parse(JSON.stringify(stage.config));
    }
    return this._stageDraft;
  }

  async _fetchState(opts = {}) {
    if (!this._hass) return;
    if ((this._savingStage || this._savingSchedule) && !opts.fromSave) return;
    const reqSeq = (this._fetchSeq = (this._fetchSeq || 0) + 1);
    try {
      const resp = await this._hass.fetchWithAuth("/quizrooms/api/admin/state");
      if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
      const nextState = await resp.json();
      // Discard stale out-of-order responses or background polls that raced with a save
      if (reqSeq !== this._fetchSeq) return;
      if ((this._savingStage || this._savingSchedule) && !opts.fromSave) return;
      this._state = nextState;
      if (this._state && this._state.stage_effects && this._state.stage_effects.config) {
        const serverCfg = this._state.stage_effects.config;
        if (!this._stageDraft) {
          this._stageDraft = JSON.parse(JSON.stringify(serverCfg));
        } else if (!this._stageDirty && JSON.stringify(this._stageDraft) !== JSON.stringify(serverCfg)) {
          this._stageDraft = JSON.parse(JSON.stringify(serverCfg));
        }
      }
      if (this._state && this._state.access_schedule && this._state.access_schedule.config) {
        const schedCfg = this._state.access_schedule.config;
        if (!this._scheduleDraft) {
          this._scheduleDraft = JSON.parse(JSON.stringify(schedCfg));
        } else if (!this._scheduleDirty && JSON.stringify(this._scheduleDraft) !== JSON.stringify(schedCfg)) {
          this._scheduleDraft = JSON.parse(JSON.stringify(schedCfg));
        }
      }
      this._renderContent(opts);
    } catch (err) {
      console.error("QuizRooms Admin fetch failed", err);
    }
  }

  _isInteractingInside(container) {
    if (!container || !this.shadowRoot) return false;
    const active = this.shadowRoot.activeElement;
    if (!active || !container.contains(active)) return false;
    const tag = (active.tagName || "").toUpperCase();
    return tag === "SELECT" || tag === "INPUT" || tag === "TEXTAREA";
  }

  _syncDirtyUI() {
    if (!this.shadowRoot) return;
    const dirty = Boolean(this._stageDirty);
    const badge = this.shadowRoot.getElementById("stage-sync-badge");
    if (badge) {
      badge.textContent = dirty ? "Unsaved Changes" : "Synced";
      badge.className = dirty ? "badge badge-warn" : "badge badge-ok";
    }
    const saveBtn = this.shadowRoot.getElementById("stage-save-btn");
    if (saveBtn) {
      saveBtn.classList.toggle("btn-dirty-pulse", dirty);
    }
    const discardBtn = this.shadowRoot.getElementById("stage-discard-btn");
    if (discardBtn) {
      discardBtn.disabled = !dirty;
      discardBtn.classList.toggle("hidden", !dirty);
    }
    const tabDot = this.shadowRoot.getElementById("tab-stage-dirty-dot");
    if (tabDot) {
      tabDot.classList.toggle("hidden", !dirty);
    }

    const schedDirty = Boolean(this._scheduleDirty);
    const schedBadge = this.shadowRoot.getElementById("schedule-sync-badge");
    if (schedBadge) {
      schedBadge.textContent = schedDirty ? "Unsaved Changes" : "Synced";
      schedBadge.className = schedDirty ? "badge badge-warn" : "badge badge-ok";
    }
    const schedSaveBtn = this.shadowRoot.getElementById("schedule-save-btn");
    if (schedSaveBtn) {
      schedSaveBtn.classList.toggle("btn-dirty-pulse", schedDirty);
    }
    const schedDiscardBtn = this.shadowRoot.getElementById("schedule-discard-btn");
    if (schedDiscardBtn) {
      schedDiscardBtn.disabled = !schedDirty;
      schedDiscardBtn.classList.toggle("hidden", !schedDirty);
    }
    const schedDot = this.shadowRoot.getElementById("tab-schedule-dirty-dot");
    if (schedDot) {
      schedDot.classList.toggle("hidden", !schedDirty);
    }
  }

  _getScheduleData() {
    const raw = (this._state && this._state.access_schedule) || {};
    return {
      config: raw.config || {
        enabled: true,
        schedule_enabled: false,
        schedule_source: "weekly",
        ha_schedule_entity: "",
        lockdown_scope: "all",
        closing_policy: "finish_current_game",
        closing_warning_minutes: 5,
        grace_max_minutes: 15,
        daily_limit_minutes: 0,
        bonus_step_minutes: 15,
        custom_closed_message: "",
        weekly: {
          mon: { enabled: true, windows: [{ start: "16:00", end: "19:00" }] },
          tue: { enabled: true, windows: [{ start: "16:00", end: "19:00" }] },
          wed: { enabled: true, windows: [{ start: "16:00", end: "19:00" }] },
          thu: { enabled: true, windows: [{ start: "16:00", end: "19:00" }] },
          fri: { enabled: true, windows: [{ start: "15:00", end: "21:00" }] },
          sat: { enabled: true, windows: [{ start: "10:00", end: "21:00" }] },
          sun: { enabled: true, windows: [{ start: "10:00", end: "20:00" }] },
        },
      },
      runtime: raw.runtime || { playtime_seconds: 0, bonus_minutes_today: 0, games_played_today: 0, override_mode: "none" },
      availability: raw.availability || { open: true, state_detail: "open", reason: "open", daily_minutes_used: 0, daily_limit_minutes: 0 },
      ha_schedules: Array.isArray(raw.ha_schedules) ? raw.ha_schedules : [],
    };
  }

  _getOrInitScheduleDraft() {
    if (!this._scheduleDraft) {
      this._scheduleDraft = JSON.parse(JSON.stringify(this._getScheduleData().config));
    }
    return this._scheduleDraft;
  }

  _markScheduleDirty() {
    this._scheduleDirty = true;
    this._syncDirtyUI();
  }

  _discardScheduleChanges() {
    this._scheduleDraft = JSON.parse(JSON.stringify(this._getScheduleData().config));
    this._scheduleDirty = false;
    this._syncDirtyUI();
    this._renderScheduleSection(true);
    this._setBanner("Discarded unsaved Access & Schedule changes.", false);
  }

  async _saveScheduleConfig(btnEl = null) {
    const draft = this._getOrInitScheduleDraft();
    if (!draft || this._savingSchedule) return;
    this._savingSchedule = true;
    const origLabel = btnEl ? btnEl.textContent : "";
    if (btnEl) {
      btnEl.disabled = true;
      btnEl.textContent = "Saving…";
    }
    try {
      const resp = await this._hass.fetchWithAuth("/quizrooms/api/admin/schedule", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ config: JSON.parse(JSON.stringify(draft)) }),
      });
      const body = await resp.json().catch(() => ({}));
      if (!resp.ok) {
        this._setBanner(body.message || "Failed to save schedule settings", true);
      } else {
        this._scheduleDirty = false;
        if (body.config) this._scheduleDraft = JSON.parse(JSON.stringify(body.config));
        this._syncDirtyUI();
        this._setBanner(body.message || "Access & schedule settings saved.", false);
      }
      await this._fetchState({ forceSchedule: true, fromSave: true });
    } catch (err) {
      this._setBanner("Failed to save schedule: " + err.message, true);
    } finally {
      this._savingSchedule = false;
      if (btnEl && btnEl.isConnected) {
        btnEl.disabled = false;
        btnEl.textContent = origLabel || "Save Schedule Settings";
      }
    }
  }

  async _scheduleOverrideAction(payload, btnEl = null) {
    const origLabel = btnEl ? btnEl.textContent : "";
    if (btnEl) {
      btnEl.disabled = true;
      btnEl.textContent = "Updating…";
    }
    try {
      const resp = await this._hass.fetchWithAuth("/quizrooms/api/admin/schedule/override", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      const body = await resp.json().catch(() => ({}));
      if (!resp.ok) {
        this._setBanner(body.message || "Access override failed", true);
      } else {
        if (body.config && !this._scheduleDirty) {
          this._scheduleDraft = JSON.parse(JSON.stringify(body.config));
        } else if (body.config && typeof body.config.enabled === "boolean" && this._scheduleDraft) {
          this._scheduleDraft.enabled = body.config.enabled;
        }
        this._setBanner(body.message || "Access status updated.", false);
      }
      await this._fetchState({ forceSchedule: true, forceLive: true });
    } catch (err) {
      this._setBanner("Access action failed: " + err.message, true);
    } finally {
      if (btnEl && btnEl.isConnected) {
        btnEl.disabled = false;
        btnEl.textContent = origLabel;
      }
    }
  }

  _markStageDirty() {
    this._stageDirty = true;
    this._syncDirtyUI();
  }

  _discardStageChanges() {
    const stage = this._getStageData();
    this._stageDraft = JSON.parse(JSON.stringify(stage.config));
    this._stageDirty = false;
    this._syncDirtyUI();
    this._renderStageSection(true);
    this._setBanner("Discarded unsaved Stage Effects changes.", false);
  }

  async _saveStageConfig(btnEl = null) {
    const draft = this._getOrInitStageDraft();
    if (!draft || this._savingStage) return;
    this._savingStage = true;
    const origLabel = btnEl ? btnEl.textContent : "";
    if (btnEl) {
      btnEl.disabled = true;
      btnEl.textContent = "Saving…";
    }
    try {
      const payloadDraft = JSON.parse(JSON.stringify(draft));
      const resp = await this._hass.fetchWithAuth("/quizrooms/api/admin/stage", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ action: "save", config: payloadDraft }),
      });
      const body = await resp.json().catch(() => ({}));
      if (!resp.ok) {
        this._setBanner(body.message || "Failed to save stage effects settings", true);
      } else {
        this._stageDirty = false;
        if (body.config) this._stageDraft = JSON.parse(JSON.stringify(body.config));
        this._syncDirtyUI();
        this._setBanner(body.message || "Smart-Home Stage Effects settings saved.", false);
      }
      await this._fetchState({ forceStage: true, fromSave: true });
    } catch (err) {
      this._setBanner("Failed to save stage settings: " + err.message, true);
    } finally {
      this._savingStage = false;
      if (btnEl && btnEl.isConnected) {
        btnEl.disabled = false;
        btnEl.textContent = origLabel || "Save Stage Settings";
      }
    }
  }

  async _setStageRoom(roomCode = null, btnEl = null) {
    const origLabel = btnEl ? btnEl.textContent : "";
    if (btnEl) {
      btnEl.disabled = true;
      btnEl.textContent = roomCode ? "Arming…" : "Disarming…";
    }
    try {
      const resp = await this._hass.fetchWithAuth("/quizrooms/api/admin/stage", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ action: "set_room", room_code: roomCode || null }),
      });
      const body = await resp.json().catch(() => ({}));
      if (!resp.ok) {
        this._setBanner(body.message || "Failed to update Stage Room", true);
      } else {
        this._setBanner(
          body.message || (roomCode ? `Stage Effects armed on room ${roomCode}.` : "Stage Effects disarmed."),
          false
        );
      }
      await this._fetchState({ forceLive: true });
    } catch (err) {
      this._setBanner("Failed to update Stage Room: " + err.message, true);
    } finally {
      if (btnEl && btnEl.isConnected) {
        btnEl.disabled = false;
        btnEl.textContent = origLabel;
      }
    }
  }

  async _testStageEffect(effect, btnEl = null) {
    if (!effect) return;
    const origLabel = btnEl ? btnEl.textContent : "";
    if (btnEl) {
      btnEl.disabled = true;
      btnEl.textContent = "Running…";
    }
    try {
      const payload = { action: "test", effect };
      if (this._stageDraft) payload.config = this._stageDraft;
      const resp = await this._hass.fetchWithAuth("/quizrooms/api/admin/stage", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      const body = await resp.json().catch(() => ({}));
      if (!resp.ok) {
        this._setBanner(body.message || `Stage test '${effect}' failed`, true);
      } else {
        this._stageDirty = false;
        if (body.config) this._stageDraft = JSON.parse(JSON.stringify(body.config));
        this._syncDirtyUI();
        this._setBanner(body.message || `Triggered stage effect: ${effect}`, false);
      }
    } catch (err) {
      this._setBanner("Stage test failed: " + err.message, true);
    } finally {
      if (btnEl) {
        btnEl.disabled = false;
        btnEl.textContent = origLabel;
      }
    }
  }

  async _roomAction(code, action) {
    try {
      const resp = await this._hass.fetchWithAuth(`/quizrooms/api/admin/rooms/${encodeURIComponent(code)}/action`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ action }),
      });
      if (!resp.ok) {
        const body = await resp.json().catch(() => ({}));
        this._setBanner(body.message || `Action '${action}' failed`, true);
      } else {
        this._setBanner(`Room ${code}: ${action} applied.`, false);
      }
      await this._fetchState();
    } catch (err) {
      this._setBanner(String(err), true);
    }
  }

  async _setTVMode(mode, roomCode = null, theme = null) {
    try {
      const payload = { mode };
      if (roomCode) payload.room_code = roomCode;
      if (theme) payload.theme = theme;
      const resp = await this._hass.fetchWithAuth("/quizrooms/api/admin/tv", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      if (!resp.ok) {
        const body = await resp.json().catch(() => ({}));
        this._setBanner(body.message || "Failed to update TV mode", true);
      } else {
        this._setBanner(`TV mode set to ${mode}${roomCode ? ` (${roomCode})` : ""}.`, false);
      }
      await this._fetchState();
    } catch (err) {
      this._setBanner(String(err), true);
    }
  }

  async _openOnTV(entityId, btnEl = null) {
    if (!entityId) return;
    if (btnEl) {
      btnEl.disabled = true;
      btnEl.textContent = "Opening…";
    }
    try {
      const resp = await this._hass.fetchWithAuth("/quizrooms/api/admin/tv/open", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ entity_id: entityId }),
      });
      const body = await resp.json().catch(() => ({}));
      if (!resp.ok) {
        this._setBanner(body.message || `Failed to open TV dashboard on ${entityId}`, true);
      } else {
        this._setBanner(body.message || `Opened TV dashboard on ${entityId}.`, false);
      }
      await this._fetchState();
    } catch (err) {
      this._setBanner("Failed to open on TV: " + err.message, true);
      if (btnEl) {
        btnEl.disabled = false;
        btnEl.textContent = "Open Dashboard";
      }
    }
  }

  async _setMaxRooms(val) {
    try {
      await this._hass.callService("number", "set_value", {
        entity_id: "number.quizrooms_max_rooms",
        value: Number(val),
      });
      this._setBanner(`Max rooms updated to ${val}.`, false);
      await this._fetchState();
    } catch (err) {
      this._setBanner("Failed to update max rooms: " + err.message, true);
    }
  }

  async _reloadPacks() {
    try {
      await this._hass.callService("button", "press", {
        entity_id: "button.quizrooms_reload_packs",
      });
      this._packPreviewCache = {};
      this._setBanner("Trivia packs reloaded from disk.", false);
      await this._fetchState({ forcePacks: true });
    } catch (err) {
      this._setBanner("Reload failed: " + err.message, true);
    }
  }

  async _deletePack(packId) {
    if (!confirm(`Delete custom pack "${packId}"? Active games using it will keep their snapshot.`)) return;
    try {
      const resp = await this._hass.fetchWithAuth(`/quizrooms/api/admin/packs/${encodeURIComponent(packId)}`, {
        method: "DELETE",
      });
      const body = await resp.json().catch(() => ({}));
      if (!resp.ok) {
        this._setBanner(body.message || "Delete failed", true);
      } else {
        delete this._packPreviewCache[packId];
        if (this._expandedPackId === packId) this._expandedPackId = null;
        this._setBanner(`Deleted pack "${packId}".`, false);
      }
      await this._fetchState({ forcePacks: true });
    } catch (err) {
      this._setBanner(String(err), true);
    }
  }

  async _togglePackPreview(packId) {
    if (!packId) return;
    if (this._expandedPackId === packId) {
      this._expandedPackId = null;
      this._renderInstalledPacksList();
      return;
    }
    this._expandedPackId = packId;
    if (!this._packPreviewCache[packId]) {
      this._loadingPreviewId = packId;
      this._renderInstalledPacksList();
      try {
        const resp = await this._hass.fetchWithAuth(
          `/quizrooms/api/admin/packs/${encodeURIComponent(packId)}/preview`
        );
        const body = await resp.json().catch(() => ({}));
        if (!resp.ok) {
          this._packPreviewCache[packId] = { error: body.message || "Failed to load preview." };
        } else {
          this._packPreviewCache[packId] = body;
        }
      } catch (err) {
        this._packPreviewCache[packId] = { error: String(err) };
      } finally {
        if (this._loadingPreviewId === packId) this._loadingPreviewId = null;
      }
    }
    this._renderInstalledPacksList();
  }

  _openQrModal(roomCode) {
    this._qrRoomCode = roomCode;
    this._renderQrModal();
  }

  _closeQrModal() {
    this._qrRoomCode = null;
    this._renderQrModal();
  }

  _renderQrModal() {
    const mount = this.shadowRoot && this.shadowRoot.getElementById("admin-qr-modal-mount");
    if (!mount) return;
    if (!this._qrRoomCode || !this._state) {
      mount.innerHTML = "";
      return;
    }
    const room = (this._state.rooms || []).find((r) => r.code === this._qrRoomCode);
    if (!room) {
      this._qrRoomCode = null;
      mount.innerHTML = "";
      return;
    }
    const rawBase = (this._state.lan_base_url || window.location.origin).replace(/\/$/, "");
    const base = /^https?:\/\//i.test(rawBase) ? rawBase : window.location.origin;
    const joinUrl = `${base}/quizrooms/play?code=${encodeURIComponent(room.code)}`;
    const qrSvg =
      window.QuizRoomsQR && typeof window.QuizRoomsQR.toSVG === "function"
        ? window.QuizRoomsQR.toSVG(joinUrl)
        : "";

    mount.innerHTML = `
      <div class="qr-backdrop" id="qr-modal-backdrop" role="dialog" aria-modal="true" aria-label="Room Join QR Code">
        <div class="qr-dialog">
          <div class="row" style="margin-bottom:10px;">
            <div>
              <span class="badge" style="font-family:monospace;font-size:0.9rem;color:var(--accent);">${this._esc(room.code)}</span>
              <strong style="margin-inline-start:8px;font-size:1.05rem;" dir="auto">${this._esc(room.name)}</strong>
            </div>
            <button type="button" class="btn" id="qr-modal-close">Close</button>
          </div>
          <div class="qr-frame-center">
            <div class="qr-white-frame">${qrSvg || `<span style="color:#141926;font-weight:700;">QR unavailable</span>`}</div>
          </div>
          <p class="sub" style="text-align:center;margin-top:10px;word-break:break-all;">
            <code>${this._esc(joinUrl)}</code>
          </p>
          <div class="row" style="margin-top:12px;justify-content:center;">
            <button type="button" class="btn btn-primary" id="qr-copy-link-btn">Copy Join Link</button>
            <a class="btn" href="${this._esc(joinUrl)}" target="_blank" rel="noopener">Open in New Tab ↗</a>
          </div>
        </div>
      </div>
    `;

    const backdrop = mount.querySelector("#qr-modal-backdrop");
    const closeBtn = mount.querySelector("#qr-modal-close");
    const copyBtn = mount.querySelector("#qr-copy-link-btn");
    if (closeBtn) closeBtn.addEventListener("click", () => this._closeQrModal());
    if (backdrop) {
      backdrop.addEventListener("click", (e) => {
        if (e.target === backdrop) this._closeQrModal();
      });
    }
    if (copyBtn) {
      copyBtn.addEventListener("click", async () => {
        try {
          if (navigator.clipboard && navigator.clipboard.writeText) {
            await navigator.clipboard.writeText(joinUrl);
            this._setBanner(`Copied join link for room ${room.code}.`, false);
          } else {
            this._setBanner(joinUrl, false);
          }
        } catch (_) {
          this._setBanner(joinUrl, false);
        }
      });
    }
  }

  async _downloadTemplate() {
    try {
      const resp = await this._hass.fetchWithAuth("/quizrooms/api/admin/packs/template");
      if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
      const blob = await resp.blob();
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = "quizrooms-sample-pack.json";
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(url);
    } catch (err) {
      this._setBanner("Template download failed: " + err.message, true);
    }
  }

  async _uploadPack(file, overwrite = false) {
    if (!file) return;
    this._pendingFile = file;
    this._uploadStatus = { ok: null, message: `Uploading ${file.name}…`, details: [] };
    this._renderUploadStatus();

    try {
      const fd = new FormData();
      fd.append("overwrite", overwrite ? "true" : "false");
      fd.append("file", file, file.name);
      const resp = await this._hass.fetchWithAuth(
        `/quizrooms/api/admin/packs/import?overwrite=${overwrite ? "true" : "false"}`,
        { method: "POST", body: fd }
      );
      const body = await resp.json().catch(() => ({}));
      if (!resp.ok) {
        this._uploadStatus = {
          ok: false,
          code: body.error,
          message: body.message || "Import validation failed.",
          details: body.details || [],
        };
      } else {
        this._pendingFile = null;
        this._packPreviewCache = {};
        this._uploadStatus = {
          ok: true,
          message: `Imported "${body.pack.title}" (${body.pack.question_count} questions) and registered live!`,
          details: [],
        };
        await this._fetchState({ forcePacks: true });
      }
    } catch (err) {
      this._uploadStatus = { ok: false, message: String(err), details: [] };
    }
    this._renderUploadStatus();
  }

  _setBanner(text, isError) {
    const el = this.shadowRoot && this.shadowRoot.getElementById("admin-banner");
    if (!el) return;
    el.textContent = text;
    el.className = "banner " + (isError ? "error" : "success");
    el.style.display = "block";
    clearTimeout(this._bannerTimer);
    this._bannerTimer = setTimeout(() => { el.style.display = "none"; }, 4500);
  }

  _esc(s) {
    return String(s == null ? "" : s)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  _renderShell() {
    this.shadowRoot.innerHTML = `
      <style>
        :host { display: block; min-height: 100vh; font-family: system-ui, -apple-system, sans-serif; }
        #panel-root {
          --bg: #f7f5f0; --card: #ffffff; --card2: #f0ece3; --text: #141926; --muted: #556076;
          --border: rgba(20,25,38,0.12); --accent: #4338ca; --accent-ink: #ffffff;
          --ok: #059669; --warn: #d97706; --err: #e11d48;
          min-height: 100vh; padding: 22px; background: var(--bg); color: var(--text); box-sizing: border-box;
        }
        #panel-root[data-theme="dark"] {
          --bg: #121214; --card: #1c1c1f; --card2: #26262a; --text: #f4f4f5; --muted: #a1a1aa;
          --border: rgba(255,255,255,0.12); --accent: #2dd4bf; --accent-ink: #0f1212;
          --ok: #34d399; --warn: #fbbf24; --err: #fb7185;
        }
        .wrap { max-width: 1120px; margin-inline: auto; }
        .header { display: flex; align-items: center; justify-content: space-between; flex-wrap: wrap; gap: 12px; margin-bottom: 20px; }
        .title-row { display: flex; align-items: center; gap: 12px; }
        .logo { width: 44px; height: 44px; display: block; flex: none; filter: drop-shadow(0 4px 10px rgba(0,0,0,0.28)); }
        h1 { margin: 0; font-size: 1.45rem; }
        h2 { margin: 0 0 12px; font-size: 1.1rem; }
        .sub { margin: 0; font-size: 0.85rem; color: var(--muted); }
        .theme-pill { display: inline-flex; padding: 3px; border-radius: 999px; background: var(--card2); border: 1px solid var(--border); gap: 2px; }
        .theme-pill button { border: none; background: transparent; color: var(--muted); font-weight: 700; font-size: 0.78rem; padding: 6px 12px; border-radius: 999px; cursor: pointer; }
        .theme-pill button[aria-pressed="true"] { background: var(--accent); color: var(--accent-ink); }
        .grid-kpi { display: grid; grid-template-columns: repeat(auto-fit, minmax(190px, 1fr)); gap: 12px; margin-bottom: 18px; }
        .card { background: var(--card); border: 1px solid var(--border); border-radius: 16px; padding: 18px; margin-bottom: 16px; }
        .kpi-val { font-size: 1.8rem; font-weight: 800; color: var(--accent); }
        .kpi-lbl { font-size: 0.82rem; color: var(--muted); font-weight: 600; }
        .row { display: flex; align-items: center; justify-content: space-between; gap: 10px; flex-wrap: wrap; }
        .btn { display: inline-flex; align-items: center; gap: 6px; padding: 8px 14px; border-radius: 10px; border: 1px solid var(--border); background: var(--card2); color: var(--text); font-weight: 700; font-size: 0.85rem; cursor: pointer; text-decoration: none; }
        .btn-primary { background: var(--accent); color: var(--accent-ink); border-color: transparent; }
        .btn-danger { color: var(--err); border-color: var(--err); background: transparent; }
        .btn:hover { filter: brightness(1.06); }
        .list { display: grid; gap: 10px; }
        .item { padding: 12px 14px; border-radius: 12px; background: var(--card2); border: 1px solid var(--border); display: flex; align-items: center; justify-content: space-between; flex-wrap: wrap; gap: 10px; }
        .badge { display: inline-block; padding: 3px 9px; border-radius: 999px; font-size: 0.75rem; font-weight: 700; background: var(--card); border: 1px solid var(--border); color: var(--muted); }
        .badge-ok { color: var(--ok); border-color: var(--ok); }
        .badge-warn { color: var(--warn); border-color: var(--warn); }
        .dropzone { border: 2px dashed var(--border); border-radius: 14px; padding: 26px 16px; text-align: center; cursor: pointer; background: var(--card2); transition: border-color 0.15s; }
        .dropzone.drag { border-color: var(--accent); }
        .banner { display: none; padding: 12px 16px; border-radius: 12px; margin-bottom: 14px; font-weight: 700; font-size: 0.9rem; }
        .banner.success { background: rgba(5,150,105,0.14); color: var(--ok); border: 1px solid var(--ok); }
        .banner.error { background: rgba(225,29,72,0.14); color: var(--err); border: 1px solid var(--err); }
        .input { padding: 8px 10px; border-radius: 10px; border: 1px solid var(--border); background: var(--card2); color: var(--text); font-weight: 700; }
        pre { background: var(--card2); padding: 12px; border-radius: 10px; overflow-x: auto; font-size: 0.8rem; border: 1px solid var(--border); }
        .upload-box { margin-top: 12px; padding: 12px; border-radius: 12px; border: 1px solid var(--border); background: var(--card2); }
        .upload-box.err { border-color: var(--err); color: var(--err); }
        .upload-box.ok { border-color: var(--ok); color: var(--ok); }
        .player-pills { display: flex; flex-wrap: wrap; gap: 6px; margin-top: 8px; }
        .player-pill { display: inline-flex; align-items: center; gap: 6px; padding: 3px 9px 3px 4px; border-radius: 999px; background: var(--card); border: 1px solid var(--border); font-size: 0.78rem; font-weight: 700; }
        .player-pill img { width: 22px; height: 22px; border-radius: 50%; object-fit: cover; display: block; }
        .pack-thumb { width: 40px; height: 40px; border-radius: 10px; object-fit: cover; flex: none; border: 1px solid var(--border); background: var(--card); display: block; }
        .stage-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(290px, 1fr)); gap: 14px; margin-top: 12px; }
        .stage-box { padding: 14px; border-radius: 12px; background: var(--card2); border: 1px solid var(--border); display: flex; flex-direction: column; gap: 10px; }
        .stage-lock { padding: 14px; border-radius: 12px; border: 1px solid var(--warn); background: rgba(217,119,6,0.12); color: var(--text); font-size: 0.88rem; line-height: 1.5; }
        .light-filter-row { display: flex; gap: 6px; align-items: center; }
        .light-filter-input { flex: 1; padding: 7px 10px; border-radius: 10px; border: 1px solid var(--border); background: var(--card); color: var(--text); font-size: 0.82rem; font-weight: 600; }
        .light-selected-summary { display: flex; flex-wrap: wrap; align-items: center; gap: 6px; padding: 8px 10px; border-radius: 10px; background: var(--card); border: 1px solid var(--accent); }
        .light-selected-summary.hidden { display: none; }
        .light-selected-chip { display: inline-flex; align-items: center; gap: 5px; max-width: 100%; padding: 3px 8px 3px 9px; border-radius: 999px; background: rgba(45,212,191,0.16); border: 1px solid var(--accent); color: var(--text); font-size: 0.76rem; font-weight: 700; line-height: 1.2; }
        .light-selected-chip-title { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; max-width: 190px; }
        .light-selected-chip-remove { appearance: none; border: none; background: transparent; color: var(--muted); font-size: 0.94rem; font-weight: 900; line-height: 1; padding: 0 2px; cursor: pointer; }
        .light-selected-chip-remove:hover { color: var(--err); }
        .light-clear-btn { margin-inline-start: auto; appearance: none; border: none; background: transparent; color: var(--muted); font-family: inherit; font-size: 0.74rem; font-weight: 800; cursor: pointer; padding: 3px 6px; border-radius: 6px; }
        .light-clear-btn:hover { color: var(--err); background: rgba(244,63,94,0.12); }
        .chip-list { display: flex; flex-wrap: wrap; gap: 6px; max-height: 210px; overflow-y: auto; padding: 4px 2px; overscroll-behavior: contain; }
        .light-chip { display: inline-flex; align-items: center; gap: 6px; padding: 5px 10px; border-radius: 999px; border: 1px solid var(--border); background: var(--card); font-size: 0.78rem; font-weight: 700; cursor: pointer; user-select: none; transition: border-color 0.12s, background 0.12s; }
        .light-chip.selected { border-color: var(--accent); background: rgba(45,212,191,0.16); box-shadow: inset 0 0 0 1px rgba(45,212,191,0.22); }
        .field-lbl { display: flex; flex-direction: column; gap: 4px; font-size: 0.8rem; font-weight: 700; color: var(--muted); }
        .check-lbl { display: inline-flex; align-items: center; gap: 8px; font-size: 0.84rem; font-weight: 700; cursor: pointer; }
        .vol-card { padding: 10px 12px; border-radius: 10px; background: var(--card); border: 1px solid var(--border); display: flex; flex-direction: column; gap: 9px; }
        .vol-head { display: flex; align-items: center; justify-content: space-between; gap: 8px; flex-wrap: wrap; }
        .vol-val-pill { font-family: monospace; font-size: 0.82rem; font-weight: 800; padding: 2px 9px; border-radius: 999px; background: var(--card2); border: 1px solid var(--border); color: var(--muted); }
        .vol-val-pill.active { color: var(--accent); border-color: var(--accent); background: rgba(45,212,191,0.12); }
        .vol-slider-wrap { display: flex; align-items: center; gap: 10px; }
        .vol-slider { -webkit-appearance: none; appearance: none; flex: 1; height: 7px; border-radius: 999px; background: var(--border); outline: none; cursor: pointer; }
        .vol-slider::-webkit-slider-thumb { -webkit-appearance: none; appearance: none; width: 18px; height: 18px; border-radius: 50%; background: var(--accent); border: 2px solid var(--card); box-shadow: 0 2px 6px rgba(0,0,0,0.3); cursor: pointer; }
        .vol-slider::-moz-range-thumb { width: 18px; height: 18px; border-radius: 50%; background: var(--accent); border: 2px solid var(--card); box-shadow: 0 2px 6px rgba(0,0,0,0.3); cursor: pointer; }
        .vol-presets { display: flex; gap: 5px; flex-wrap: wrap; }
        .vol-preset-btn { padding: 3px 9px; border-radius: 999px; border: 1px solid var(--border); background: var(--card2); color: var(--text); font-size: 0.72rem; font-weight: 700; cursor: pointer; }
        .vol-preset-btn.active { background: var(--accent); color: var(--accent-ink); border-color: transparent; }
        .hidden { display: none !important; }
        .version-badge { display: inline-flex; align-items: center; padding: 2px 9px; border-radius: 999px; font-family: ui-monospace, SFMono-Regular, monospace; font-size: 0.74rem; font-weight: 800; color: var(--accent); background: rgba(45,212,191,0.12); border: 1px solid var(--accent); vertical-align: middle; letter-spacing: 0.02em; }
        .tabs-bar { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 6px; padding: 5px; border-radius: 14px; background: var(--card2); border: 1px solid var(--border); margin-bottom: 16px; box-shadow: inset 0 1px 2px rgba(0,0,0,0.06); }
        .master-access-btn { display: inline-flex; align-items: center; gap: 7px; padding: 8px 13px; border-radius: 999px; font-weight: 800; font-size: 0.82rem; border: 1px solid var(--border); background: var(--card); color: var(--text); cursor: pointer; }
        .master-access-btn.is-open { border-color: var(--ok); background: rgba(5,150,105,0.14); color: var(--ok); }
        .master-access-btn.is-warn { border-color: var(--warn); background: rgba(217,119,6,0.16); color: var(--warn); }
        .master-access-btn.is-closed { border-color: var(--err); background: rgba(225,29,72,0.16); color: var(--err); }
        .sched-meter-track { height: 10px; border-radius: 999px; background: var(--border); overflow: hidden; margin-top: 6px; }
        .sched-meter-fill { height: 100%; border-radius: 999px; background: var(--accent); transition: width 0.2s ease; }
        .sched-meter-fill.warn { background: var(--warn); }
        .sched-meter-fill.full { background: var(--err); }
        .week-grid { display: flex; flex-direction: column; gap: 8px; margin-top: 10px; }
        .week-row { display: flex; align-items: flex-start; justify-content: space-between; gap: 10px; flex-wrap: wrap; padding: 10px 12px; border-radius: 12px; background: var(--card); border: 1px solid var(--border); }
        .week-row.disabled { opacity: 0.62; }
        .week-day-toggle { min-width: 112px; display: inline-flex; align-items: center; gap: 8px; font-weight: 800; font-size: 0.88rem; cursor: pointer; padding-top: 5px; }
        .week-windows { display: flex; flex-direction: column; gap: 6px; flex: 1 1 260px; }
        .win-row { display: inline-flex; align-items: center; gap: 6px; flex-wrap: wrap; }
        .time-inp { padding: 5px 8px; border-radius: 8px; border: 1px solid var(--border); background: var(--card2); color: var(--text); font-family: ui-monospace, monospace; font-weight: 700; font-size: 0.84rem; }
        .tab-btn { display: inline-flex; align-items: center; justify-content: center; gap: 7px; min-width: 0; padding: 10px 12px; border-radius: 10px; border: 1px solid transparent; background: transparent; color: var(--text); opacity: 0.78; font-weight: 800; font-size: 0.88rem; cursor: pointer; transition: background 0.14s, color 0.14s, opacity 0.14s, box-shadow 0.14s; white-space: nowrap; touch-action: manipulation; }
        .tab-btn:hover { background: var(--card); opacity: 1; border-color: var(--border); }
        .tab-btn.active { background: var(--accent); color: var(--accent-ink); opacity: 1; border-color: transparent; box-shadow: 0 3px 10px rgba(0,0,0,0.18); }
        .tab-label-short { display: none; }
        .tab-count { display: inline-flex; align-items: center; justify-content: center; min-width: 22px; height: 20px; padding: 0 6px; border-radius: 999px; font-size: 0.72rem; font-weight: 800; background: var(--card); color: var(--text); border: 1px solid var(--border); flex: none; }
        .tab-btn.active .tab-count { background: rgba(0,0,0,0.22); color: var(--accent-ink); border-color: transparent; }
        .tab-dirty-dot { width: 8px; height: 8px; border-radius: 50%; background: var(--warn); display: inline-block; flex: none; box-shadow: 0 0 0 2px rgba(251,191,36,0.35); }
        @keyframes qrDirtyPulse {
          0%, 100% { box-shadow: 0 0 0 0 rgba(251, 191, 36, 0.55); }
          50% { box-shadow: 0 0 0 7px rgba(251, 191, 36, 0); }
        }
        .btn-dirty-pulse { animation: qrDirtyPulse 1.5s infinite; outline: 2px solid var(--warn); outline-offset: 1px; }
        .qr-backdrop { position: fixed; inset: 0; background: rgba(0,0,0,0.62); display: flex; align-items: center; justify-content: center; padding: 18px; z-index: 9999; }
        .qr-dialog { width: 100%; max-width: 380px; background: var(--card); color: var(--text); border: 1px solid var(--border); border-radius: 18px; padding: 18px; box-shadow: 0 20px 50px rgba(0,0,0,0.45); }
        .qr-frame-center { display: flex; justify-content: center; margin-top: 8px; }
        .qr-white-frame { background: #ffffff; padding: 12px; border-radius: 14px; border: 1px solid rgba(20,25,38,0.14); display: inline-flex; box-shadow: 0 4px 14px rgba(0,0,0,0.12); }
        .qr-white-frame svg { width: 210px; height: 210px; display: block; }
        .pack-toolbar { display: flex; align-items: center; justify-content: space-between; gap: 12px; flex-wrap: wrap; margin-bottom: 14px; }
        .pack-toolbar-controls { display: flex; gap: 8px; flex-wrap: wrap; align-items: center; flex: 1 1 320px; justify-content: flex-end; min-width: 0; }
        .pack-toolbar-search { flex: 1 1 200px; max-width: 280px; min-width: 0; }
        .filter-pills { display: inline-flex; padding: 3px; border-radius: 10px; background: var(--card2); border: 1px solid var(--border); gap: 3px; flex: none; }
        .filter-pill { border: none; background: transparent; color: var(--muted); font-weight: 700; font-size: 0.78rem; padding: 6px 11px; border-radius: 8px; cursor: pointer; white-space: nowrap; }
        .filter-pill:hover { color: var(--text); }
        .filter-pill.active { background: var(--accent); color: var(--accent-ink); }
        .packs-grid { display: grid; grid-template-columns: 1fr; gap: 12px; }
        @media (min-width: 820px) {
          .packs-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); align-items: stretch; }
        }
        .pack-card { padding: 14px; border-radius: 14px; background: var(--card2); border: 1px solid var(--border); display: flex; flex-direction: column; gap: 10px; transition: border-color 0.15s, box-shadow 0.15s; min-width: 0; height: 100%; box-sizing: border-box; }
        .pack-card:hover { border-color: var(--accent); box-shadow: 0 4px 14px rgba(0,0,0,0.12); }
        .pack-card.expanded { grid-column: 1 / -1; height: auto; border-color: var(--accent); }
        .pack-card-head { display: flex; align-items: flex-start; gap: 12px; min-width: 0; flex: 1; }
        .pack-thumb-lg { width: 52px; height: 52px; border-radius: 12px; object-fit: cover; flex: none; border: 1px solid var(--border); background: var(--card); display: block; }
        .pack-card-info { flex: 1; min-width: 0; display: flex; flex-direction: column; gap: 6px; }
        .pack-card-title-row { display: flex; align-items: center; gap: 6px; min-width: 0; }
        .pack-card-title { font-size: 0.96rem; font-weight: 800; line-height: 1.25; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; flex: 1 1 auto; min-width: 0; }
        .pack-card.expanded .pack-card-title { white-space: normal; overflow: visible; }
        .pack-card-badges { display: flex; align-items: center; gap: 5px; flex-wrap: nowrap; overflow: hidden; min-height: 22px; }
        .pack-card.expanded .pack-card-badges { flex-wrap: wrap; overflow: visible; }
        .pack-card-meta { display: flex; align-items: center; gap: 5px; flex-wrap: nowrap; overflow: hidden; min-height: 22px; }
        .pack-card.expanded .pack-card-meta { flex-wrap: wrap; overflow: visible; }
        .pack-badge-trunc { max-width: 148px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; vertical-align: middle; }
        .pack-card.expanded .pack-badge-trunc { max-width: none; }
        .pack-card-foot { display: flex; align-items: center; justify-content: space-between; gap: 8px; flex-wrap: wrap; padding-top: 10px; border-top: 1px solid var(--border); margin-top: auto; }
        .pack-preview-drawer { padding: 12px; border-radius: 10px; background: var(--card); border: 1px solid var(--border); display: flex; flex-direction: column; gap: 8px; }
        .preview-q-item { padding: 9px 11px; border-radius: 8px; background: var(--card2); border: 1px solid var(--border); display: flex; flex-direction: column; gap: 4px; font-size: 0.84rem; }
        .preview-thumb { width: 54px; height: 40px; object-fit: contain; border-radius: 6px; background: var(--card); border: 1px solid var(--border); flex: none; }
        .diff-pill { display: inline-block; padding: 2px 7px; border-radius: 999px; font-size: 0.7rem; font-weight: 800; }
        .diff-easy { background: rgba(5,150,105,0.14); color: var(--ok); }
        .diff-medium { background: rgba(217,119,6,0.16); color: var(--warn); }
        .diff-hard { background: rgba(225,29,72,0.15); color: var(--err); }
        .badge-age { background: rgba(217,119,6,0.16); color: var(--warn); border-color: rgba(217,119,6,0.45); flex: none; }
        .badge-cat { background: var(--card); color: var(--muted); border-color: var(--border); }
        .pack-desc { font-size: 0.8rem; color: var(--muted); line-height: 1.35; height: 2.7em; display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden; }
        .pack-card.expanded .pack-desc { height: auto; -webkit-line-clamp: unset; overflow: visible; }
        .pack-age-filter-row { display: flex; align-items: center; gap: 6px; flex-wrap: wrap; margin-bottom: 12px; }
        .pack-age-pill { padding: 4px 10px; border-radius: 999px; border: 1px solid rgba(217,119,6,0.45); background: var(--card2); color: var(--text); font-size: 0.75rem; font-weight: 800; cursor: pointer; }
        .pack-age-pill.active { background: var(--warn); color: #161002; border-color: transparent; }
        @media (max-width: 680px) {
          #panel-root { padding: 14px; }
          .tabs-bar { gap: 4px; padding: 4px; }
          .tab-btn { padding: 9px 6px; font-size: 0.78rem; gap: 5px; }
          .tab-label-full { display: none; }
          .tab-label-short { display: inline; }
          .tab-count { min-width: 18px; height: 18px; padding: 0 5px; font-size: 0.68rem; }
          .pack-toolbar { flex-direction: column; align-items: stretch; gap: 10px; }
          .pack-toolbar-controls { flex: none; flex-direction: column; align-items: stretch; justify-content: flex-start; gap: 8px; }
          .pack-toolbar-search { max-width: none; width: 100%; box-sizing: border-box; flex: none; }
          .filter-pills { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); width: 100%; box-sizing: border-box; }
          .filter-pill { text-align: center; padding: 7px 6px; font-size: 0.74rem; }
        }
      </style>
      <div id="panel-root" data-theme="light">
        <div class="wrap">
          <div class="header">
            <div class="title-row">
              <svg class="logo" xmlns="http://www.w3.org/2000/svg" viewBox="0 0 128 128" width="44" height="44" role="img" aria-label="QuizRooms Logo">
                <defs>
                  <linearGradient id="qr-admin-bg" x1="0%" y1="0%" x2="100%" y2="100%"><stop offset="0%" stop-color="#242428"/><stop offset="100%" stop-color="#141417"/></linearGradient>
                  <linearGradient id="qr-admin-ring" x1="0%" y1="0%" x2="100%" y2="100%"><stop offset="0%" stop-color="#2DD4BF"/><stop offset="55%" stop-color="#34D399"/><stop offset="100%" stop-color="#FBBF24"/></linearGradient>
                  <linearGradient id="qr-admin-spark" x1="0%" y1="0%" x2="100%" y2="100%"><stop offset="0%" stop-color="#FDE68A"/><stop offset="100%" stop-color="#F59E0B"/></linearGradient>
                </defs>
                <rect x="6" y="6" width="116" height="116" rx="28" fill="url(#qr-admin-bg)" stroke="url(#qr-admin-ring)" stroke-width="5"/>
                <circle cx="60" cy="60" r="29" fill="none" stroke="url(#qr-admin-ring)" stroke-width="11"/>
                <path d="M74 74 L95 95" stroke="url(#qr-admin-spark)" stroke-width="11.5" stroke-linecap="round"/>
                <path d="M52 52 C52 46 56 43 61 43 C66 43 69 46 69 50 C69 54 65 56 62 58 C60.5 59 60 60.5 60 63" fill="none" stroke="#F4F4F5" stroke-width="6.5" stroke-linecap="round"/>
                <circle cx="60" cy="72.5" r="4" fill="#FBBF24"/>
                <path d="M97 22 L99.5 29.5 L107 32 L99.5 34.5 L97 42 L94.5 34.5 L87 32 L94.5 29.5 Z" fill="url(#qr-admin-spark)"/>
              </svg>
              <div>
                <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;">
                  <h1>QuizRooms Admin</h1>
                  <span id="admin-version-badge" class="version-badge hidden" title="QuizRooms Integration Version"></span>
                </div>
                <p class="sub">Local-First Multi-Room Trivia Control Center</p>
              </div>
            </div>
            <div style="display:flex;align-items:center;gap:10px;flex-wrap:wrap;">
              <button type="button" id="admin-master-access-btn" class="master-access-btn is-open" title="Click to toggle global QuizRooms Open / Closed switch">
                <span id="admin-master-access-label">● Open</span>
              </button>
              <a class="btn" href="/quizrooms/play" target="_blank" rel="noopener">Open Player Lobby ↗</a>
              <a class="btn" href="/quizrooms/tv" target="_blank" rel="noopener">Open TV Dashboard ↗</a>
              <div class="theme-pill" role="group" aria-label="Theme">
                <button type="button" data-mode="auto">Auto</button>
                <button type="button" data-mode="light">Light</button>
                <button type="button" data-mode="dark">Dark</button>
              </div>
            </div>
          </div>
          <div id="admin-banner" class="banner"></div>
          <div id="admin-kpi-mount"></div>
          <nav id="admin-tabs-bar" class="tabs-bar" role="tablist" aria-label="Admin Sections">
            <button type="button" class="tab-btn" role="tab" data-tab="live" aria-selected="true">
              <span class="tab-label-full">Live Rooms &amp; TV</span>
              <span class="tab-label-short">Live &amp; TV</span>
              <span id="tab-live-count" class="tab-count">0</span>
            </button>
            <button type="button" class="tab-btn" role="tab" data-tab="stage" aria-selected="false">
              <span class="tab-label-full">Stage Effects</span>
              <span class="tab-label-short">Stage</span>
              <span id="tab-stage-dirty-dot" class="tab-dirty-dot hidden" title="Unsaved changes"></span>
            </button>
            <button type="button" class="tab-btn" role="tab" data-tab="schedule" aria-selected="false">
              <span class="tab-label-full">Access &amp; Schedule</span>
              <span class="tab-label-short">Schedule</span>
              <span id="tab-schedule-dirty-dot" class="tab-dirty-dot hidden" title="Unsaved changes"></span>
            </button>
            <button type="button" class="tab-btn" role="tab" data-tab="packs" aria-selected="false">
              <span class="tab-label-full">Packs &amp; Import</span>
              <span class="tab-label-short">Packs</span>
              <span id="tab-packs-count" class="tab-count">0</span>
            </button>
          </nav>
          <div id="admin-live-mount" class="tab-panel"><div class="card">Loading QuizRooms state…</div></div>
          <div id="admin-stage-mount" class="tab-panel"></div>
          <div id="admin-schedule-mount" class="tab-panel"></div>
          <div id="admin-packs-mount" class="tab-panel"></div>
        </div>
        <div id="admin-qr-modal-mount"></div>
      </div>
    `;

    this.shadowRoot.querySelectorAll(".theme-pill button").forEach((btn) => {
      btn.addEventListener("click", () => this._setThemeMode(btn.dataset.mode));
    });
    this.shadowRoot.querySelectorAll(".tab-btn").forEach((btn) => {
      btn.addEventListener("click", () => this._setActiveTab(btn.dataset.tab));
    });
    const masterBtn = this.shadowRoot.getElementById("admin-master-access-btn");
    if (masterBtn) {
      masterBtn.addEventListener("click", () => {
        const curEnabled = Boolean(this._getScheduleData().config.enabled);
        this._scheduleOverrideAction({ action: "toggle_enabled", enabled: !curEnabled }, masterBtn);
      });
    }
    this._applyActiveTab();
  }

  _renderContent(opts = {}) {
    if (!this._state) return;
    this._renderKpis();
    this._renderLiveSection(Boolean(opts.forceLive));
    this._renderStageSection(Boolean(opts.forceStage));
    this._renderScheduleSection(Boolean(opts.forceSchedule));
    this._renderPacksSection(Boolean(opts.forcePacks));
    this._renderQrModal();
    this._syncDirtyUI();
    this._applyActiveTab();
  }

  _renderKpis() {
    const mount = this.shadowRoot && this.shadowRoot.getElementById("admin-kpi-mount");
    const st = this._state;
    if (!mount || !st) return;

    const versionBadge = this.shadowRoot.getElementById("admin-version-badge");
    if (versionBadge && st.version) {
      versionBadge.textContent = `v${st.version}`;
      versionBadge.classList.remove("hidden");
    }
    const liveCountEl = this.shadowRoot.getElementById("tab-live-count");
    if (liveCountEl) liveCountEl.textContent = String(st.active_rooms || 0);
    const packsCountEl = this.shadowRoot.getElementById("tab-packs-count");
    if (packsCountEl) packsCountEl.textContent = String((st.packs || []).length);

    const schedData = this._getScheduleData();
    const avail = schedData.availability || {};
    const masterEnabled = Boolean(schedData.config.enabled);
    const masterBtn = this.shadowRoot.getElementById("admin-master-access-btn");
    const masterLbl = this.shadowRoot.getElementById("admin-master-access-label");
    if (masterBtn && masterLbl) {
      let cls = "master-access-btn ";
      let txt = "● Open";
      if (!masterEnabled) {
        cls += "is-closed";
        txt = "● Disabled (Click to Enable)";
      } else if (avail.state_detail === "closed") {
        cls += "is-closed";
        txt = "● Closed (Schedule/Limit)";
      } else if (avail.state_detail === "closing_soon" || avail.state_detail === "grace_finishing") {
        cls += "is-warn";
        txt = avail.state_detail === "grace_finishing" ? "● Finishing Game" : "● Closing Soon";
      } else {
        cls += "is-open";
        txt = "● Open (Click to Close)";
      }
      masterBtn.className = cls;
      masterLbl.textContent = txt;
    }

    mount.innerHTML = `
      <div class="grid-kpi">
        <div class="card" style="margin-bottom:0;">
          <div class="kpi-val">${st.active_rooms} / ${st.max_rooms}</div>
          <div class="kpi-lbl">Active Rooms / Max Limit</div>
        </div>
        <div class="card" style="margin-bottom:0;">
          <div class="kpi-val">${st.active_players}</div>
          <div class="kpi-lbl">Connected Players</div>
        </div>
        <div class="card" style="margin-bottom:0;">
          <div class="kpi-val">${(st.packs || []).length}</div>
          <div class="kpi-lbl">Loaded Trivia Packs</div>
        </div>
        <div class="card" style="margin-bottom:0;">
          <div class="kpi-val" style="font-size:1.2rem;">${st.allow_external_access ? "External Allowed" : "LAN Only"}</div>
          <div class="kpi-lbl">Network Guard Policy</div>
        </div>
      </div>
    `;
  }

  _renderLiveSection(force = false) {
    const mount = this.shadowRoot && this.shadowRoot.getElementById("admin-live-mount");
    const st = this._state;
    if (!mount || !st) return;
    if (!force && this._isInteractingInside(mount)) return;

    const stageMeta = st.stage_effects || {};
    const stageAvailable = Boolean(stageMeta.available);
    const stageEnabled = Boolean(stageMeta.config && stageMeta.config.enabled);
    const armedStageCode = stageMeta.stage_room_code || null;

    const roomsHtml = st.rooms.length
      ? `<div class="list">${st.rooms
          .map(
            (r) => {
              const isArmed = Boolean(armedStageCode && armedStageCode === r.code);
              const stageBtnHtml = isArmed
                ? `<button class="btn btn-primary" data-stage-room="" title="Disarm Stage Effects on this room">✨ Stage Active</button>`
                : stageAvailable && stageEnabled
                ? `<button class="btn" data-stage-room="${this._esc(r.code)}" title="Arm Stage Effects on this room and follow on TV">✨ Stage On</button>`
                : `<button class="btn" disabled title="${!stageAvailable ? "Stage Effects disabled while External Access is enabled" : "Enable Built-In Stage Effects in the Stage tab first"}">✨ Stage Off</button>`;
              return `
          <div class="item">
            <div style="display:flex;align-items:flex-start;gap:12px;">
              ${r.cover_url ? `<img src="${this._esc(r.cover_url)}" alt="" class="pack-thumb" />` : ""}
              <div>
                <strong style="font-family:monospace;font-size:1rem;color:var(--accent);">${this._esc(r.code)}</strong>
                <strong style="margin-inline:8px;" dir="auto">${this._esc(r.name)}</strong>
                <span class="badge">${this._esc(r.visibility)}</span>
                <span class="badge ${r.status === "lobby" ? "badge-ok" : "badge-warn"}">
                  ${this._esc(r.status)}${r.paused ? " (PAUSED)" : ""} · R${r.current_round}/${r.total_rounds}
                </span>
                <span class="badge">${r.connected_count}/${r.player_count} online</span>
                ${r.kids_mode ? `<span class="badge" style="color:var(--accent);border-color:var(--accent);">🧸 Early Learner</span>` : ""}
                ${Array.isArray(r.age_ranges) && r.age_ranges.length ? r.age_ranges.map((a) => `<span class="badge badge-age">Ages ${this._esc(String(a).replace(/-/g, "–"))}</span>`).join("") : ""}
                ${isArmed ? `<span class="badge badge-ok">✨ Stage Armed</span>` : ""}
                ${r.unique_answers_only ? `<span class="badge badge-warn">No Repeats</span>` : ""}
                ${
                  r.players && r.players.length
                    ? `<div class="player-pills">${r.players
                        .map(
                          (p) => `<span class="player-pill" style="${p.connected ? "" : "opacity:0.5;"}">
                            ${p.avatar_url ? `<img src="${this._esc(p.avatar_url)}" alt="" />` : ""}
                            <span dir="auto">${this._esc(p.nickname)}${p.is_host ? " ★" : ""}</span>
                            <span style="color:var(--accent);font-family:monospace;">${p.score}</span>
                          </span>`
                        )
                        .join("")}</div>`
                    : ""
                }
              </div>
            </div>
            <div style="display:flex;gap:6px;flex-wrap:wrap;">
              ${r.status === "lobby" ? `<button class="btn" data-act="start" data-code="${this._esc(r.code)}">Start</button>` : ""}
              ${r.status === "in_progress" ? `<button class="btn" data-act="${r.paused ? "resume" : "pause"}" data-code="${this._esc(r.code)}">${r.paused ? "Resume" : "Pause"}</button>` : ""}
              ${r.status === "in_progress" ? `<button class="btn" data-act="next" data-code="${this._esc(r.code)}">Advance</button>` : ""}
              <button class="btn" data-qr-room="${this._esc(r.code)}">Show Join QR</button>
              <button class="btn" data-tv-follow="${this._esc(r.code)}">Follow on TV</button>
              ${stageBtnHtml}
              <button class="btn btn-danger" data-act="close" data-code="${this._esc(r.code)}">Force Close</button>
            </div>
          </div>`;
            }
          )
          .join("")}</div>`
      : `<p class="sub">No active game rooms right now.</p>`;

    const tvTargets = Array.isArray(st.tv_targets) ? st.tv_targets : [];
    const tvDashboardUrl = `${st.lan_base_url || window.location.origin}/quizrooms/tv`;
    const tvTargetsHtml = tvTargets.length
      ? `<div class="list" style="margin-top:10px;">${tvTargets
          .map(
            (t) => `
          <div class="item">
            <div>
              <strong>${this._esc(t.name)}</strong>
              <span class="badge" style="margin-inline-start:6px;">${this._esc(t.platform_label)}</span>
              <span class="badge ${t.is_on ? "badge-ok" : ""}">${this._esc(t.state)}</span>
              <div class="sub" style="margin-top:3px;font-family:monospace;font-size:0.76rem;">
                ${this._esc(t.entity_id)} · ${this._esc(t.launch_method)}
              </div>
            </div>
            <button class="btn btn-primary" data-open-tv="${this._esc(t.entity_id)}">Open Dashboard</button>
          </div>`
          )
          .join("")}</div>`
      : `<p class="sub" style="margin-top:8px;">No connected supported Smart TV media players detected right now. Supported Home Assistant integrations: <code>webostv</code> (LG webOS), <code>androidtv</code> / <code>androidtv_remote</code> (Android TV / Google TV with browser), and <code>samsungtv</code> / <code>samsungtv_smart</code> (Samsung Smart TV).</p>`;

    const roomOptions = st.rooms
      .map((r) => `<option value="${this._esc(r.code)}" ${st.tv.room_code === r.code ? "selected" : ""}>${this._esc(r.code)} — ${this._esc(r.name)}</option>`)
      .join("");

    mount.innerHTML = `
      <section class="card">
        <div class="row" style="margin-bottom:12px;">
          <h2 style="margin:0;">Active Rooms</h2>
          <div style="display:flex;align-items:center;gap:8px;">
            <label for="max-rooms-input" class="sub">Max Rooms (1–50):</label>
            <input id="max-rooms-input" type="number" min="1" max="50" value="${st.max_rooms}" class="input" style="width:74px;" />
            <button id="save-max-rooms-btn" class="btn btn-primary">Apply</button>
          </div>
        </div>
        ${roomsHtml}
      </section>

      <section class="card">
        <h2>TV Dashboard Remote Control</h2>
        <div class="row">
          <div style="display:flex;gap:8px;flex-wrap:wrap;align-items:center;">
            <button id="tv-mode-overview" class="btn ${st.tv.mode === "overview" ? "btn-primary" : ""}">Overview Mode</button>
            <select id="tv-room-select" class="input">
              <option value="">Select room to follow…</option>
              ${roomOptions}
            </select>
            <button id="tv-mode-follow" class="btn ${st.tv.mode === "follow" ? "btn-primary" : ""}">Follow Selected</button>
          </div>
          <div style="display:flex;gap:6px;align-items:center;">
            <span class="sub">Push TV Theme:</span>
            <button class="btn" data-tv-theme="auto">Auto</button>
            <button class="btn" data-tv-theme="light">Light</button>
            <button class="btn" data-tv-theme="dark">Dark</button>
          </div>
        </div>

        <div style="margin-top:16px;padding-top:14px;border-top:1px solid var(--border);">
          <div class="row">
            <div>
              <strong style="font-size:0.96rem;">Open TV Dashboard on Connected Smart TVs (${tvTargets.length})</strong>
              <div class="sub">Launches <code>${this._esc(tvDashboardUrl)}</code> directly on supported LG webOS, Android TV / Google TV, and Samsung Smart TVs.</div>
            </div>
            <button id="refresh-tvs-btn" class="btn">Refresh TVs</button>
          </div>
          ${tvTargetsHtml}
        </div>
      </section>
    `;

    mount.querySelectorAll("[data-act]").forEach((btn) => {
      btn.addEventListener("click", () => this._roomAction(btn.dataset.code, btn.dataset.act));
    });
    mount.querySelectorAll("[data-qr-room]").forEach((btn) => {
      btn.addEventListener("click", () => this._openQrModal(btn.dataset.qrRoom));
    });
    mount.querySelectorAll("[data-tv-follow]").forEach((btn) => {
      btn.addEventListener("click", () => this._setTVMode("follow", btn.dataset.tvFollow));
    });
    mount.querySelectorAll("[data-stage-room]").forEach((btn) => {
      btn.addEventListener("click", () => this._setStageRoom(btn.dataset.stageRoom || null, btn));
    });
    mount.querySelector("#save-max-rooms-btn").addEventListener("click", () => {
      const val = mount.querySelector("#max-rooms-input").value;
      this._setMaxRooms(val);
    });
    mount.querySelector("#tv-mode-overview").addEventListener("click", () => this._setTVMode("overview"));
    mount.querySelector("#tv-mode-follow").addEventListener("click", () => {
      const code = mount.querySelector("#tv-room-select").value;
      if (!code) return this._setBanner("Select an active room first.", true);
      this._setTVMode("follow", code);
    });
    mount.querySelectorAll("[data-tv-theme]").forEach((btn) => {
      btn.addEventListener("click", () => this._setTVMode(st.tv.mode, st.tv.room_code, btn.dataset.tvTheme));
    });
    mount.querySelectorAll("[data-open-tv]").forEach((btn) => {
      btn.addEventListener("click", () => this._openOnTV(btn.dataset.openTv, btn));
    });
    const refreshTvsBtn = mount.querySelector("#refresh-tvs-btn");
    if (refreshTvsBtn) refreshTvsBtn.addEventListener("click", () => this._fetchState({ forceLive: true }));
  }

  _getStageData() {
    const st = this._state || {};
    return st.stage_effects || {
      available: !st.allow_external_access,
      stage_room_code: null,
      config: {
        enabled: false,
        allow_tv_overview_while_staged: true,
        suspend_on_tv_overview: true,
        auto_return_enabled: true,
        auto_return_seconds: 30,
        light_entities: [],
        light_preset: "studio_showdown",
        reveal_green_rule: "any_correct",
        restore_lights_on_end: true,
        speaker_entity: "",
        tts_entity: "",
        speaker_preset: "winner_and_finale",
        speaker_language: "auto",
        speaker_read_qa: false,
        speaker_volume_enabled: false,
        speaker_volume: 0.6,
      },
      lights: [],
      speakers: [],
      tts_engines: [],
    };
  }

  _renderStageActiveRoomPanel() {
    const panel = this.shadowRoot && this.shadowRoot.getElementById("stage-active-room-panel");
    if (!panel || !this._state) return;
    if (this._isInteractingInside(panel)) return;

    const stage = this._getStageData();
    const rooms = Array.isArray(this._state.rooms) ? this._state.rooms : [];
    const armedCode = stage.stage_room_code || null;
    const armedRoom = armedCode ? rooms.find((r) => r.code === armedCode) : null;
    const serverEnabled = Boolean(stage.config && stage.config.enabled);

    const statusHtml = armedRoom
      ? `<div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;">
          <span class="badge badge-ok">✨ Armed</span>
          <strong style="font-family:monospace;color:var(--accent);">${this._esc(armedRoom.code)}</strong>
          <strong dir="auto">${this._esc(armedRoom.name)}</strong>
          <span class="badge">${this._esc(armedRoom.status)} · R${armedRoom.current_round}/${armedRoom.total_rounds}</span>
          <span class="badge">${armedRoom.connected_count}/${armedRoom.player_count} online</span>
        </div>`
      : `<div class="sub" style="margin:0;">
          ${serverEnabled
            ? "No room armed yet — Stage Effects only run on a specific room you select below (or via ✨ Stage On in Live Rooms)."
            : "Save with <strong>Enable Built-In Stage Effects</strong> checked first, then select an active room to arm Stage Effects."}
        </div>`;

    const optionsHtml = rooms
      .map((r) => `<option value="${this._esc(r.code)}" ${r.code === armedCode ? "selected" : ""}>${this._esc(r.code)} — ${this._esc(r.name)} (${r.player_count}p)</option>`)
      .join("");

    panel.innerHTML = `
      <div class="row" style="margin-bottom:8px;">
        <strong>Active Stage Room (Admin-Only Arming)</strong>
        ${armedCode ? `<button type="button" id="stage-disarm-room-btn" class="btn btn-danger" style="padding:5px 10px;font-size:0.8rem;">Disarm Stage</button>` : ""}
      </div>
      ${statusHtml}
      <div style="display:flex;gap:8px;flex-wrap:wrap;align-items:center;margin-top:10px;">
        <select id="stage-room-select" class="input" style="flex:1;min-width:180px;" ${!rooms.length || !serverEnabled ? "disabled" : ""}>
          <option value="">${rooms.length ? "Select an active room to arm…" : "No active rooms right now"}</option>
          ${optionsHtml}
        </select>
        <button type="button" id="stage-arm-room-btn" class="btn btn-primary" ${!rooms.length || !serverEnabled ? "disabled" : ""}>✨ Arm &amp; Follow on TV</button>
      </div>
    `;

    const armBtn = panel.querySelector("#stage-arm-room-btn");
    if (armBtn) {
      armBtn.addEventListener("click", () => {
        const sel = panel.querySelector("#stage-room-select");
        const code = sel ? sel.value : "";
        if (!code) return this._setBanner("Select an active room to arm first.", true);
        this._setStageRoom(code, armBtn);
      });
    }
    const disarmBtn = panel.querySelector("#stage-disarm-room-btn");
    if (disarmBtn) {
      disarmBtn.addEventListener("click", () => this._setStageRoom(null, disarmBtn));
    }
  }

  _renderStageLightsSelectedSummary(allLights, selectedLights) {
    const summaryEl = this.shadowRoot && this.shadowRoot.getElementById("stage-lights-selected-summary");
    if (!summaryEl) return;

    const selectedIds = Array.from(selectedLights);
    if (!selectedIds.length) {
      summaryEl.classList.add("hidden");
      summaryEl.innerHTML = "";
      return;
    }

    const byId = new Map((allLights || []).map((l) => [l.entity_id, l]));
    summaryEl.classList.remove("hidden");
    summaryEl.innerHTML = `
      ${selectedIds
        .map((eid) => {
          const info = byId.get(eid);
          const label = info ? info.name : eid;
          const cap = info ? (info.supports_color ? "RGB" : (info.supports_brightness ? "Dimmer" : "Switch")) : "Offline";
          return `
            <span class="light-selected-chip" title="${this._esc(eid)}">
              <span class="light-selected-chip-title">${this._esc(label)}</span>
              <span class="badge" style="padding:1px 5px;font-size:0.64rem;">${cap}</span>
              <button type="button" class="light-selected-chip-remove" data-unselect-light="${this._esc(eid)}" aria-label="Remove ${this._esc(label)}">×</button>
            </span>`;
        })
        .join("")}
      <button type="button" id="stage-lights-clear-btn" class="light-clear-btn">Clear all</button>
    `;

    summaryEl.querySelectorAll("[data-unselect-light]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const eid = btn.dataset.unselectLight;
        const liveDraft = this._getOrInitStageDraft();
        const nextSet = new Set(Array.isArray(liveDraft.light_entities) ? liveDraft.light_entities : []);
        nextSet.delete(eid);
        liveDraft.light_entities = Array.from(nextSet);
        this._markStageDirty();
        this._renderStageLightsList();
      });
    });

    const clearBtn = this.shadowRoot.getElementById("stage-lights-clear-btn");
    if (clearBtn) {
      clearBtn.addEventListener("click", () => {
        const liveDraft = this._getOrInitStageDraft();
        liveDraft.light_entities = [];
        this._markStageDirty();
        this._renderStageLightsList();
      });
    }
  }

  _renderStageLightsList() {
    const container = this.shadowRoot && this.shadowRoot.getElementById("stage-lights-list");
    const countEl = this.shadowRoot && this.shadowRoot.getElementById("stage-lights-count");
    if (!container) return;

    const stage = this._getStageData();
    const draft = this._getOrInitStageDraft();
    const selectedLights = new Set(Array.isArray(draft.light_entities) ? draft.light_entities : []);
    if (countEl) countEl.textContent = String(selectedLights.size);

    const prevScrollTop = container.scrollTop;
    const filterTerm = (this._lightFilter || "").trim().toLowerCase();

    const allLights = Array.isArray(stage.lights) ? stage.lights : [];
    this._renderStageLightsSelectedSummary(allLights, selectedLights);

    // Keep natural stable order (do not jump selected lights to the top)
    const filtered = allLights
      .map((item) => ({ item, selected: selectedLights.has(item.entity_id) }))
      .filter(({ item }) => {
        if (!filterTerm) return true;
        return (
          String(item.name || "").toLowerCase().includes(filterTerm) ||
          String(item.entity_id || "").toLowerCase().includes(filterTerm)
        );
      });

    if (!allLights.length) {
      container.innerHTML = `<p class="sub">No connected <code>light.*</code> entities detected in Home Assistant.</p>`;
      return;
    }
    if (!filtered.length) {
      container.innerHTML = `<p class="sub">No lights match "${this._esc(this._lightFilter)}".</p>`;
      return;
    }

    container.innerHTML = filtered
      .map(({ item: l, selected }) => {
        const cap = l.supports_color ? "RGB" : (l.supports_brightness ? "Dimmer" : "Switch");
        return `<label class="light-chip ${selected ? "selected" : ""}" title="${this._esc(l.entity_id)}">
          <input type="checkbox" data-stage-light="${this._esc(l.entity_id)}" ${selected ? "checked" : ""} />
          <span>${this._esc(l.name)}</span>
          <span class="badge" style="padding:1px 6px;font-size:0.68rem;">${cap}</span>
        </label>`;
      })
      .join("");

    container.scrollTop = prevScrollTop;

    container.querySelectorAll("[data-stage-light]").forEach((cb) => {
      cb.addEventListener("change", () => {
        const eid = cb.dataset.stageLight;
        const liveDraft = this._getOrInitStageDraft();
        const nextSet = new Set(Array.isArray(liveDraft.light_entities) ? liveDraft.light_entities : []);
        if (cb.checked) nextSet.add(eid);
        else nextSet.delete(eid);
        liveDraft.light_entities = Array.from(nextSet);
        this._markStageDirty();
        this._renderStageLightsList();
      });
    });
  }

  _updateVolumeUI(volPct, enabled) {
    const panel = this.shadowRoot && this.shadowRoot.getElementById("stage-vol-panel");
    const pill = this.shadowRoot && this.shadowRoot.getElementById("stage-vol-pill");
    const slider = this.shadowRoot && this.shadowRoot.getElementById("stage-vol-slider");
    if (panel) panel.style.display = enabled ? "flex" : "none";
    if (pill) {
      pill.textContent = enabled ? `${volPct}%` : "Speaker Default";
      pill.className = "vol-val-pill" + (enabled ? " active" : "");
    }
    if (slider) {
      slider.value = String(volPct);
      slider.style.background = `linear-gradient(to right, var(--accent) 0%, var(--accent) ${volPct}%, var(--border) ${volPct}%, var(--border) 100%)`;
    }
    if (this.shadowRoot) {
      this.shadowRoot.querySelectorAll("[data-vol-preset]").forEach((btn) => {
        btn.classList.toggle("active", enabled && Number(btn.dataset.volPreset) === volPct);
      });
    }
  }

  _renderStageSection(force = false) {
    const mount = this.shadowRoot && this.shadowRoot.getElementById("admin-stage-mount");
    if (!mount || !this._state) return;

    const stage = this._getStageData();
    const sig = JSON.stringify({
      available: Boolean(stage.available),
      lights: (stage.lights || []).map((l) => l.entity_id),
      speakers: (stage.speakers || []).map((s) => s.entity_id),
      tts: (stage.tts_engines || []).map((t) => t.entity_id),
    });

    // Never wipe the Stage Effects form during 4-second background polls unless availability
    // or device catalog changed while the user is NOT actively editing/focused inside it.
    if (!force && this._stageRendered) {
      const availChanged = this._lastStageAvailable !== Boolean(stage.available);
      if (!availChanged && (sig === this._lastStageSig || this._stageDirty || this._isInteractingInside(mount))) {
        this._renderStageActiveRoomPanel();
        return;
      }
    }
    this._lastStageSig = sig;
    this._lastStageAvailable = Boolean(stage.available);
    this._stageRendered = true;

    const draft = this._stageDraft || JSON.parse(JSON.stringify(stage.config));
    this._stageDraft = draft;
    if (typeof draft.allow_tv_overview_while_staged !== "boolean") draft.allow_tv_overview_while_staged = true;
    if (typeof draft.suspend_on_tv_overview !== "boolean") draft.suspend_on_tv_overview = true;
    if (typeof draft.auto_return_enabled !== "boolean") draft.auto_return_enabled = true;
    const autoReturnSec = Math.max(5, Math.min(300, Number(draft.auto_return_seconds || 30)));
    draft.auto_return_seconds = autoReturnSec;
    if (typeof draft.speaker_language !== "string" || !draft.speaker_language) draft.speaker_language = "auto";
    if (typeof draft.speaker_read_qa !== "boolean") draft.speaker_read_qa = false;
    if (typeof draft.speaker_volume_enabled !== "boolean") draft.speaker_volume_enabled = false;
    const volPct = Math.round(Math.max(5, Math.min(100, Number(draft.speaker_volume || 0.6) * 100)));

    const speakerOptions = (stage.speakers || [])
      .map((s) => `<option value="${this._esc(s.entity_id)}" ${draft.speaker_entity === s.entity_id ? "selected" : ""}>${this._esc(s.name)} (${this._esc(s.entity_id)})</option>`)
      .join("");
    const ttsOptions = (stage.tts_engines || [])
      .map((t) => `<option value="${this._esc(t.entity_id)}" ${draft.tts_entity === t.entity_id ? "selected" : ""}>${this._esc(t.name)} (${this._esc(t.entity_id)})</option>`)
      .join("");

    const stageCardHtml = !stage.available
      ? `<div class="stage-lock">
          <strong>Disabled while External Access is enabled.</strong><br/>
          For home security, native Home Assistant events (<code>quizrooms_phase_changed</code>, <code>quizrooms_finale</code>) and TV-synced light/speaker Stage Effects are automatically discarded whenever <strong>Allow External Access</strong> is turned on. Disable External Access in <strong>Settings → Devices &amp; Services → QuizRooms → Configure</strong> to use LAN-only Stage Effects.
        </div>`
      : `
        <div class="row" style="margin-bottom:10px;">
          <div style="display:flex;gap:16px;flex-wrap:wrap;align-items:center;">
            <label class="check-lbl">
              <input id="stage-enabled-check" type="checkbox" ${draft.enabled ? "checked" : ""} />
              Enable Built-In Stage Effects
            </label>
          </div>
          <div style="display:flex;gap:8px;align-items:center;">
            <span id="stage-sync-badge" class="badge ${this._stageDirty ? "badge-warn" : "badge-ok"}">${this._stageDirty ? "Unsaved Changes" : "Synced"}</span>
            <button id="stage-refresh-btn" class="btn" style="padding:5px 10px;font-size:0.78rem;">Refresh Devices</button>
          </div>
        </div>

        <div id="stage-active-room-panel" class="stage-box" style="margin-bottom:12px;"></div>

        <div class="stage-box" style="margin-bottom:12px;">
          <strong>TV Dashboard Behavior While a Room Is Staged</strong>
          <label class="check-lbl">
            <input id="stage-allow-overview-check" type="checkbox" ${draft.allow_tv_overview_while_staged ? "checked" : ""} />
            Allow switching TV to Overview while a room is staged
          </label>
          <p class="sub" style="font-size:0.76rem;margin:0;">
            When unchecked, the TV stays locked to the staged room (guests cannot leave Follow mode). Only the staged room can be followed from TV Overview while armed.
          </p>
          <div id="stage-overview-suboptions" style="display:${draft.allow_tv_overview_while_staged ? "flex" : "none"};flex-direction:column;gap:8px;margin-top:6px;padding-inline-start:18px;border-inline-start:2px solid var(--border);">
            <label class="check-lbl">
              <input id="stage-suspend-overview-check" type="checkbox" ${draft.suspend_on_tv_overview ? "checked" : ""} />
              Suspend Stage Effects when TV switches to Overview
            </label>
            <div style="display:flex;gap:10px;flex-wrap:wrap;align-items:center;">
              <label class="check-lbl">
                <input id="stage-auto-return-check" type="checkbox" ${draft.auto_return_enabled ? "checked" : ""} />
                Auto-return TV to Staged Room after
              </label>
              <input id="stage-auto-return-seconds" type="number" min="5" max="300" step="5" value="${autoReturnSec}" class="input" style="width:76px;" ${draft.auto_return_enabled ? "" : "disabled"} />
              <span class="sub" style="font-size:0.8rem;">seconds (5–300)</span>
            </div>
          </div>
        </div>

        <div class="stage-grid">
          <div class="stage-box">
            <div class="row">
              <strong>Stage Lights (<span id="stage-lights-count">${(draft.light_entities || []).length}</span> selected)</strong>
            </div>
            <div id="stage-lights-selected-summary" class="light-selected-summary hidden" aria-live="polite"></div>
            <div class="light-filter-row">
              <input id="stage-light-filter" type="search" class="light-filter-input" placeholder="Filter lights by name or entity…" value="${this._esc(this._lightFilter)}" />
            </div>
            <div id="stage-lights-list" class="chip-list"></div>
            <label class="field-lbl">
              <span>Light Choreography Preset</span>
              <select id="stage-light-preset" class="input">
                <option value="studio_showdown" ${draft.light_preset === "studio_showdown" ? "selected" : ""}>Studio Showdown (Teal · Amber 5s · Green/Red · Gold)</option>
                <option value="subtle_cue" ${draft.light_preset === "subtle_cue" ? "selected" : ""}>Subtle Cue (Soft Ambient Glows, No Flashing)</option>
                <option value="dramatic_pulse" ${draft.light_preset === "dramatic_pulse" ? "selected" : ""}>Dramatic Pulse (High-Energy Party Strobes)</option>
                <option value="off" ${draft.light_preset === "off" ? "selected" : ""}>Off (Lights Disabled)</option>
              </select>
            </label>
            <label class="field-lbl">
              <span>Flash Green on Reveal When</span>
              <select id="stage-reveal-rule" class="input">
                <option value="any_correct" ${draft.reveal_green_rule === "any_correct" ? "selected" : ""}>At Least One Player Correct</option>
                <option value="majority_correct" ${draft.reveal_green_rule === "majority_correct" ? "selected" : ""}>Majority of Players Correct</option>
                <option value="all_correct" ${draft.reveal_green_rule === "all_correct" ? "selected" : ""}>All Players Correct</option>
              </select>
            </label>
            <label class="check-lbl">
              <input id="stage-restore-check" type="checkbox" ${draft.restore_lights_on_end ? "checked" : ""} />
              Restore pre-game light state after Finale or Room Close
            </label>
          </div>

          <div class="stage-box">
            <strong>Local Speaker Announcer (Multilingual)</strong>
            <label class="field-lbl">
              <span>Speaker Media Player</span>
              <select id="stage-speaker-select" class="input">
                <option value="">None (Speaker Disabled)</option>
                ${speakerOptions}
              </select>
            </label>
            <label class="field-lbl">
              <span>TTS Engine Entity</span>
              <select id="stage-tts-select" class="input">
                <option value="">Auto-Detect Available HA TTS</option>
                ${ttsOptions}
              </select>
            </label>
            <label class="field-lbl">
              <span>Announcer Preset</span>
              <select id="stage-speaker-preset" class="input">
                <option value="winner_and_finale" ${draft.speaker_preset === "winner_and_finale" ? "selected" : ""}>Round Winner &amp; Finale Champion</option>
                <option value="finale_only" ${draft.speaker_preset === "finale_only" ? "selected" : ""}>Finale Champion Only</option>
                <option value="full_show_host" ${draft.speaker_preset === "full_show_host" ? "selected" : ""}>Full Game Show Host (Rounds, 5s, Winners &amp; Finale)</option>
                <option value="off" ${draft.speaker_preset === "off" ? "selected" : ""}>Off (Announcements Disabled)</option>
              </select>
            </label>
            <label class="field-lbl">
              <span>Announcement Language</span>
              <select id="stage-speaker-language" class="input">
                <option value="auto" ${draft.speaker_language === "auto" ? "selected" : ""}>Auto (Match Pack Language)</option>
                <option value="en" ${draft.speaker_language === "en" ? "selected" : ""}>Force English</option>
                <option value="ar" ${draft.speaker_language === "ar" ? "selected" : ""}>Force Arabic (العربية)</option>
                <option value="de" ${draft.speaker_language === "de" ? "selected" : ""}>Force German (Deutsch)</option>
                <option value="fr" ${draft.speaker_language === "fr" ? "selected" : ""}>Force French (Français)</option>
                <option value="es" ${draft.speaker_language === "es" ? "selected" : ""}>Force Spanish (Español)</option>
                <option value="pt" ${draft.speaker_language === "pt" ? "selected" : ""}>Force Portuguese (Português)</option>
              </select>
            </label>

            <div class="vol-card">
              <div class="vol-head">
                <label class="check-lbl" style="font-size:0.82rem;">
                  <input id="stage-read-qa" type="checkbox" ${draft.speaker_read_qa ? "checked" : ""} />
                  Read Questions &amp; Answers Aloud
                </label>
                <span class="vol-val-pill ${draft.speaker_read_qa ? "active" : ""}" id="stage-read-qa-pill">
                  ${draft.speaker_read_qa ? "Enabled" : "Off"}
                </span>
              </div>
              <p class="sub" style="font-size:0.74rem;margin:0;">
                Separate from Announcer Preset — speaks each question on round start, the correct answer (or celebration) on reveal, and &ldquo;Good try!&rdquo; cues in both Standard and Early Learner modes.
              </p>
            </div>

            <div class="vol-card">
              <div class="vol-head">
                <label class="check-lbl" style="font-size:0.82rem;">
                  <input id="stage-vol-enabled" type="checkbox" ${draft.speaker_volume_enabled ? "checked" : ""} />
                  Predefined Announcement Volume
                </label>
                <span id="stage-vol-pill" class="vol-val-pill ${draft.speaker_volume_enabled ? "active" : ""}">
                  ${draft.speaker_volume_enabled ? `${volPct}%` : "Speaker Default"}
                </span>
              </div>
              <div id="stage-vol-panel" style="display:${draft.speaker_volume_enabled ? "flex" : "none"};flex-direction:column;gap:8px;">
                <div class="vol-slider-wrap">
                  <span class="sub" style="font-size:0.74rem;">5%</span>
                  <input id="stage-vol-slider" type="range" min="5" max="100" step="5" value="${volPct}" class="vol-slider" />
                  <span class="sub" style="font-size:0.74rem;">100%</span>
                </div>
                <div class="vol-presets">
                  <button type="button" class="vol-preset-btn ${volPct === 30 ? "active" : ""}" data-vol-preset="30">30% Quiet</button>
                  <button type="button" class="vol-preset-btn ${volPct === 55 ? "active" : ""}" data-vol-preset="55">55% Normal</button>
                  <button type="button" class="vol-preset-btn ${volPct === 75 ? "active" : ""}" data-vol-preset="75">75% Loud</button>
                  <button type="button" class="vol-preset-btn ${volPct === 90 ? "active" : ""}" data-vol-preset="90">90% Party</button>
                </div>
              </div>
              <p class="sub" style="font-size:0.74rem;">
                When enabled, sets speaker volume before each announcement. When disabled, uses whatever volume is currently set on the speaker.
              </p>
            </div>
          </div>
        </div>

        <div class="row" style="margin-top:14px;">
          <div style="display:flex;gap:8px;flex-wrap:wrap;align-items:center;">
            <button id="stage-save-btn" class="btn btn-primary ${this._stageDirty ? "btn-dirty-pulse" : ""}">Save Stage Settings</button>
            <button id="stage-discard-btn" type="button" class="btn btn-danger ${this._stageDirty ? "" : "hidden"}" ${this._stageDirty ? "" : "disabled"}>Discard / Reset</button>
          </div>
          <div style="display:flex;gap:6px;flex-wrap:wrap;">
            <button class="btn" data-stage-test="amber_countdown">Test Amber 5s</button>
            <button class="btn" data-stage-test="reveal_green">Test Green</button>
            <button class="btn" data-stage-test="reveal_red">Test Red</button>
            <button class="btn" data-stage-test="test_speaker">Test Speaker</button>
            <button class="btn" data-stage-test="restore_lights">Restore Lights</button>
          </div>
        </div>
      `;

    mount.innerHTML = `
      <section class="card">
        <div class="row" style="margin-bottom:8px;">
          <div>
            <h2 style="margin:0;">Smart-Home Stage Effects &amp; HA Event Bus</h2>
            <p class="sub">Sync living-room RGB lights and local TTS speakers with the TV-followed game, or automate on <code>quizrooms_phase_changed</code> &amp; <code>quizrooms_finale</code>.</p>
          </div>
          <span class="badge ${stage.available ? "badge-ok" : "badge-warn"}">${stage.available ? "LAN-Only Active" : "Locked (External Mode)"}</span>
        </div>
        ${stageCardHtml}
      </section>
    `;

    if (!stage.available) return;

    this._renderStageActiveRoomPanel();
    this._renderStageLightsList();
    this._updateVolumeUI(volPct, Boolean(draft.speaker_volume_enabled));

    const bind = (id, ev, fn) => {
      const el = mount.querySelector(`#${id}`);
      if (el) el.addEventListener(ev, () => fn(el));
    };

    bind("stage-enabled-check", "change", (el) => { this._getOrInitStageDraft().enabled = el.checked; this._markStageDirty(); });
    bind("stage-allow-overview-check", "change", (el) => {
      this._getOrInitStageDraft().allow_tv_overview_while_staged = el.checked;
      const sub = mount.querySelector("#stage-overview-suboptions");
      if (sub) sub.style.display = el.checked ? "flex" : "none";
      this._markStageDirty();
    });
    bind("stage-suspend-overview-check", "change", (el) => {
      this._getOrInitStageDraft().suspend_on_tv_overview = el.checked;
      this._markStageDirty();
    });
    bind("stage-auto-return-check", "change", (el) => {
      this._getOrInitStageDraft().auto_return_enabled = el.checked;
      const secInput = mount.querySelector("#stage-auto-return-seconds");
      if (secInput) secInput.disabled = !el.checked;
      this._markStageDirty();
    });
    bind("stage-auto-return-seconds", "input", (el) => {
      const n = Math.max(5, Math.min(300, parseInt(el.value, 10) || 30));
      this._getOrInitStageDraft().auto_return_seconds = n;
      this._markStageDirty();
    });
    bind("stage-restore-check", "change", (el) => { this._getOrInitStageDraft().restore_lights_on_end = el.checked; this._markStageDirty(); });
    bind("stage-light-preset", "change", (el) => { this._getOrInitStageDraft().light_preset = el.value; this._markStageDirty(); });
    bind("stage-reveal-rule", "change", (el) => { this._getOrInitStageDraft().reveal_green_rule = el.value; this._markStageDirty(); });
    bind("stage-speaker-select", "change", (el) => { this._getOrInitStageDraft().speaker_entity = el.value; this._markStageDirty(); });
    bind("stage-tts-select", "change", (el) => { this._getOrInitStageDraft().tts_entity = el.value; this._markStageDirty(); });
    bind("stage-speaker-preset", "change", (el) => { this._getOrInitStageDraft().speaker_preset = el.value; this._markStageDirty(); });
    bind("stage-speaker-language", "change", (el) => { this._getOrInitStageDraft().speaker_language = el.value; this._markStageDirty(); });
    bind("stage-read-qa", "change", (el) => {
      this._getOrInitStageDraft().speaker_read_qa = el.checked;
      const pill = mount.querySelector("#stage-read-qa-pill");
      if (pill) {
        pill.textContent = el.checked ? "Enabled" : "Off";
        pill.classList.toggle("active", el.checked);
      }
      this._markStageDirty();
    });

    bind("stage-light-filter", "input", (el) => {
      this._lightFilter = el.value;
      this._renderStageLightsList();
    });

    bind("stage-vol-enabled", "change", (el) => {
      const liveDraft = this._getOrInitStageDraft();
      liveDraft.speaker_volume_enabled = el.checked;
      const curPct = Math.round(Math.max(5, Math.min(100, Number(liveDraft.speaker_volume || 0.6) * 100)));
      this._updateVolumeUI(curPct, el.checked);
      this._markStageDirty();
    });

    bind("stage-vol-slider", "input", (el) => {
      const liveDraft = this._getOrInitStageDraft();
      const pct = Math.max(5, Math.min(100, Number(el.value) || 60));
      liveDraft.speaker_volume = Math.round(pct) / 100;
      this._updateVolumeUI(pct, Boolean(liveDraft.speaker_volume_enabled));
      this._markStageDirty();
    });

    mount.querySelectorAll("[data-vol-preset]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const liveDraft = this._getOrInitStageDraft();
        const pct = Number(btn.dataset.volPreset) || 60;
        liveDraft.speaker_volume_enabled = true;
        liveDraft.speaker_volume = pct / 100;
        const chk = mount.querySelector("#stage-vol-enabled");
        if (chk) chk.checked = true;
        this._updateVolumeUI(pct, true);
        this._markStageDirty();
      });
    });

    const refreshStageBtn = mount.querySelector("#stage-refresh-btn");
    if (refreshStageBtn) {
      refreshStageBtn.addEventListener("click", () => this._fetchState({ forceStage: true }));
    }

    const saveStageBtn = mount.querySelector("#stage-save-btn");
    if (saveStageBtn) {
      saveStageBtn.addEventListener("click", () => {
        this._saveStageConfig(saveStageBtn);
      });
    }

    const discardStageBtn = mount.querySelector("#stage-discard-btn");
    if (discardStageBtn) {
      discardStageBtn.addEventListener("click", () => {
        this._discardStageChanges();
      });
    }

    this._syncDirtyUI();

    mount.querySelectorAll("[data-stage-test]").forEach((btn) => {
      btn.addEventListener("click", () => {
        this._testStageEffect(btn.dataset.stageTest, btn);
      });
    });
  }

  _renderScheduleSection(force = false) {
    const mount = this.shadowRoot && this.shadowRoot.getElementById("admin-schedule-mount");
    if (!mount || !this._state) return;
    if (!force && (this._scheduleDirty || this._isInteractingInside(mount))) return;

    const data = this._getScheduleData();
    const draft = this._getOrInitScheduleDraft();
    const avail = data.availability || {};
    const rt = data.runtime || {};
    const haSchedules = data.ha_schedules || [];

    const sig = JSON.stringify({
      draft,
      detail: avail.state_detail,
      reason: avail.reason,
      used: avail.daily_minutes_used,
      bonus: avail.bonus_minutes_today,
      games: avail.games_played_today,
      ovMode: avail.override_mode,
      ovUntil: avail.override_until,
      nextOpen: avail.next_open_at,
      nextClose: avail.next_close_at,
      haScheds: haSchedules.map((h) => `${h.entity_id}:${h.state}`),
    });
    if (!force && sig === this._lastScheduleSig) return;
    this._lastScheduleSig = sig;

    const daysMeta = [
      ["mon", "Monday"],
      ["tue", "Tuesday"],
      ["wed", "Wednesday"],
      ["thu", "Thursday"],
      ["fri", "Friday"],
      ["sat", "Saturday"],
      ["sun", "Sunday"],
    ];

    const fmtTs = (iso) => {
      if (!iso) return "—";
      try {
        return new Date(iso).toLocaleString(undefined, { weekday: "short", hour: "numeric", minute: "2-digit" });
      } catch (_) {
        return String(iso);
      }
    };

    const usedMin = Number(avail.daily_minutes_used || 0);
    const limitMin = Number(draft.daily_limit_minutes || 0);
    const bonusMin = Number(avail.bonus_minutes_today || 0);
    const effBudget = limitMin > 0 ? limitMin + bonusMin : 0;
    const pct = effBudget > 0 ? Math.min(100, Math.round((usedMin / effBudget) * 100)) : 0;
    const meterCls = pct >= 100 ? "full" : pct >= 80 ? "warn" : "";

    const stateBadgeCls =
      avail.state_detail === "open"
        ? "badge-ok"
        : avail.state_detail === "closing_soon" || avail.state_detail === "grace_finishing"
        ? "badge-warn"
        : "badge-err";

    const statusLabelMap = {
      open: "Open",
      closing_soon: "Closing Soon",
      grace_finishing: "Finishing Active Game",
      closed: "Closed",
    };

    const weekRowsHtml = daysMeta
      .map(([dKey, dLabel]) => {
        const dayObj = (draft.weekly && draft.weekly[dKey]) || { enabled: true, windows: [] };
        const wins = Array.isArray(dayObj.windows) ? dayObj.windows : [];
        const winRows = wins.length
          ? wins
              .map(
                (w, idx) => `
              <div class="win-row">
                <input type="time" class="time-inp" data-sched-time="${dKey}:${idx}:start" value="${this._esc(w.start || "16:00")}" ${dayObj.enabled ? "" : "disabled"} />
                <span class="sub">to</span>
                <input type="time" class="time-inp" data-sched-time="${dKey}:${idx}:end" value="${this._esc(w.end === "24:00" ? "23:59" : (w.end || "19:00"))}" ${dayObj.enabled ? "" : "disabled"} />
                ${wins.length > 1 ? `<button type="button" class="btn" style="padding:4px 8px;font-size:0.76rem;" data-sched-rm-win="${dKey}:${idx}" ${dayObj.enabled ? "" : "disabled"} title="Remove window">✕</button>` : ""}
              </div>`
              )
              .join("")
          : `<span class="sub">No open windows (closed all day)</span>`;
        return `
          <div class="week-row ${dayObj.enabled ? "" : "disabled"}">
            <label class="week-day-toggle">
              <input type="checkbox" data-sched-day-en="${dKey}" ${dayObj.enabled ? "checked" : ""} />
              <span>${dLabel}</span>
            </label>
            <div class="week-windows">${winRows}</div>
            <button type="button" class="btn" style="padding:5px 10px;font-size:0.78rem;" data-sched-add-win="${dKey}" ${!dayObj.enabled || wins.length >= 3 ? "disabled" : ""}>+ Window</button>
          </div>`;
      })
      .join("");

    const limitPresets = [
      [0, "Unlimited"],
      [30, "30m"],
      [45, "45m"],
      [60, "60m"],
      [90, "90m"],
      [120, "120m"],
    ];

    mount.innerHTML = `
      <section class="card">
        <div class="row" style="margin-bottom:10px;">
          <div>
            <h2 style="margin:0;">Global Access &amp; Live Status</h2>
            <p class="sub" style="margin-top:4px;">Control whether kids &amp; guests can play on <code>/quizrooms/play</code> and <code>/quizrooms/tv</code>, grant bonus passes, or track daily screen time.</p>
          </div>
          <div style="display:flex;gap:8px;align-items:center;flex-wrap:wrap;">
            <span class="badge ${stateBadgeCls}" style="font-size:0.84rem;padding:4px 11px;">${this._esc(statusLabelMap[avail.state_detail] || avail.state_detail)}</span>
            <span class="badge">${this._esc(avail.reason || "open")}</span>
            <button type="button" class="btn ${draft.enabled ? "btn-danger" : "btn-primary"}" id="sched-master-toggle-btn">
              ${draft.enabled ? "Close QuizRooms Now" : "Enable QuizRooms"}
            </button>
          </div>
        </div>

        <div class="stage-grid">
          <div class="stage-box">
            <div class="row">
              <strong>Today's Active Playtime</strong>
              <span class="badge">${usedMin} min${effBudget > 0 ? ` / ${effBudget} min` : " (Unlimited)"}</span>
            </div>
            ${effBudget > 0 ? `<div class="sched-meter-track"><div class="sched-meter-fill ${meterCls}" style="width:${pct}%;"></div></div>` : ""}
            <div class="sub">
              Games started today: <strong>${avail.games_played_today || 0}</strong>
              ${bonusMin > 0 ? ` · Bonus granted today: <strong>+${bonusMin} min</strong>` : ""}
              ${avail.next_close_at ? `<br/>Closes next: <strong>${this._esc(fmtTs(avail.next_close_at))}</strong>` : ""}
              ${avail.next_open_at ? `<br/>Reopens next: <strong>${this._esc(fmtTs(avail.next_open_at))}</strong>` : ""}
            </div>
            <div style="display:flex;gap:6px;flex-wrap:wrap;margin-top:4px;">
              <button type="button" class="btn" id="sched-reset-playtime-btn">Reset Today's Timer</button>
            </div>
          </div>

          <div class="stage-box">
            <div class="row">
              <strong>Quick Parent Overrides</strong>
              ${avail.override_mode && avail.override_mode !== "none" ? `<span class="badge badge-warn">${this._esc(avail.override_mode === "open_until" ? "Bonus Open" : "Locked")} until ${this._esc(fmtTs(avail.override_until))}</span>` : `<span class="sub">No active override</span>`}
            </div>
            <div style="display:flex;gap:6px;flex-wrap:wrap;">
              <button type="button" class="btn btn-primary" data-ov-bonus="15">+15m Bonus</button>
              <button type="button" class="btn btn-primary" data-ov-bonus="30">+30m Bonus</button>
              <button type="button" class="btn" data-ov-bonus="60">+60m Bonus</button>
            </div>
            <div style="display:flex;gap:6px;flex-wrap:wrap;">
              <button type="button" class="btn btn-danger" data-ov-lock="60">Lock 1 hr</button>
              <button type="button" class="btn btn-danger" data-ov-lock="120">Lock 2 hrs</button>
              ${avail.override_mode && avail.override_mode !== "none" ? `<button type="button" class="btn" id="sched-clear-ov-btn">Clear Override</button>` : ""}
            </div>
          </div>
        </div>
      </section>

      <section class="card">
        <div class="row" style="margin-bottom:10px;">
          <div>
            <h2 style="margin:0;">Weekly Open-Hours Schedule</h2>
            <p class="sub" style="margin-top:4px;">Define when QuizRooms is open each day of the week (1–3 windows/day), or link a native Home Assistant <code>schedule.*</code> helper.</p>
          </div>
          <div style="display:flex;gap:8px;align-items:center;flex-wrap:wrap;">
            <span id="schedule-sync-badge" class="badge ${this._scheduleDirty ? "badge-warn" : "badge-ok"}">${this._scheduleDirty ? "Unsaved Changes" : "Synced"}</span>
            <button type="button" id="schedule-discard-btn" class="btn ${this._scheduleDirty ? "" : "hidden"}" ${this._scheduleDirty ? "" : "disabled"}>Discard</button>
            <button type="button" id="schedule-save-btn" class="btn btn-primary ${this._scheduleDirty ? "btn-dirty-pulse" : ""}">Save Schedule Settings</button>
          </div>
        </div>

        <div class="stage-grid">
          <div class="stage-box">
            <label class="check-lbl">
              <input type="checkbox" id="sched-enabled-chk" ${draft.schedule_enabled ? "checked" : ""} />
              <span>Enforce Automatic Open-Hours Schedule</span>
            </label>
            <label class="field-lbl">
              Schedule Source
              <select id="sched-source-sel">
                <option value="weekly" ${draft.schedule_source === "weekly" ? "selected" : ""}>Built-in Weekly Schedule (Mon–Sun)</option>
                <option value="ha_schedule" ${draft.schedule_source === "ha_schedule" ? "selected" : ""}>Home Assistant schedule.* Helper</option>
              </select>
            </label>
            ${
              draft.schedule_source === "ha_schedule"
                ? `<label class="field-lbl">
                    Linked Home Assistant Schedule Entity
                    <select id="sched-ha-entity-sel">
                      <option value="">-- Choose schedule.* helper --</option>
                      ${haSchedules
                        .map(
                          (h) => `<option value="${this._esc(h.entity_id)}" ${draft.ha_schedule_entity === h.entity_id ? "selected" : ""}>${this._esc(h.name)} (${this._esc(h.entity_id)} · ${this._esc(h.state)})</option>`
                        )
                        .join("")}
                    </select>
                    <span class="sub" style="margin-top:3px;">${haSchedules.length ? "QuizRooms listens in real time to this HA Schedule helper." : "No schedule.* helpers found yet. Create one under Settings → Devices & Services → Helpers → Schedule."}</span>
                  </label>`
                : ""
            }
          </div>

          <div class="stage-box">
            <strong>Daily Playtime Budget &amp; Closing Rules</strong>
            <label class="field-lbl">
              Daily Playtime Limit (minutes · 0 = Unlimited)
              <input type="number" id="sched-daily-limit-inp" min="0" max="720" step="5" value="${limitMin}" />
            </label>
            <div class="vol-presets">
              ${limitPresets
                .map(
                  ([val, lbl]) => `<button type="button" class="vol-preset-btn ${limitMin === val ? "active" : ""}" data-limit-preset="${val}">${lbl}</button>`
                )
                .join("")}
            </div>
            <label class="field-lbl">
              Closing Behavior
              <select id="sched-policy-sel">
                <option value="finish_current_game" ${draft.closing_policy === "finish_current_game" ? "selected" : ""}>Finish Current Game (Recommended)</option>
                <option value="close_immediately" ${draft.closing_policy === "close_immediately" ? "selected" : ""}>Close Immediately</option>
              </select>
            </label>
            <div style="display:grid;grid-template-columns:1fr 1fr;gap:8px;">
              <label class="field-lbl">
                Warning Lead (min)
                <input type="number" id="sched-warn-min-inp" min="0" max="30" step="1" value="${draft.closing_warning_minutes}" />
              </label>
              <label class="field-lbl">
                Max Grace Cap (min)
                <input type="number" id="sched-grace-min-inp" min="1" max="60" step="1" value="${draft.grace_max_minutes}" />
              </label>
            </div>
            <label class="field-lbl">
              Lockdown Scope
              <select id="sched-scope-sel">
                <option value="all" ${draft.lockdown_scope === "all" ? "selected" : ""}>All QuizRooms (/play &amp; /tv)</option>
                <option value="kids_only" ${draft.lockdown_scope === "kids_only" ? "selected" : ""}>Kids / Early Learner Mode Only</option>
              </select>
            </label>
            <label class="field-lbl">
              Custom Closed Message (optional · EN / العربية · max 160 chars)
              <input type="text" id="sched-msg-inp" maxlength="160" placeholder="e.g., Time for homework &amp; reading!" value="${this._esc(draft.custom_closed_message || "")}" />
            </label>
          </div>
        </div>

        ${
          draft.schedule_source === "weekly"
            ? `<div style="margin-top:14px;">
                <div class="row">
                  <strong>Per-Day Open Windows (Local Home Assistant Time)</strong>
                  <div style="display:flex;gap:6px;flex-wrap:wrap;">
                    <button type="button" class="btn" style="padding:5px 10px;font-size:0.76rem;" data-sched-preset="school_week">Preset: School Week</button>
                    <button type="button" class="btn" style="padding:5px 10px;font-size:0.76rem;" data-sched-preset="weekends_only">Preset: Weekends Only</button>
                    <button type="button" class="btn" style="padding:5px 10px;font-size:0.76rem;" data-sched-preset="daily_afternoon">Preset: Daily 15:00–19:00</button>
                    <button type="button" class="btn" style="padding:5px 10px;font-size:0.76rem;" data-sched-preset="copy_mon_weekdays">Copy Mon → Weekdays</button>
                    <button type="button" class="btn" style="padding:5px 10px;font-size:0.76rem;" data-sched-preset="copy_mon_all">Copy Mon → All</button>
                  </div>
                </div>
                <div class="week-grid">${weekRowsHtml}</div>
              </div>`
            : ""
        }
      </section>
    `;

    // Wire quick override buttons
    const toggleBtn = mount.querySelector("#sched-master-toggle-btn");
    if (toggleBtn) {
      toggleBtn.addEventListener("click", () => {
        this._scheduleOverrideAction({ action: "toggle_enabled", enabled: !draft.enabled }, toggleBtn);
      });
    }
    const resetBtn = mount.querySelector("#sched-reset-playtime-btn");
    if (resetBtn) {
      resetBtn.addEventListener("click", () => {
        this._scheduleOverrideAction({ action: "reset_daily_playtime" }, resetBtn);
      });
    }
    const clearOvBtn = mount.querySelector("#sched-clear-ov-btn");
    if (clearOvBtn) {
      clearOvBtn.addEventListener("click", () => {
        this._scheduleOverrideAction({ action: "clear_override" }, clearOvBtn);
      });
    }
    mount.querySelectorAll("[data-ov-bonus]").forEach((btn) => {
      btn.addEventListener("click", () => {
        this._scheduleOverrideAction({ action: "grant_bonus", minutes: Number(btn.dataset.ovBonus) }, btn);
      });
    });
    mount.querySelectorAll("[data-ov-lock]").forEach((btn) => {
      btn.addEventListener("click", () => {
        this._scheduleOverrideAction(
          { action: "lock_for", minutes: Number(btn.dataset.ovLock), custom_message: draft.custom_closed_message || "" },
          btn
        );
      });
    });

    // Wire Save / Discard
    const saveBtn = mount.querySelector("#schedule-save-btn");
    if (saveBtn) saveBtn.addEventListener("click", () => this._saveScheduleConfig(saveBtn));
    const discardBtn = mount.querySelector("#schedule-discard-btn");
    if (discardBtn) discardBtn.addEventListener("click", () => this._discardScheduleChanges());

    // Wire Schedule settings inputs
    const enChk = mount.querySelector("#sched-enabled-chk");
    if (enChk) enChk.addEventListener("change", () => { draft.schedule_enabled = enChk.checked; this._markScheduleDirty(); });

    const srcSel = mount.querySelector("#sched-source-sel");
    if (srcSel) {
      srcSel.addEventListener("change", () => {
        draft.schedule_source = srcSel.value;
        this._markScheduleDirty();
        this._renderScheduleSection(true);
      });
    }
    const haSel = mount.querySelector("#sched-ha-entity-sel");
    if (haSel) haSel.addEventListener("change", () => { draft.ha_schedule_entity = haSel.value; this._markScheduleDirty(); });

    const limInp = mount.querySelector("#sched-daily-limit-inp");
    if (limInp) {
      limInp.addEventListener("input", () => {
        draft.daily_limit_minutes = Math.max(0, Math.min(720, parseInt(limInp.value, 10) || 0));
        this._markScheduleDirty();
      });
    }
    mount.querySelectorAll("[data-limit-preset]").forEach((btn) => {
      btn.addEventListener("click", () => {
        draft.daily_limit_minutes = Number(btn.dataset.limitPreset);
        this._markScheduleDirty();
        this._renderScheduleSection(true);
      });
    });

    const polSel = mount.querySelector("#sched-policy-sel");
    if (polSel) polSel.addEventListener("change", () => { draft.closing_policy = polSel.value; this._markScheduleDirty(); });

    const warnInp = mount.querySelector("#sched-warn-min-inp");
    if (warnInp) {
      warnInp.addEventListener("input", () => {
        draft.closing_warning_minutes = Math.max(0, Math.min(30, parseInt(warnInp.value, 10) || 0));
        this._markScheduleDirty();
      });
    }
    const graceInp = mount.querySelector("#sched-grace-min-inp");
    if (graceInp) {
      graceInp.addEventListener("input", () => {
        draft.grace_max_minutes = Math.max(1, Math.min(60, parseInt(graceInp.value, 10) || 15));
        this._markScheduleDirty();
      });
    }
    const scopeSel = mount.querySelector("#sched-scope-sel");
    if (scopeSel) scopeSel.addEventListener("change", () => { draft.lockdown_scope = scopeSel.value; this._markScheduleDirty(); });

    const msgInp = mount.querySelector("#sched-msg-inp");
    if (msgInp) {
      msgInp.addEventListener("input", () => {
        draft.custom_closed_message = msgInp.value.slice(0, 160);
        this._markScheduleDirty();
      });
    }

    // Wire weekly presets
    mount.querySelectorAll("[data-sched-preset]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const p = btn.dataset.schedPreset;
        if (!draft.weekly) draft.weekly = {};
        if (p === "school_week") {
          ["mon", "tue", "wed", "thu"].forEach((d) => { draft.weekly[d] = { enabled: true, windows: [{ start: "16:00", end: "18:00" }] }; });
          draft.weekly.fri = { enabled: true, windows: [{ start: "15:00", end: "21:00" }] };
          draft.weekly.sat = { enabled: true, windows: [{ start: "10:00", end: "21:00" }] };
          draft.weekly.sun = { enabled: true, windows: [{ start: "10:00", end: "20:00" }] };
        } else if (p === "weekends_only") {
          ["mon", "tue", "wed", "thu"].forEach((d) => { draft.weekly[d] = { enabled: false, windows: [{ start: "16:00", end: "18:00" }] }; });
          draft.weekly.fri = { enabled: true, windows: [{ start: "15:00", end: "21:00" }] };
          draft.weekly.sat = { enabled: true, windows: [{ start: "10:00", end: "21:00" }] };
          draft.weekly.sun = { enabled: true, windows: [{ start: "10:00", end: "20:00" }] };
        } else if (p === "daily_afternoon") {
          ["mon", "tue", "wed", "thu", "fri", "sat", "sun"].forEach((d) => {
            draft.weekly[d] = { enabled: true, windows: [{ start: "15:00", end: "19:00" }] };
          });
        } else if (p === "copy_mon_weekdays" && draft.weekly.mon) {
          ["tue", "wed", "thu", "fri"].forEach((d) => {
            draft.weekly[d] = JSON.parse(JSON.stringify(draft.weekly.mon));
          });
        } else if (p === "copy_mon_all" && draft.weekly.mon) {
          ["tue", "wed", "thu", "fri", "sat", "sun"].forEach((d) => {
            draft.weekly[d] = JSON.parse(JSON.stringify(draft.weekly.mon));
          });
        }
        this._markScheduleDirty();
        this._renderScheduleSection(true);
      });
    });

    // Wire per-day toggles & windows
    mount.querySelectorAll("[data-sched-day-en]").forEach((chk) => {
      chk.addEventListener("change", () => {
        const dKey = chk.dataset.schedDayEn;
        if (!draft.weekly[dKey]) draft.weekly[dKey] = { enabled: true, windows: [{ start: "16:00", end: "19:00" }] };
        draft.weekly[dKey].enabled = chk.checked;
        if (chk.checked && (!draft.weekly[dKey].windows || !draft.weekly[dKey].windows.length)) {
          draft.weekly[dKey].windows = [{ start: "16:00", end: "19:00" }];
        }
        this._markScheduleDirty();
        this._renderScheduleSection(true);
      });
    });
    mount.querySelectorAll("[data-sched-time]").forEach((inp) => {
      inp.addEventListener("change", () => {
        const [dKey, idxStr, field] = inp.dataset.schedTime.split(":");
        const idx = parseInt(idxStr, 10);
        if (draft.weekly[dKey] && draft.weekly[dKey].windows[idx]) {
          draft.weekly[dKey].windows[idx][field] = inp.value;
          this._markScheduleDirty();
        }
      });
    });
    mount.querySelectorAll("[data-sched-add-win]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const dKey = btn.dataset.schedAddWin;
        if (!draft.weekly[dKey]) return;
        const wins = draft.weekly[dKey].windows || [];
        if (wins.length >= 3) return;
        wins.push({ start: "19:00", end: "20:30" });
        draft.weekly[dKey].windows = wins;
        this._markScheduleDirty();
        this._renderScheduleSection(true);
      });
    });
    mount.querySelectorAll("[data-sched-rm-win]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const [dKey, idxStr] = btn.dataset.schedRmWin.split(":");
        const idx = parseInt(idxStr, 10);
        if (draft.weekly[dKey] && Array.isArray(draft.weekly[dKey].windows) && draft.weekly[dKey].windows.length > 1) {
          draft.weekly[dKey].windows.splice(idx, 1);
          this._markScheduleDirty();
          this._renderScheduleSection(true);
        }
      });
    });
  }

  _renderPacksSection(force = false) {
    const mount = this.shadowRoot && this.shadowRoot.getElementById("admin-packs-mount");
    const st = this._state;
    if (!mount || !st) return;

    const packsSig = JSON.stringify((st.packs || []).map((p) => [p.pack_id, p.question_count, p.title, p.is_builtin])) + `|docs:${this._showDocs}`;
    if (!force && packsSig === this._lastPacksSig) return;
    this._lastPacksSig = packsSig;

    const allPacks = Array.isArray(st.packs) ? st.packs : [];
    const builtinCount = allPacks.filter((p) => p.is_builtin).length;
    const customCount = allPacks.length - builtinCount;
    const kidsCount = allPacks.filter((p) => p.audience === "kids").length;

    mount.innerHTML = `
      <section class="card">
        <div class="row" style="margin-bottom:12px;">
          <h2 style="margin:0;">Import Trivia Pack (.json or .zip)</h2>
          <div style="display:flex;gap:8px;flex-wrap:wrap;">
            <button id="download-template-btn" class="btn">Download Sample Pack Template (.json)</button>
            <button id="toggle-docs-btn" class="btn">${this._showDocs ? "Hide Format Docs" : "Format & ZIP Docs"}</button>
            <button id="reload-packs-btn" class="btn">Reload Packs</button>
          </div>
        </div>

        <div id="pack-dropzone" class="dropzone" tabindex="0">
          <strong>Drag &amp; drop a <code>.json</code> or <code>.zip</code> pack here, or click to browse</strong>
          <p class="sub" style="margin-top:6px;">
            Text-only packs: single <code>.json</code> · Photo/flag packs: <code>.zip</code> containing <code>pack.json</code> + <code>media/</code> (PNG, JPG, WebP, GIF, SVG · max 25 MB).
          </p>
          <input id="pack-file-input" type="file" accept=".json,.zip,application/json,application/zip" style="display:none;" />
        </div>

        <label style="display:inline-flex;align-items:center;gap:8px;margin-top:10px;font-size:0.86rem;font-weight:600;cursor:pointer;">
          <input id="overwrite-check" type="checkbox" ${this._overwrite ? "checked" : ""} />
          Overwrite existing custom pack if <code>pack_id</code> already exists
        </label>

        <div id="upload-status-mount"></div>

        ${
          this._showDocs
            ? `<div style="margin-top:14px;">
                <p class="sub"><strong>ZIP Layout:</strong> Put <code>pack.json</code> at the archive root (or inside one top-level folder) with an optional pack cover (<code>"cover": "media/cover.svg"</code>) and question images under <code>media/</code>. Set <code>"audience": "kids"</code> &amp; <code>"age_range": "3-6"</code> for Early Learner packs, or <code>"open_ended": true</code> for free-answer packs (like أتوبيس كومبليت) where <code>choices</code> are omitted and optional <code>"starts_with"</code> checks the starting letter.</p>
                <pre>{
  "pack_id": "custom_trivia",
  "title": "Family Movie Night",
  "category": "Entertainment",
  "audience": "general",
  "age_range": null,
  "cover": "media/cover.png",
  "open_ended": false,
  "language": "en",
  "rtl": false,
  "questions": [
    {
      "id": "q1",
      "prompt": "Who directed Inception?",
      "image": "media/scene.jpg",
      "choices": ["Christopher Nolan", "Denis Villeneuve", "Ridley Scott", "James Cameron"],
      "answer": "Christopher Nolan",
      "aliases": ["Nolan"],
      "difficulty": "easy",
      "explanation": "Released in 2010."
    }
  ]
}</pre>
              </div>`
            : ""
        }
      </section>

      <section class="card">
        <div class="pack-toolbar">
          <h2 style="margin:0;">Installed Trivia Packs (<span id="packs-visible-count">${allPacks.length}</span> / ${allPacks.length})</h2>
          <div class="pack-toolbar-controls">
            <input id="packs-search-input" type="search" class="light-filter-input pack-toolbar-search" placeholder="Search packs by title, ID, category, or age (e.g. 3-6)…" value="${this._esc(this._packSearch)}" />
            <div class="filter-pills" role="group" aria-label="Filter Packs">
              <button type="button" class="filter-pill ${this._packFilter === "all" ? "active" : ""}" data-pack-filter="all">All (${allPacks.length})</button>
              <button type="button" class="filter-pill ${this._packFilter === "builtin" ? "active" : ""}" data-pack-filter="builtin">Built-in (${builtinCount})</button>
              <button type="button" class="filter-pill ${this._packFilter === "custom" ? "active" : ""}" data-pack-filter="custom">Custom (${customCount})</button>
              <button type="button" class="filter-pill ${this._packFilter === "kids" ? "active" : ""}" data-pack-filter="kids">🧸 Early Learner (${kidsCount})</button>
            </div>
          </div>
        </div>
        <div id="admin-packs-age-filter" class="pack-age-filter-row hidden" role="group" aria-label="Filter Early Learner packs by age range"></div>
        <div id="admin-packs-list-mount"></div>
      </section>
    `;

    this._renderUploadStatus();
    this._renderInstalledPacksList();

    mount.querySelector("#download-template-btn").addEventListener("click", () => this._downloadTemplate());
    mount.querySelector("#reload-packs-btn").addEventListener("click", () => this._reloadPacks());
    mount.querySelector("#toggle-docs-btn").addEventListener("click", () => {
      this._showDocs = !this._showDocs;
      this._renderPacksSection(true);
    });

    const searchInput = mount.querySelector("#packs-search-input");
    if (searchInput) {
      searchInput.addEventListener("input", () => {
        this._packSearch = searchInput.value;
        this._renderInstalledPacksList();
      });
    }

    mount.querySelectorAll("[data-pack-filter]").forEach((btn) => {
      btn.addEventListener("click", () => {
        this._packFilter = btn.dataset.packFilter;
        if (this._packFilter !== "kids") this._packAgeFilter = "all";
        mount.querySelectorAll("[data-pack-filter]").forEach((b) => {
          b.classList.toggle("active", b.dataset.packFilter === this._packFilter);
        });
        this._renderInstalledPacksList();
      });
    });

    const ageFilterEl = mount.querySelector("#admin-packs-age-filter");
    if (ageFilterEl) {
      ageFilterEl.addEventListener("click", (e) => {
        const btn = e.target.closest("[data-admin-pack-age]");
        if (!btn) return;
        this._packAgeFilter = btn.dataset.adminPackAge || "all";
        this._renderInstalledPacksList();
      });
    }

    const overwriteEl = mount.querySelector("#overwrite-check");
    overwriteEl.addEventListener("change", () => { this._overwrite = overwriteEl.checked; });

    const dropzone = mount.querySelector("#pack-dropzone");
    const fileInput = mount.querySelector("#pack-file-input");
    dropzone.addEventListener("click", () => fileInput.click());
    dropzone.addEventListener("dragover", (e) => { e.preventDefault(); dropzone.classList.add("drag"); });
    dropzone.addEventListener("dragleave", () => dropzone.classList.remove("drag"));
    dropzone.addEventListener("drop", (e) => {
      e.preventDefault();
      dropzone.classList.remove("drag");
      const file = e.dataTransfer && e.dataTransfer.files && e.dataTransfer.files[0];
      if (file) this._uploadPack(file, this._overwrite);
    });
    fileInput.addEventListener("change", () => {
      const file = fileInput.files && fileInput.files[0];
      if (file) this._uploadPack(file, this._overwrite);
      fileInput.value = "";
    });
  }

  _renderInstalledPacksList() {
    const listMount = this.shadowRoot && this.shadowRoot.getElementById("admin-packs-list-mount");
    const countEl = this.shadowRoot && this.shadowRoot.getElementById("packs-visible-count");
    const st = this._state;
    if (!listMount || !st) return;

    const allPacks = st.packs || [];
    const ageBar = this.shadowRoot && this.shadowRoot.getElementById("admin-packs-age-filter");
    if (ageBar) {
      if (this._packFilter === "kids") {
        const ages = Array.from(
          new Set(
            allPacks
              .filter((p) => p.audience === "kids" && p.age_range)
              .map((p) => String(p.age_range).trim())
          )
        ).sort();
        if (ages.length > 1) {
          if (this._packAgeFilter !== "all" && !ages.includes(this._packAgeFilter)) {
            this._packAgeFilter = "all";
          }
          ageBar.classList.remove("hidden");
          ageBar.innerHTML =
            `<span class="sub" style="font-weight:800;">Age Range:</span>` +
            `<button type="button" class="pack-age-pill ${this._packAgeFilter === "all" ? "active" : ""}" data-admin-pack-age="all">All Ages</button>` +
            ages
              .map(
                (a) =>
                  `<button type="button" class="pack-age-pill ${this._packAgeFilter === a ? "active" : ""}" data-admin-pack-age="${this._esc(a)}">Ages ${this._esc(a.replace(/-/g, "–"))}</button>`
              )
              .join("");
        } else {
          ageBar.classList.add("hidden");
          ageBar.innerHTML = "";
        }
      } else {
        ageBar.classList.add("hidden");
        ageBar.innerHTML = "";
      }
    }

    const term = (this._packSearch || "").trim().toLowerCase();
    const activeAge = this._packFilter === "kids" ? (this._packAgeFilter || "all") : "all";
    const filtered = allPacks.filter((p) => {
      if (this._packFilter === "builtin" && !p.is_builtin) return false;
      if (this._packFilter === "custom" && p.is_builtin) return false;
      if (this._packFilter === "kids") {
        if (p.audience !== "kids") return false;
        if (activeAge !== "all" && String(p.age_range || "").trim() !== activeAge) return false;
      }
      if (!term) return true;
      return (
        String(p.title || "").toLowerCase().includes(term) ||
        String(p.pack_id || "").toLowerCase().includes(term) ||
        String(p.category || "").toLowerCase().includes(term) ||
        String(p.age_range || "").toLowerCase().includes(term) ||
        String(p.description || "").toLowerCase().includes(term) ||
        String(p.language || "").toLowerCase().includes(term)
      );
    });

    if (countEl) countEl.textContent = String(filtered.length);

    if (!filtered.length) {
      listMount.innerHTML = `<p class="sub">No trivia packs match your current filter.</p>`;
      return;
    }

    listMount.innerHTML = `<div class="packs-grid">${filtered
      .map((p) => {
        const d = p.difficulties || { easy: 0, medium: 0, hard: 0 };
        const isExpanded = this._expandedPackId === p.pack_id;
        let previewHtml = "";
        if (isExpanded) {
          if (this._loadingPreviewId === p.pack_id) {
            previewHtml = `<div class="pack-preview-drawer"><span class="sub">Loading sample questions…</span></div>`;
          } else {
            const cached = this._packPreviewCache[p.pack_id];
            if (!cached || cached.error) {
              previewHtml = `<div class="pack-preview-drawer"><span class="sub" style="color:var(--err);">${this._esc((cached && cached.error) || "Unable to load preview.")}</span></div>`;
            } else {
              const samples = Array.isArray(cached.sample_questions) ? cached.sample_questions : [];
              previewHtml = `
                <div class="pack-preview-drawer">
                  <div class="row">
                    <div style="display:flex;gap:6px;flex-wrap:wrap;align-items:center;">
                      <strong style="font-size:0.84rem;">Difficulty Breakdown:</strong>
                      <span class="diff-pill diff-easy">Easy: ${d.easy || 0}</span>
                      <span class="diff-pill diff-medium">Medium: ${d.medium || 0}</span>
                      <span class="diff-pill diff-hard">Hard: ${d.hard || 0}</span>
                    </div>
                    <span class="sub">
                      Showing ${samples.length} of ${cached.total_questions || p.question_count} questions${p.version ? ` · v${this._esc(p.version)}` : ""}${p.author ? ` · ${this._esc(p.author)}` : ""}
                    </span>
                  </div>
                  ${samples
                    .map((q) => {
                      const diffCls = q.difficulty === "easy" ? "diff-easy" : q.difficulty === "hard" ? "diff-hard" : "diff-medium";
                      return `
                      <div class="preview-q-item" dir="${q.rtl ? "rtl" : "auto"}">
                        <div style="display:flex;align-items:flex-start;gap:10px;">
                          ${q.media_url ? `<img src="${this._esc(q.media_url)}" alt="" class="preview-thumb" loading="lazy" decoding="async" />` : ""}
                          <div style="flex:1;min-width:0;">
                            <div style="display:flex;align-items:center;gap:6px;flex-wrap:wrap;margin-bottom:3px;">
                              <span class="diff-pill ${diffCls}">${this._esc(q.difficulty || "medium")}</span>
                              ${q.starts_with ? `<span class="badge">Starts with: ${this._esc(q.starts_with)}</span>` : ""}
                              <strong>${this._esc(q.prompt)}</strong>
                            </div>
                            <div class="sub">
                              ${q.open_ended ? "Rule:" : "Answer:"} <strong style="color:var(--ok);">${this._esc(q.answer)}</strong>
                              ${q.choices && q.choices.length ? ` · Choices: ${q.choices.map((c) => this._esc(c)).join(" | ")}` : ""}
                            </div>
                            ${q.choice_media_urls && q.choice_media_urls.some(Boolean)
                              ? `<div style="display:flex;gap:6px;flex-wrap:wrap;margin-top:6px;">${q.choice_media_urls
                                  .map((u, idx) => (u ? `<img src="${this._esc(u)}" alt="${this._esc((q.choices || [])[idx] || "")}" class="preview-thumb" style="width:42px;height:42px;" loading="lazy" decoding="async" />` : ""))
                                  .join("")}</div>`
                              : ""}
                          </div>
                        </div>
                      </div>`;
                    })
                    .join("")}
                </div>`;
            }
          }
        }

        const choiceStyleLabels = {
          image_grid: "🖼️ Picture Grid",
          color_swatch: "🎨 Color Swatches",
          large_glyph: "🔤 Big Glyphs",
        };
        const styleLbl = choiceStyleLabels[p.choice_style] || "";
        const agePretty = p.age_range ? String(p.age_range).trim().replace(/-/g, "–") : "";
        const catClean = String(p.category || "").trim();

        return `
          <div class="pack-card ${isExpanded ? "expanded" : ""}">
            <div class="pack-card-head">
              ${p.cover_url ? `<img src="${this._esc(p.cover_url)}" alt="" class="pack-thumb-lg" width="52" height="52" loading="lazy" decoding="async" />` : ""}
              <div class="pack-card-info">
                <div class="pack-card-title-row">
                  <strong class="pack-card-title" dir="auto" title="${this._esc(p.title)}">${this._esc(p.title)}</strong>
                  <span class="badge ${p.is_builtin ? "badge-ok" : "badge-warn"}" style="flex:none;">${p.is_builtin ? "Built-in" : "Custom"}</span>
                </div>
                <div class="pack-desc" dir="auto" title="${this._esc(p.description || "")}">${this._esc(p.description || "")}</div>
                <div class="pack-card-badges">
                  ${p.audience === "kids" ? `<span class="badge" style="color:var(--accent);border-color:var(--accent);flex:none;">🧸 Early Learner</span>` : ""}
                  ${agePretty ? `<span class="badge badge-age">${p.rtl ? `أعمار ${this._esc(agePretty)}` : `Ages ${this._esc(agePretty)}`}</span>` : ""}
                  ${p.open_ended ? `<span class="badge badge-warn" style="flex:none;">Open-Ended</span>` : ""}
                  ${catClean && catClean.toLowerCase() !== "general" ? `<span class="badge badge-cat pack-badge-trunc" dir="auto" title="${this._esc(catClean)}">${this._esc(catClean)}</span>` : ""}
                  ${styleLbl ? `<span class="badge pack-badge-trunc" title="${this._esc(styleLbl)}">${this._esc(styleLbl)}</span>` : ""}
                </div>
                <div class="pack-card-meta">
                  <span class="badge pack-badge-trunc" style="font-family:ui-monospace,monospace;" title="${this._esc(p.pack_id)}">${this._esc(p.pack_id)}</span>
                  <span class="badge" style="flex:none;">${p.question_count} Qs · ${this._esc(p.language.toUpperCase())}${p.rtl ? " · RTL" : ""}${p.has_media ? " · Media" : ""}</span>
                </div>
              </div>
            </div>
            <div class="pack-card-foot">
              <div style="display:flex;gap:5px;flex-wrap:wrap;align-items:center;">
                <span class="diff-pill diff-easy">E ${d.easy || 0}</span>
                <span class="diff-pill diff-medium">M ${d.medium || 0}</span>
                <span class="diff-pill diff-hard">H ${d.hard || 0}</span>
              </div>
              <div style="display:flex;gap:6px;flex-wrap:wrap;align-items:center;">
                <button type="button" class="btn" style="padding:6px 11px;font-size:0.8rem;" data-preview-pack="${this._esc(p.pack_id)}">${isExpanded ? "Hide Preview" : "Preview"}</button>
                ${p.is_builtin ? `<span class="sub" style="font-size:0.76rem;">Protected</span>` : `<button class="btn btn-danger" style="padding:6px 11px;font-size:0.8rem;" data-del-pack="${this._esc(p.pack_id)}">Delete</button>`}
              </div>
            </div>
            ${previewHtml}
          </div>`;
      })
      .join("")}</div>`;

    listMount.querySelectorAll("[data-preview-pack]").forEach((btn) => {
      btn.addEventListener("click", () => this._togglePackPreview(btn.dataset.previewPack));
    });
    listMount.querySelectorAll("[data-del-pack]").forEach((btn) => {
      btn.addEventListener("click", () => this._deletePack(btn.dataset.delPack));
    });
  }

  _renderUploadStatus() {
    const mount = this.shadowRoot && this.shadowRoot.getElementById("upload-status-mount");
    if (!mount) return;
    if (!this._uploadStatus) {
      mount.innerHTML = "";
      return;
    }
    const u = this._uploadStatus;
    const cls = u.ok === true ? "ok" : u.ok === false ? "err" : "";
    const list =
      u.details && u.details.length > 1
        ? `<ul style="margin:8px 0 0;padding-inline-start:18px;">${u.details.map((d) => `<li>${this._esc(d)}</li>`).join("")}</ul>`
        : "";
    const dupBtn =
      u.code === "duplicate_pack_id" && this._pendingFile
        ? `<div style="margin-top:10px;"><button id="force-overwrite-btn" class="btn btn-primary">Overwrite Existing Custom Pack</button></div>`
        : "";
    mount.innerHTML = `<div class="upload-box ${cls}"><strong>${this._esc(u.message)}</strong>${list}${dupBtn}</div>`;
    const forceBtn = this.shadowRoot.getElementById("force-overwrite-btn");
    if (forceBtn && this._pendingFile) {
      forceBtn.addEventListener("click", () => this._uploadPack(this._pendingFile, true));
    }
  }
}

customElements.define("quizrooms-admin-panel", QuizRoomsAdminPanel);
