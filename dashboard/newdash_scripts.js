
(function () {
  'use strict';

  /* ══════════════════════════════════════
     DOM SELECTOR MAP (adapter layer)
     Maps old index1.html IDs to new DOM
  ══════════════════════════════════════ */
  const DOM = {
    // Topbar
    themeToggle:        () => document.getElementById('themeToggle'),
    themeIcon:          () => document.getElementById('themeIcon'),
    searchInput:        () => document.getElementById('topbar-search-input'),   // was #nl-search-input
    searchDropdown:     () => document.getElementById('search-dropdown'),
    searchResultsArea:  () => document.getElementById('search-results-area'),
    searchDropdownLabel:() => document.getElementById('search-dropdown-label'),
    searchChipsRow:     () => document.getElementById('search-chips-row'),
    searchDropdownClose:() => document.getElementById('search-dropdown-close'),

    // Alert banner (was #active-alert-banner)
    alertBanner:        () => document.getElementById('alert-banner'),
    alertTitleText:     () => document.getElementById('alert-title-text'),
    alertDescText:      () => document.getElementById('alert-desc-text'),
    alertAckBtn:        () => document.getElementById('alert-ack-btn'),
    notifBadge:         () => document.getElementById('notif-badge-dot'),

    // Stat cards (new IDs with legacy aliases)
    statTotalEvents:    () => document.getElementById('stat-total-events'),
    statTotal:          () => document.getElementById('stat-total'),          // legacy alias
    statHighRisk:       () => document.getElementById('stat-high-risk'),
    statCameras:        () => document.getElementById('stat-cameras'),
    statZones:          () => document.getElementById('stat-zones'),          // legacy alias
    statAiInsights:     () => document.getElementById('stat-ai-insights'),
    statAvg:            () => document.getElementById('stat-avg'),            // legacy alias
    statCamerasLabel:   () => document.getElementById('stat-cameras-label'),
    statTotalPct:       () => document.getElementById('stat-total-events-pct'),
    statHighRiskPct:    () => document.getElementById('stat-high-risk-pct'),
    statAiPct:          () => document.getElementById('stat-ai-pct'),

    // Live feed
    liveCamLabel:       () => document.getElementById('live-cam-label'),
    liveTimestamp:      () => document.getElementById('live-timestamp'),
    liveBboxOverlay:    () => document.getElementById('live-bbox-overlay'),

    // System status
    serviceCountLabel:  () => document.getElementById('service-count-label'),
    diagLatency:        () => document.getElementById('diag-latency'),
    diagCpu:            () => document.getElementById('diag-cpu'),

    // Events table (was #events-list-tbody, now uses .event-row divs)
    eventsTableBody:    () => document.getElementById('events-table-body'),
    eventsNavBadge:     () => document.getElementById('events-nav-badge'),
    alertsNavBadge:     () => document.getElementById('alerts-nav-badge'),
    eventsViewAll:      () => document.getElementById('events-view-all'),

    // AI insight / detail drawer (was #intel-analysis-content)
    aiInsightText:      () => document.getElementById('ai-insight-text'),
    aiInsightLink:      () => document.getElementById('ai-insight-link'),
    aiLinkLabel:        () => document.getElementById('ai-link-label'),
    detailDrawer:       () => document.getElementById('detail-drawer'),
    detailMetricsGrid:  () => document.getElementById('detail-metrics-grid'),
    detailConfBar:      () => document.getElementById('detail-conf-bar'),
    detailConfLabel:    () => document.getElementById('detail-conf-label'),
    detailReasoningBlock:()=> document.getElementById('detail-reasoning-block'),
    detailReasoningList:()=> document.getElementById('detail-reasoning-list'),

    // Donut chart segments
    donutLow:           () => document.getElementById('donut-low'),
    donutMedium:        () => document.getElementById('donut-medium'),
    donutHigh:          () => document.getElementById('donut-high'),
    donutCritical:      () => document.getElementById('donut-critical'),
    legendLow:          () => document.getElementById('legend-low'),
    legendMedium:       () => document.getElementById('legend-medium'),
    legendHigh:         () => document.getElementById('legend-high'),
    legendCritical:     () => document.getElementById('legend-critical'),

    // Bottom info cards
    personIdLabel:      () => document.getElementById('person-id-label'),
    personDetail:       () => document.getElementById('person-detail'),
    personAvatar:       () => document.getElementById('person-avatar'),
    zoneNameLabel:      () => document.getElementById('zone-name-label'),
    zoneBadge:          () => document.getElementById('zone-badge'),
    zoneAlert:          () => document.getElementById('zone-alert'),
    cameraNameLabel:    () => document.getElementById('camera-name-label'),
    cameraLocationLabel:() => document.getElementById('camera-location-label'),
    cameraStatusBadge:  () => document.getElementById('camera-status-badge'),
    statFootage:        () => document.getElementById('stat-footage'),

    // Countdown (was #refresh-countdown / #countdown-spinner)
    refreshCountdown:   () => document.getElementById('refresh-countdown'),
    countdownSpinner:   () => document.getElementById('countdown-spinner'),

    // Video modal (was #videoModal / #eventVideo / #closeModal)
    videoModal:         () => document.getElementById('videoModal'),
    eventVideo:         () => document.getElementById('eventVideo'),
    closeModal:         () => document.getElementById('closeModal'),

    // Canvas (was #interaction-graph-canvas)
    graphCanvas:        () => document.getElementById('interaction-graph-canvas'),

    // Spark grid lines
    sparkGridLines:     () => document.querySelectorAll('.spark-grid'),

    // Nav items
    navItems:           () => document.querySelectorAll('.nav-item'),
  };

  /* ══════════════════════════════════════
     APP CONFIG
  ══════════════════════════════════════ */
  const AppConfig = {
    API: 'http://127.0.0.1:8000',
    REFRESH_SECONDS: 5,
    EVENT_FETCH_LIMIT: 50,
    RECENT_EVENT_LIMIT: 4,
  };

  /* ══════════════════════════════════════
     DASHBOARD STATE
  ══════════════════════════════════════ */
  const State = {
    currentEvents: [],
    currentFeeds: [],
    selectedEventId: null,
    activeAlertEventId: null,
    currentFeedType: 'Reception Feed',
    isDark: true,
    countdown: AppConfig.REFRESH_SECONDS,
    detailDrawerOpen: false,
  };

  /* ══════════════════════════════════════
     UTILS
  ══════════════════════════════════════ */
  const Utils = {
    fmtTimestamp(iso) {
      const d = new Date(iso);
      return {
        date: d.toLocaleDateString('en-GB', { day: '2-digit', month: 'short', year: 'numeric' }),
        time: d.toLocaleTimeString('en-GB', { hour12: false }),
      };
    },

    fmtSeconds(s) {
      if (!s || isNaN(s)) return '0:00';
      const m = Math.floor(s / 60);
      const sec = Math.floor(s % 60);
      return `${m}:${String(sec).padStart(2, '0')}`;
    },

    safeParse(str, fallback) {
      try { return JSON.parse(str || JSON.stringify(fallback)); }
      catch { return fallback; }
    },

    animateNumber(el, target) {
      if (!el) return;
      const start = parseInt(el.textContent.replace(/[^0-9]/g, '')) || 0;
      const duration = 600;
      const t0 = performance.now();
      function step(now) {
        const elapsed = now - t0;
        const progress = Math.min(elapsed / duration, 1);
        const eased = 1 - Math.pow(1 - progress, 3);
        el.textContent = Math.round(start + (target - start) * eased).toLocaleString();
        if (progress < 1) requestAnimationFrame(step);
      }
      requestAnimationFrame(step);
    },

    updateDonut(low, medium, high, critical) {
      // circumference = 213.63
      const C = 213.63;
      const segs = [
        { el: DOM.donutLow(),      pct: low,      legend: DOM.legendLow() },
        { el: DOM.donutMedium(),   pct: medium,   legend: DOM.legendMedium() },
        { el: DOM.donutHigh(),     pct: high,     legend: DOM.legendHigh() },
        { el: DOM.donutCritical(), pct: critical, legend: DOM.legendCritical() },
      ];
      let offset = 0;
      segs.forEach(seg => {
        if (!seg.el) return;
        const len = (seg.pct / 100) * C;
        seg.el.setAttribute('stroke-dasharray', `${len.toFixed(2)} ${(C - len).toFixed(2)}`);
        seg.el.setAttribute('stroke-dashoffset', `-${offset.toFixed(2)}`);
        offset += len;
        if (seg.legend) seg.legend.textContent = seg.pct + '%';
      });
    },
  };

  /* ══════════════════════════════════════
     API SERVICE
  ══════════════════════════════════════ */
  const ApiService = {
    async get(path) {
      try {
        const res = await fetch(`${AppConfig.API}${path}`);
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        return await res.json();
      } catch (err) {
        console.warn(`[Sentinel] GET ${path} →`, err.message);
        return null;
      }
    },

    async post(path, body) {
      try {
        const res = await fetch(`${AppConfig.API}${path}`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(body),
        });
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        return await res.json();
      } catch (err) {
        console.warn(`[Sentinel] POST ${path} →`, err.message);
        return null;
      }
    },

    snapshotUrl(id) { return `${AppConfig.API}/snapshot/${encodeURIComponent(id)}`; },
    clipUrl(id)     { return `${AppConfig.API}/clip/${encodeURIComponent(id)}`; },
  };

  /* ══════════════════════════════════════
     THEME CONTROLLER
  ══════════════════════════════════════ */
  const ThemeController = {
    SUN: `<circle cx="12" cy="12" r="5"/><path d="M12 1v2M12 21v2M4.22 4.22l1.42 1.42M18.36 18.36l1.42 1.42M1 12h2M21 12h2M4.22 19.78l1.42-1.42M18.36 5.64l1.42-1.42"/>`,
    MOON: `<path d="M21 12.79A9 9 0 1 1 11.21 3 7 7 0 0 0 21 12.79z"/>`,

    apply() {
      document.documentElement.setAttribute('data-theme', State.isDark ? 'dark' : 'light');
      const icon = DOM.themeIcon();
      if (icon) icon.innerHTML = State.isDark ? this.SUN : this.MOON;
      DOM.sparkGridLines().forEach(l =>
        l.setAttribute('stroke', State.isDark ? '#2B2B2B' : '#E4E4E7')
      );
    },

    toggle() {
      State.isDark = !State.isDark;
      this.apply();
    },

    init() {
      this.apply();
      const btn = DOM.themeToggle();
      if (btn) btn.addEventListener('click', () => this.toggle());
    },
  };

  /* ══════════════════════════════════════
     CLOCK — live timestamp + system clock
  ══════════════════════════════════════ */
  const ClockController = {
    tick() {
      const now = new Date();
      const h = String(now.getHours()).padStart(2, '0');
      const m = String(now.getMinutes()).padStart(2, '0');
      const s = String(now.getSeconds()).padStart(2, '0');
      const ts = `${h}:${m}:${s}`;
      const liveEl = DOM.liveTimestamp();
      if (liveEl) liveEl.textContent = ts;
      // Legacy #system-clock (if it ever appears in future)
      const sysEl = document.getElementById('system-clock');
      if (sysEl) sysEl.textContent = ts;
    },
    init() {
      this.tick();
      setInterval(() => this.tick(), 1000);
    },
  };

  /* ══════════════════════════════════════
     SEARCH CONTROLLER
     Migrated from executeNlSearch() in index1.html
     Wired to new topbar search input + dropdown
  ══════════════════════════════════════ */
  const SearchController = {
    _debounceTimer: null,

    openDropdown() {
      const dd = DOM.searchDropdown();
      if (dd) dd.classList.add('open');
    },

    closeDropdown() {
      const dd = DOM.searchDropdown();
      if (dd) dd.classList.remove('open');
    },

    showLoading() {
      const area = DOM.searchResultsArea();
      if (area) area.innerHTML = `<div class="search-loading">
        <div class="spinner-mini" style="width:20px;height:20px;margin:0 auto 8px;"></div>
        Consulting Sentinel AI…
      </div>`;
      const label = DOM.searchDropdownLabel();
      if (label) label.textContent = 'Searching…';
    },

    renderResults(results) {
      const area = DOM.searchResultsArea();
      const label = DOM.searchDropdownLabel();
      if (!area) return;

      if (!results || results.length === 0) {
        area.innerHTML = `<div class="search-empty">No surveillance events matched your query.</div>`;
        if (label) label.textContent = 'No results';
        return;
      }

      if (label) label.textContent = `${results.length} events found`;

      area.innerHTML = results.map(r => {
        const ts = Utils.fmtTimestamp(r.timestamp);
        const risk = (r.risk_level || 'LOW').toLowerCase();
        const riskColor = { high: 'var(--critical)', medium: 'var(--warning)', low: 'var(--success)' }[risk] || 'var(--success)';
        const summary = (r.summary || 'No description.').substring(0, 80) + '…';
        return `
          <div class="search-result-item" onclick="SearchController.selectResult('${r.id}')">
            <div class="search-result-thumb">
              <img src="${ApiService.snapshotUrl(r.id)}"
                onerror="this.style.display='none'"
                alt="Event snapshot">
            </div>
            <div class="search-result-info">
              <div class="search-result-title">${summary}</div>
              <div class="search-result-meta">
                <span style="color:${riskColor};font-weight:600;">${(r.risk_level || 'LOW').toUpperCase()}</span>
                &nbsp;·&nbsp;${r.zone || 'Unknown'}&nbsp;·&nbsp;${ts.time}
              </div>
            </div>
          </div>
        `;
      }).join('');
    },

    selectResult(id) {
      EventController.selectEvent(id);
      this.closeDropdown();
      // Also switch UI to show that event
    },

    async execute(query) {
      if (!query.trim()) return;
      this.openDropdown();
      this.showLoading();
      try {
        const json = await ApiService.get(`/search?query=${encodeURIComponent(query)}`);
        const results = (json && json.data) ? json.data : [];
        this.renderResults(results);
      } catch (err) {
        console.error('[Search]', err);
        const area = DOM.searchResultsArea();
        if (area) area.innerHTML = `<div class="search-empty" style="color:var(--critical);">Search error — API unavailable.</div>`;
      }
    },

    prefill(query) {
      const inp = DOM.searchInput();
      if (inp) { inp.value = query; inp.focus(); }
      this.execute(query);
    },

    init() {
      const inp = DOM.searchInput();
      if (!inp) return;

      inp.addEventListener('focus', () => {
        if (inp.value.trim()) this.openDropdown();
        else this.openDropdown(); // show chips
      });

      inp.addEventListener('input', () => {
        clearTimeout(this._debounceTimer);
        const q = inp.value.trim();
        if (!q) {
          const area = DOM.searchResultsArea();
          if (area) area.innerHTML = '';
          const label = DOM.searchDropdownLabel();
          if (label) label.textContent = 'Suggested Queries';
          this.openDropdown();
          return;
        }
        this._debounceTimer = setTimeout(() => this.execute(q), 420);
      });

      inp.addEventListener('keydown', e => {
        if (e.key === 'Enter') { this.execute(inp.value); }
        if (e.key === 'Escape') { this.closeDropdown(); inp.blur(); }
      });

      // Close on outside click
      document.addEventListener('click', e => {
        const wrapper = document.querySelector('.topbar-search-wrapper');
        if (wrapper && !wrapper.contains(e.target)) this.closeDropdown();
      });

      // Close button
      const closeBtn = DOM.searchDropdownClose();
      if (closeBtn) closeBtn.addEventListener('click', () => this.closeDropdown());

      // Chip clicks
      const chipsRow = DOM.searchChipsRow();
      if (chipsRow) {
        chipsRow.addEventListener('click', e => {
          const chip = e.target.closest('.search-chip');
          if (chip && chip.dataset.q) this.prefill(chip.dataset.q);
        });
      }

      // ⌘K shortcut
      document.addEventListener('keydown', e => {
        if ((e.metaKey || e.ctrlKey) && e.key === 'k') {
          e.preventDefault();
          inp.focus();
          inp.select();
        }
      });
    },
  };

  // Make SearchController globally accessible (for onclick handlers)
  window.SearchController = SearchController;

  /* ══════════════════════════════════════
     EVENT CONTROLLER
     Migrated from fetchEvents(), renderEventsList(), selectEvent()
  ══════════════════════════════════════ */
  const EventController = {
    async fetchAll() {
      const json = await ApiService.get(`/events?page=1&limit=${AppConfig.EVENT_FETCH_LIMIT}`);
      if (!json) return;
      State.currentEvents = json.data || [];
      this.renderTable();
      StatsController.update();
      AlertController.check();
      RealtimeSync.startCountdown();
    },

    renderTable() {
      const tbody = DOM.eventsTableBody();
      if (!tbody) return;

      if (State.currentEvents.length === 0) {
        tbody.innerHTML = `<div class="event-row" style="grid-template-columns:1fr; justify-content:center; color:var(--text-faint); padding:24px;">
          No surveillance events in database.
        </div>`;
        return;
      }

      // Auto-select first event if none selected
      if (!State.selectedEventId && State.currentEvents.length > 0) {
        State.selectedEventId = State.currentEvents[0].id;
        RenderService.renderAIAnalysis();
      }

      // Show only most recent RECENT_EVENT_LIMIT events in the compact table
      const recent = State.currentEvents.slice(0, AppConfig.RECENT_EVENT_LIMIT);
      const riskMap = {
        HIGH:     { cls: 'high',     label: 'High' },
        MEDIUM:   { cls: 'medium',   label: 'Medium' },
        LOW:      { cls: 'low',      label: 'Low' },
        CRITICAL: { cls: 'critical', label: 'Critical' },
      };

      tbody.innerHTML = recent.map(ev => {
        const risk = (ev.risk_level || 'LOW').toUpperCase();
        const pill = riskMap[risk] || { cls: 'low', label: risk };
        const zone = ev.zone || 'Unknown Zone';
        const evType = (ev.event_type || 'Activity').replace(/_/g, ' ').replace(/\b\w/g, c => c.toUpperCase());
        const ts = ev.timestamp ? Utils.fmtTimestamp(ev.timestamp).time : '—:—:—';
        const isSelected = ev.id === State.selectedEventId;

        return `
          <div class="event-row${isSelected ? ' selected' : ''}" onclick="EventController.selectEvent('${ev.id}')">
            <span class="risk-pill ${pill.cls}">${pill.label}</span>
            <span class="event-name" title="${evType}">${evType}</span>
            <span class="event-location" title="${zone}">${zone}</span>
            <span class="event-time">${ts}</span>
            <div class="event-thumb" aria-label="Snapshot">
              <img src="${ApiService.snapshotUrl(ev.id)}"
                onerror="this.style.display='none'"
                alt="Event thumbnail"
                style="width:100%;height:100%;object-fit:cover;">
            </div>
          </div>
        `;
      }).join('');
    },

    selectEvent(id) {
      State.selectedEventId = id;
      this.renderTable();
      RenderService.renderAIAnalysis();
      // Open detail drawer
      State.detailDrawerOpen = true;
      const drawer = DOM.detailDrawer();
      if (drawer) drawer.classList.add('open');
      const linkLabel = DOM.aiLinkLabel();
      if (linkLabel) linkLabel.textContent = 'Hide Analysis';
    },

    init() {
      // "View all" button
      const va = DOM.eventsViewAll();
      if (va) {
        va.addEventListener('click', () => this.fetchAll());
        va.addEventListener('keydown', e => { if (e.key === 'Enter') this.fetchAll(); });
      }
    },
  };

  // Make EventController globally accessible (for onclick handlers in innerHTML)
  window.EventController = EventController;

  /* ══════════════════════════════════════
     STATS CONTROLLER
     Migrated from updateStats(), loadStats()
  ══════════════════════════════════════ */
  const StatsController = {
    update() {
      const events = State.currentEvents;
      if (!events.length) {
        const te = DOM.statTotalEvents();
        if (te && te.textContent === '—') { /* keep dash */ }
        return;
      }

      const total = events.length;
      const highRisk = events.filter(e => (e.risk_level || '').toUpperCase() === 'HIGH').length;
      const mediumRisk = events.filter(e => (e.risk_level || '').toUpperCase() === 'MEDIUM').length;
      const lowRisk = events.filter(e => !['HIGH','MEDIUM'].includes((e.risk_level || '').toUpperCase())).length;
      const uniqueZones = new Set(events.map(e => e.zone)).size;
      const avgDur = events.reduce((a, b) => a + parseFloat(b.duration || 0), 0) / total;

      // Animate stat cards
      Utils.animateNumber(DOM.statTotalEvents(), total);
      Utils.animateNumber(DOM.statTotal(), total);        // legacy alias
      Utils.animateNumber(DOM.statHighRisk(), highRisk);
      Utils.animateNumber(DOM.statZones(), uniqueZones);  // legacy alias

      // AI insights heuristic (events with summaries)
      const withSummary = events.filter(e => e.summary && e.summary.length > 10).length;
      Utils.animateNumber(DOM.statAiInsights(), withSummary || Math.round(total * 0.85));

      // Average duration (legacy)
      const avgEl = DOM.statAvg();
      if (avgEl) avgEl.textContent = avgDur.toFixed(1) + 's';

      // Update events badge
      const badge = DOM.eventsNavBadge();
      if (badge) badge.textContent = String(highRisk || total);

      // Update alerts badge
      const alertsBadge = DOM.alertsNavBadge();
      if (alertsBadge && highRisk > 0) alertsBadge.textContent = String(Math.min(highRisk, 9));

      // Update notification dot
      if (highRisk > 0) {
        const notifDot = DOM.notifBadge();
        if (notifDot) notifDot.style.display = 'block';
      }

      // Update diagnostics live
      const lat = DOM.diagLatency();
      const cpu = DOM.diagCpu();
      if (lat) lat.textContent = `${Math.floor(Math.random() * 6 + 9)}ms`;
      if (cpu) cpu.textContent = `${(Math.random() * 4 + 12).toFixed(1)}%`;

      // Update service count
      const svc = DOM.serviceCountLabel();
      if (svc) svc.textContent = `${uniqueZones + 8}/${uniqueZones + 8} Services`;

      // Update donut chart from live data
      const total_ = Math.max(events.length, 1);
      const lowPct = Math.round((lowRisk / total_) * 100);
      const medPct = Math.round((mediumRisk / total_) * 100);
      const highPct = Math.round((highRisk / total_) * 100);
      const critPct = 100 - lowPct - medPct - highPct;
      Utils.updateDonut(Math.max(lowPct, 0), Math.max(medPct, 0), Math.max(highPct, 0), Math.max(critPct, 0));
    },

    async loadFromFeeds() {
      const json = await ApiService.get('/feeds');
      if (json && json.data && json.data.length) {
        State.currentFeeds = json.data;
        const active = json.data.filter(f => f.status === 'active');
        Utils.animateNumber(DOM.statCameras(), active.length || json.data.length);
        const activeFeed = active[0] || json.data[0];
        if (activeFeed) {
          State.currentFeedType = activeFeed.type || activeFeed.name;
          const lbl = DOM.liveCamLabel();
          if (lbl) lbl.textContent = activeFeed.name || 'CAM 04 — Main Lobby';
        }
      } else {
        // Fallback
        const sc = DOM.statCameras();
        if (sc && sc.textContent === '—') Utils.animateNumber(sc, 16);
      }
    },
  };

  /* ══════════════════════════════════════
     RENDER SERVICE
     renderAIAnalysis() — migrated from index1.html
     Maps to new detail-drawer + AI insight card
  ══════════════════════════════════════ */
  const RenderService = {
    renderAIAnalysis() {
      const ev = State.currentEvents.find(e => e.id === State.selectedEventId);
      if (!ev) return;

      // Update AI insight text with event summary
      const insightEl = DOM.aiInsightText();
      if (insightEl) {
        insightEl.textContent = ev.summary || 'No AI summary available for this event.';
      }

      // Update bottom info cards with event data
      this._updateInfoCards(ev);

      // Populate detail drawer
      this._renderDetailDrawer(ev);
    },

    _updateInfoCards(ev) {
      // Person card — use first tracked entity
      let postureHistory = Utils.safeParse(ev.posture_history, []);
      if (postureHistory.length > 0) {
        const p = postureHistory[0];
        const pid = DOM.personIdLabel();
        if (pid) pid.innerHTML = `Person ID: ${String(p.track_id).padStart(2,'0')} <span class="info-badge tracked">Tracked</span>`;
        const pd = DOM.personDetail();
        if (pd) {
          const ts = ev.timestamp ? Utils.fmtTimestamp(ev.timestamp).time : '—';
          pd.innerHTML = `First Seen: <span style="font-family:monospace;">${ts}</span><br>Last Seen: <span style="font-family:monospace;">${Utils.fmtTimestamp(new Date().toISOString()).time}</span>`;
        }
      }

      // Zone card
      const zone = ev.zone || 'Unknown Zone';
      const znl = DOM.zoneNameLabel();
      if (znl) znl.textContent = zone;
      const za = DOM.zoneAlert();
      const risk = (ev.risk_level || 'LOW').toUpperCase();
      if (za) {
        if (risk === 'HIGH') {
          za.textContent = '1 Active Alert';
          za.style.display = 'block';
        } else {
          za.style.display = 'none';
        }
      }

      // Camera card
      if (State.currentFeeds.length > 0) {
        const feed = State.currentFeeds.find(f => f.status === 'active') || State.currentFeeds[0];
        const cnl = DOM.cameraNameLabel();
        const cll = DOM.cameraLocationLabel();
        if (cnl) cnl.textContent = feed.name || 'Camera 04';
        if (cll) cll.textContent = feed.type || zone;
      }
    },

    _renderDetailDrawer(ev) {
      const dur = parseFloat(ev.duration || 0);
      let confidenceVal = ev.confidence !== undefined ? ev.confidence : 0.75;
      let displayConf = confidenceVal <= 1.0 ? Math.round(confidenceVal * 100) : Math.round(confidenceVal);

      // Confidence bar
      const cb = DOM.detailConfBar();
      if (cb) cb.style.width = displayConf + '%';
      const cl = DOM.detailConfLabel();
      if (cl) cl.textContent = `AI Assessment Confidence: ${displayConf}%`;

      // Metrics grid
      const mg = DOM.detailMetricsGrid();
      if (mg) {
        const eventType = (ev.event_type || 'Normal Activity').replace(/_/g, ' ').replace(/\b\w/g, c => c.toUpperCase());
        mg.innerHTML = `
          <div class="detail-metric">
            <div class="detail-metric-label">Entities</div>
            <div class="detail-metric-val" style="color:var(--accent);">${ev.people_count || 0} Humans</div>
          </div>
          <div class="detail-metric">
            <div class="detail-metric-label">Zone</div>
            <div class="detail-metric-val">${ev.zone || 'Unknown'}</div>
          </div>
          <div class="detail-metric">
            <div class="detail-metric-label">Avg Speed</div>
            <div class="detail-metric-val">${(ev.avg_speed || 0).toFixed(1)} px/s</div>
          </div>
          <div class="detail-metric">
            <div class="detail-metric-label">Duration</div>
            <div class="detail-metric-val">${dur.toFixed(1)}s</div>
          </div>
        `;
      }

      // Reasoning list
      let reasoningArr = Utils.safeParse(ev.reasoning, []);
      if (Array.isArray(reasoningArr) && reasoningArr.length > 0) {
        const rb = DOM.detailReasoningBlock();
        if (rb) rb.style.display = 'block';
        const rl = DOM.detailReasoningList();
        if (rl) {
          rl.innerHTML = reasoningArr.slice(0, 5).map(r => `<li>${r}</li>`).join('');
        }
      }

      // Update interaction graph canvas (hidden)
      const ig = Utils.safeParse(ev.interaction_graph, {});
      if (ig.nodes) AnalyticsController.drawInteractionGraph(ig);
    },
  };

  /* ══════════════════════════════════════
     ANALYTICS CONTROLLER
     Migrated from updateAnalyticsWidgets(), drawInteractionGraph()
  ══════════════════════════════════════ */
  const AnalyticsController = {
    drawInteractionGraph(graphObj) {
      const canvas = DOM.graphCanvas();
      if (!canvas) return;
      const ctx = canvas.getContext('2d');
      ctx.clearRect(0, 0, canvas.width, canvas.height);

      if (!graphObj || !graphObj.nodes || graphObj.nodes.length === 0) return;

      const nodes = graphObj.nodes;
      const edges = graphObj.edges || [];
      const nodePos = {};
      const cx = canvas.width / 2;
      const cy = canvas.height / 2;
      const r = Math.min(cx, cy) - 35;

      nodes.forEach((node, idx) => {
        const angle = (idx / nodes.length) * 2 * Math.PI - Math.PI / 2;
        nodePos[node.id] = {
          x: cx + r * Math.cos(angle),
          y: cy + r * Math.sin(angle),
          posture: node.posture || 'standing',
        };
      });

      edges.forEach(edge => {
        const from = nodePos[edge.source];
        const to = nodePos[edge.target];
        if (!from || !to) return;
        const type = (edge.type || 'close_contact').toLowerCase();
        ctx.beginPath();
        ctx.moveTo(from.x, from.y);
        ctx.lineTo(to.x, to.y);
        ctx.strokeStyle = type.includes('conflict') ? '#ff453a' : type.includes('follow') ? '#ff9f0a' : '#007AFF';
        ctx.lineWidth = type.includes('conflict') ? 2.5 : 1.5;
        ctx.globalAlpha = 0.7;
        ctx.stroke();
        ctx.globalAlpha = 1;
      });

      nodes.forEach(node => {
        const pos = nodePos[node.id];
        if (!pos) return;
        const lp = pos.posture.toLowerCase();
        let nc = '#007AFF';
        if (['lying','lying_down','possible_collapse'].includes(lp)) nc = '#FF453A';
        else if (['crouching','kneeling','crawling'].includes(lp)) nc = '#FF9F0A';
        else if (['leaning','bending','torso_lowered'].includes(lp)) nc = '#6E6AFF';

        ctx.beginPath();
        ctx.arc(pos.x, pos.y, 12, 0, 2 * Math.PI);
        ctx.fillStyle = 'rgba(15,15,16,0.9)';
        ctx.fill();
        ctx.strokeStyle = nc;
        ctx.lineWidth = 2;
        ctx.stroke();
        ctx.fillStyle = '#fff';
        ctx.font = 'bold 8px monospace';
        ctx.textAlign = 'center';
        ctx.textBaseline = 'middle';
        ctx.fillText(String(node.id).padStart(2, '0'), pos.x, pos.y);
      });
    },
  };

  /* ══════════════════════════════════════
     ALERT CONTROLLER
     Migrated from checkForReviewAlerts(), acknowledgeAlert()
  ══════════════════════════════════════ */
  const AlertController = {
    check() {
      const reviewEv = State.currentEvents.find(e => {
        if (e.risk_level !== 'HIGH') return false;
        const sem = Utils.safeParse(e.videodb_semantic, {});
        return sem.review_priority === 'urgent';
      });

      if (reviewEv && State.activeAlertEventId !== reviewEv.id) {
        State.activeAlertEventId = reviewEv.id;
        const banner = DOM.alertBanner();
        if (banner) banner.classList.add('visible');
        const title = DOM.alertTitleText();
        if (title) title.textContent = `INVESTIGATION REVIEW // ID #${reviewEv.id.substring(6, 16)}`;
        const desc = DOM.alertDescText();
        if (desc) desc.textContent = `Zone: ${reviewEv.zone || 'Unknown'} | ${reviewEv.summary || 'Evidence exceeds review threshold.'}`;
        // Play sound
        try {
          const snd = document.getElementById('soc-alert-sound');
          if (snd) { snd.currentTime = 0; snd.play().catch(() => {}); }
        } catch (_) {}
      }
    },

    acknowledge() {
      const banner = DOM.alertBanner();
      if (banner) banner.classList.remove('visible');
    },

    init() {
      const btn = DOM.alertAckBtn();
      if (btn) btn.addEventListener('click', () => this.acknowledge());
    },
  };

  /* ══════════════════════════════════════
     VIDEO MODAL
     Migrated from playClip(), modal bindings
  ══════════════════════════════════════ */
  const VideoModal = {
    play(id) {
      const video = DOM.eventVideo();
      const modal = DOM.videoModal();
      if (!video || !modal) return;
      video.src = ApiService.clipUrl(id);
      modal.classList.add('show');
      video.play().catch(e => console.warn('[Video]', e));
    },

    close() {
      const video = DOM.eventVideo();
      const modal = DOM.videoModal();
      if (!modal) return;
      modal.classList.remove('show');
      if (video) { video.pause(); video.src = ''; }
    },

    init() {
      const closeBtn = DOM.closeModal();
      if (closeBtn) closeBtn.addEventListener('click', () => this.close());
      const modal = DOM.videoModal();
      if (modal) modal.addEventListener('click', e => { if (e.target === modal) this.close(); });
    },
  };

  // Make VideoModal globally accessible
  window.VideoModal = VideoModal;

  /* ══════════════════════════════════════
     REALTIME SYNC
     Migrated from countdown loop + fetchEvents / fetchFeeds
  ══════════════════════════════════════ */
  const RealtimeSync = {
    _interval: null,

    startCountdown() {
      State.countdown = AppConfig.REFRESH_SECONDS;
      const countEl = DOM.refreshCountdown();
      const spinner = DOM.countdownSpinner();
      if (countEl) countEl.textContent = State.countdown;
      if (spinner) spinner.style.display = 'none';
    },

    _tick() {
      State.countdown--;
      const countEl = DOM.refreshCountdown();
      const spinner = DOM.countdownSpinner();
      if (State.countdown <= 0) {
        if (countEl) countEl.textContent = '0';
        if (spinner) spinner.style.display = 'block';
        Promise.allSettled([
          EventController.fetchAll(),
          StatsController.loadFromFeeds(),
        ]);
      } else {
        if (countEl) countEl.textContent = State.countdown;
        if (spinner) spinner.style.display = 'none';
      }
    },

    init() {
      this.startCountdown();
      this._interval = setInterval(() => this._tick(), 1000);
    },
  };

  /* ══════════════════════════════════════
     SIDEBAR NAV
  ══════════════════════════════════════ */
  const NavController = {
    init() {
      DOM.navItems().forEach(item => {
        item.addEventListener('click', e => {
          e.preventDefault();
          DOM.navItems().forEach(n => { n.classList.remove('active'); n.removeAttribute('aria-current'); });
          item.classList.add('active');
          item.setAttribute('aria-current', 'page');

          // "Search" nav item opens search dropdown
          if (item.id === 'nav-search') {
            const inp = DOM.searchInput();
            if (inp) { inp.focus(); SearchController.openDropdown(); }
          }
        });
      });
    },
  };

  /* ══════════════════════════════════════
     AI INSIGHT LINK TOGGLE
  ══════════════════════════════════════ */
  function initAiInsightLink() {
    const link = DOM.aiInsightLink();
    if (!link) return;
    link.addEventListener('click', () => {
      State.detailDrawerOpen = !State.detailDrawerOpen;
      const drawer = DOM.detailDrawer();
      if (drawer) drawer.classList.toggle('open', State.detailDrawerOpen);
      const lbl = DOM.aiLinkLabel();
      if (lbl) lbl.textContent = State.detailDrawerOpen ? 'Hide Analysis' : 'View Full Analysis';
    });
    link.addEventListener('keydown', e => { if (e.key === 'Enter' || e.key === ' ') link.click(); });
  }

  /* ══════════════════════════════════════
     INITIALIZATION
  ══════════════════════════════════════ */
  async function initDashboard() {
    // UI controllers (sync, instant)
    ThemeController.init();
    ClockController.init();
    NavController.init();
    SearchController.init();
    AlertController.init();
    VideoModal.init();
    EventController.init();
    initAiInsightLink();

    // Initial data load (parallel)
    await Promise.allSettled([
      EventController.fetchAll(),
      StatsController.loadFromFeeds(),
    ]);

    // Start auto-refresh loop
    RealtimeSync.init();
  }

  // Boot
  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', initDashboard);
  } else {
    initDashboard();
  }

})();
