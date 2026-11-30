
    const API = 'http://127.0.0.1:8000';
    const REFRESH_SECONDS = 5;

    let currentEvents = [];
    let currentFeeds = [];
    let selectedEventId = null;
    let currentFeedType = "Reception Feed";
    let activeNavTab = "live";
    let activeAlertEventId = null;

    /* ── Clock Widget ── */
    function updateClock() {
      document.getElementById('system-clock').textContent = new Date().toLocaleTimeString('en-GB', { hour12: false });
    }
    setInterval(updateClock, 1000);
    updateClock();

    /* ── Live Countdown Refresh Loop ── */
    let countdown = REFRESH_SECONDS;
    function startCountdown() {
      countdown = REFRESH_SECONDS;
      document.getElementById('refresh-countdown').textContent = countdown;
      document.getElementById('countdown-spinner').style.display = 'none';
    }
    
    setInterval(() => {
      countdown--;
      if (countdown <= 0) {
        document.getElementById('refresh-countdown').textContent = '0';
        document.getElementById('countdown-spinner').style.display = 'block';
        fetchEvents();
        fetchFeeds(true); // silent fetch
      } else {
        document.getElementById('refresh-countdown').textContent = countdown;
      }
    }, 1000);

    /* ── Navigation Tab Toggle ── */
    function switchNav(tab) {
      activeNavTab = tab;
      
      // Update buttons
      document.getElementById('tab-live-btn').classList.toggle('active', tab === 'live');
      document.getElementById('tab-search-btn').classList.toggle('active', tab === 'search');
      
      // Update content panels
      document.getElementById('tab-live-content').classList.toggle('active', tab === 'live');
      document.getElementById('tab-search-content').classList.toggle('active', tab === 'search');
    }

    /* ── Prefill Search Input Helper ── */
    function prefillSearch(query) {
      document.getElementById('nl-search-input').value = query;
      executeNlSearch();
    }

    /* ── API Data Retrieval Functions ── */
    async function fetchFeeds(silent = false) {
      try {
        const res = await fetch(`${API}/feeds`);
        if (!res.ok) throw new Error();
        const json = await res.json();
        currentFeeds = json.data || [];
        renderFeeds();
        
        // Update current feed type if active
        const activeFeed = currentFeeds.find(f => f.status === 'active');
        if (activeFeed) currentFeedType = activeFeed.type;
        
      } catch (err) {
        console.error("Feeds fetch error:", err);
      }
    }

    function renderFeeds() {
      const grid = document.getElementById('feeds-grid');
      grid.innerHTML = currentFeeds.map(f => {
        const isActive = f.status === 'active';
        let badgeClass = "feed-badge";
        let badgeText = f.status.toUpperCase();
        if (isActive) {
          badgeClass += " active";
        } else if (f.status === 'processing') {
          badgeClass += " processing";
          badgeText = "PROCESSING...";
        }
        
        return `
          <div class="feed-card ${isActive ? 'active' : ''} ${f.status === 'processing' ? 'processing' : ''}" onclick="activateFeed('${f.id}', '${f.path}', '${f.type}')" id="feed-${f.id}">
             <div class="${badgeClass}">${badgeText}</div>
             <div class="feed-preview">
                <svg width="32" height="32" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5"><rect x="2" y="3" width="20" height="14" rx="2" ry="2"></rect><line x1="8" y1="21" x2="16" y2="21"></line><line x1="12" y1="17" x2="12" y2="21"></line></svg>
             </div>
             <div class="feed-info">
                <div class="feed-name">${f.name}</div>
                <div class="feed-details">
                  <span>${f.type}</span>
                  <span style="font-family:var(--font-mono); font-size:10px; color:var(--cyan)">1080P // H.264</span>
                </div>
             </div>
          </div>
        `;
      }).join('');
    }

    async function activateFeed(id, path, type) {
      currentFeedType = type;
      // Optimistic UI updates
      document.querySelectorAll('.feed-card').forEach(c => c.classList.remove('active'));
      const target = document.getElementById(`feed-${id}`);
      if(target) {
         target.classList.add('processing');
         const badge = target.querySelector('.feed-badge');
         badge.className = 'feed-badge processing';
         badge.innerText = 'PROCESSING...';
      }
      
      try {
        await fetch(`${API}/start-feed`, { 
            method: 'POST',
            headers: {
                "Content-Type": "application/json"
            },
            body: JSON.stringify({
                video: id
            })
        });
        
        // Clear events and UI
        currentEvents = [];
        selectedEventId = null;
        renderEventsList();
        renderAIAnalysis();
        updateAnalyticsWidgets(null);
        updateStats();
        // Refresh feeds
        await fetchFeeds();
      } catch(e) {
        console.error("Failed to activate", e);
      }
    }

    async function fetchEvents() {
      try {
        const res = await fetch(`${API}/events?page=1&limit=50`);
        if (!res.ok) throw new Error();
        const json = await res.json();
        currentEvents = json.data || [];
        renderEventsList();
        updateStats();
        
        checkForReviewAlerts();
        
        startCountdown();
      } catch (err) {
        console.error("Fetch error:", err);
      }
    }

    function renderEventsList() {
      const tbody = document.getElementById('events-list-tbody');
      
      if (currentEvents.length === 0) {
        tbody.innerHTML = '<tr><td colspan="4" style="text-align:center; color:var(--text-muted); padding: 48px;">No surveillance events processed in database.</td></tr>';
        return;
      }

      // Auto-select first event if none selected
      if (!selectedEventId && currentEvents.length > 0) {
        selectedEventId = currentEvents[0].id;
        renderAIAnalysis();
      }

      tbody.innerHTML = currentEvents.map(ev => {
        const ts = fmtTimestamp(ev.timestamp);
        const isSelected = ev.id === selectedEventId;
        const risk = (ev.risk_level || "LOW").toLowerCase();
        
        return `
          <tr class="${isSelected ? 'selected' : ''}" onclick="selectEvent('${ev.id}')">
            <td class="cell-id">
              <span class="risk-indicator-dot ${risk}"></span>
              #${ev.id.substring(6, 16)}
            </td>
            <td class="cell-ts">${ts.time} <span class="cell-date">${ts.date}</span></td>
            <td><span class="zone-badge">${ev.zone || "Multiple"}</span></td>
            <td class="cell-duration">${parseFloat(ev.duration).toFixed(1)}s</td>
          </tr>
        `;
      }).join('');
    }

    function updateStats() {
      if (!currentEvents.length) {
        document.getElementById('stat-total').textContent = '0';
        document.getElementById('stat-zones').textContent = '0';
        document.getElementById('stat-avg').textContent = '0s';
        return;
      }
      document.getElementById('stat-total').textContent = currentEvents.length;
      document.getElementById('stat-zones').textContent = new Set(currentEvents.map(e => e.zone)).size;
      const avg = currentEvents.reduce((a,b) => a + parseFloat(b.duration), 0) / currentEvents.length;
      document.getElementById('stat-avg').textContent = avg.toFixed(1) + 's';
      
      // Update mock diagnostics values slightly to look alive
      document.getElementById('diag-latency').textContent = Math.floor(Math.random() * 6 + 10) + 'ms';
      document.getElementById('diag-cpu').textContent = (Math.random() * 4 + 12).toFixed(1) + '%';
    }

    /* Review alert — only urgent multi-signal evidence, not weak pose geometry */
    function checkForReviewAlerts() {
      const reviewEv = currentEvents.find(e => {
        if (e.risk_level !== "HIGH") return false;
        let semantic = {};
        try { semantic = JSON.parse(e.videodb_semantic || "{}"); } catch (_) {}
        const priority = semantic.review_priority || "";
        return priority === "urgent";
      });
      if (reviewEv && activeAlertEventId !== reviewEv.id) {
        activeAlertEventId = reviewEv.id;
        const banner = document.getElementById('active-alert-banner');
        banner.style.display = 'flex';
        document.getElementById('alert-title').innerText =
          `INVESTIGATION REVIEW // ID #${reviewEv.id.substring(6, 16)}`;
        document.getElementById('alert-desc').innerText =
          `Zone: ${reviewEv.zone} | ${reviewEv.summary || "Evidence exceeds review threshold."}`;
        try {
          const sound = document.getElementById('soc-alert-sound');
          sound.currentTime = 0;
          sound.play().catch(() => {});
        } catch (_) {}
      }
    }

    function acknowledgeAlert() {
      document.getElementById('active-alert-banner').style.display = 'none';
    }

    /* ── AI Analysis Synthesis & Select Incident ── */
    function selectEvent(id) {
      selectedEventId = id;
      renderEventsList();
      renderAIAnalysis();
    }

    function renderAIAnalysis() {
      const container = document.getElementById('intel-analysis-content');
      const ev = currentEvents.find(e => e.id === selectedEventId);
      if (!ev) {
         container.innerHTML = '<div class="intel-empty">Select a surveillance event from the stream...</div>';
         updateAnalyticsWidgets(null);
         return;
      }

      const dur = parseFloat(ev.duration);
      let risk = ev.risk_level || "LOW";
      let summaryText = ev.summary || "No description generated.";
      let confidenceVal = ev.confidence !== undefined ? ev.confidence : 0.75;
      let reasoningText = ev.reasoning || "[]";
      let eventType = ev.event_type || "normal_activity";
      
      let reviewPriority = "watch";
      try {
        const sem = JSON.parse(ev.videodb_semantic || "{}");
        reviewPriority = sem.review_priority || (risk === "HIGH" ? "urgent" : risk === "MEDIUM" ? "review" : "watch");
      } catch (_) {
        reviewPriority = risk === "HIGH" ? "urgent" : risk === "MEDIUM" ? "review" : "watch";
      }

      let riskClass = "low";
      if (reviewPriority === "review" || risk === "MEDIUM") riskClass = "medium";
      else if (reviewPriority === "urgent" || risk === "HIGH") riskClass = "high";

      const reviewBadgeLabel = {
        none: "ROUTINE OBSERVATION",
        watch: "TELEMETRY WATCH",
        review: "REVIEW RECOMMENDED",
        urgent: "URGENT REVIEW",
      }[reviewPriority] || "TELEMETRY WATCH";

      let displayEventType = eventType.replace(/_/g, ' ').replace(/\b\w/g, c => c.toUpperCase());
      if (displayEventType.toLowerCase().includes("abnormal")) {
        displayEventType = "Review Required";
      }

      // Parse Reasoning array
      let reasoningHtml = "";
      try {
        const parsedReasoning = JSON.parse(reasoningText);
        if (Array.isArray(parsedReasoning) && parsedReasoning.length > 0) {
          reasoningHtml = `<ul class="reasoning-list">` + 
            parsedReasoning.map(r => `<li>${r}</li>`).join('') + 
            `</ul>`;
        } else {
          reasoningHtml = `<p>${reasoningText}</p>`;
        }
      } catch (err) {
        reasoningHtml = `<p>${reasoningText}</p>`;
      }

      // Parse VideoDB Semantic features
      let videodbSemanticObj = null;
      try {
        videodbSemanticObj = JSON.parse(ev.videodb_semantic || "{}");
      } catch (err) {
        console.error("Error parsing videodb_semantic:", err);
      }

      let timelineHtml = "";
      let profileHtml = "";
      
      if (videodbSemanticObj && videodbSemanticObj.timeline && Array.isArray(videodbSemanticObj.timeline)) {
        timelineHtml = `
          <div class="videodb-timeline-container">
            <div class="videodb-timeline-title">
              <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M12 8V12L15 15M21 12C21 16.9706 16.9706 21 12 21C7.02944 21 3 16.9706 3 12C3 7.02944 7.02944 3 12 3C16.9706 3 21 7.02944 21 12Z"/></svg>
              VideoDB Semantic Timeline
            </div>
            <div class="videodb-timeline">
              ${videodbSemanticObj.timeline.map(item => {
                const parts = item.split(" - ");
                if (parts.length >= 2) {
                  const time = parts[0];
                  const action = parts.slice(1).join(" - ");
                  return `
                    <div class="videodb-timeline-item">
                      <span class="videodb-timeline-time">${time}</span>
                      <span>${action}</span>
                    </div>
                  `;
                } else {
                  return `
                    <div class="videodb-timeline-item">
                      <span>${item}</span>
                    </div>
                  `;
                }
              }).join('')}
            </div>
          </div>
        `;
      }

      if (videodbSemanticObj && (videodbSemanticObj.evidence_profile || videodbSemanticObj.activity_profile || videodbSemanticObj.observable_assessment)) {
        const profileTags = videodbSemanticObj.evidence_profile || videodbSemanticObj.activity_profile || [];
        const assessment = videodbSemanticObj.observable_assessment || videodbSemanticObj.behavior_assessment || "Observable activity recorded.";
        const uncertainty = videodbSemanticObj.uncertainty_notes || "";
        profileHtml = `
          <div class="videodb-profile-container">
            <div class="videodb-timeline-title">
              <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M21 16V8a2 2 0 0 0-1-1.73l-7-4a2 2 0 0 0-2 0l-7 4A2 2 0 0 0 3 8v8a2 2 0 0 0 1 1.73l7 4a2 2 0 0 0 2 0l7-4A2 2 0 0 0 21 16z"/></svg>
              Evidence Profile
            </div>
            <div class="videodb-assessment-badge">${assessment}</div>
            ${uncertainty ? `<div style="font-size:11px;color:var(--text-secondary);margin:6px 0;">Uncertainty: ${uncertainty}</div>` : ''}
            <div class="videodb-profile-tags">
              ${profileTags.map(tag => `<span class="videodb-profile-tag">${tag.replace(/_/g, ' ')}</span>`).join('')}
            </div>
          </div>
        `;
      }

      let displayConfidence = confidenceVal <= 1.0 ? Math.round(confidenceVal * 100) : Math.round(confidenceVal);

      container.innerHTML = `
        <div class="ai-card">
          <div class="ai-meta-row">
            <span class="badge-risk ${riskClass}">${reviewBadgeLabel}</span>
            <span class="ai-time-stamp">${fmtTimestamp(ev.timestamp).time}</span>
          </div>
          
          <div class="ai-visual-player" onclick="playClip('${ev.id}')">
            <img src="${API}/snapshot/${encodeURIComponent(ev.id)}" onerror="this.src='data:image/svg+xml;utf8,<svg xmlns=\\'http://www.w3.org/2000/svg\\' width=\\'100%\\' height=\\'100%\\' fill=\\'%230d1017\\'><rect width=\\'100%\\' height=\\'100%\\'/></svg>'"/>
            <div class="visual-play-overlay">
              <div class="circle-play-btn">
                <svg viewBox="0 0 24 24"><path d="M8 5v14l11-7z"/></svg>
              </div>
            </div>
          </div>

          <div class="summary-text-box">
            <strong>AI Scene Summary:</strong> ${summaryText}
          </div>

          <div class="reasoning-text-box">
            <strong>Security Reasoning Engine:</strong>
            ${reasoningHtml}
          </div>

          ${timelineHtml}
          
          ${profileHtml}

          <div class="intel-metrics-grid">
            <div class="intel-metric-card">
              <div class="metric-card-label">Entities Count</div>
              <div class="metric-card-val" style="color:var(--cyan)">${ev.people_count || 0} Humans</div>
            </div>
            <div class="intel-metric-card">
              <div class="metric-card-label">Zone Mapping</div>
              <div class="metric-card-val">${ev.zone || "Multiple"}</div>
            </div>
            <div class="intel-metric-card">
              <div class="metric-card-label">Avg Speed</div>
              <div class="metric-card-val">${(ev.avg_speed || 0).toFixed(1)} px/s</div>
            </div>
            <div class="intel-metric-card">
              <div class="metric-card-label">Classification</div>
              <div class="metric-card-val" style="white-space:nowrap; overflow:hidden; text-overflow:ellipsis;" title="${displayEventType}">${displayEventType}</div>
            </div>
          </div>
          
          <div class="ai-confidence-bar" style="margin-top: 4px;">
            <div style="display:flex; justify-content:space-between; font-size:10px; color:var(--text-secondary); margin-bottom:4px; font-family:var(--font-mono);">
              <span>AI ASSESSMENT CONFIDENCE</span>
              <strong>${displayConfidence}%</strong>
            </div>
            <div style="height:6px; background:rgba(0, 0, 0, 0.4); border-radius:3px; overflow:hidden; border: 1px solid rgba(255, 255, 255, 0.05)">
              <div style="height:100%; width:${displayConfidence}%; background:linear-gradient(90deg, var(--cyber-blue), var(--cyan)); border-radius:3px; transition: width 0.4s ease;"></div>
            </div>
          </div>
        </div>
      `;
      
      // Update real-time analytics widgets
      updateAnalyticsWidgets(ev);
    }

    /* ── Update Occupancy, Tracked IDs, and Interactions widgets ── */
    function updateAnalyticsWidgets(ev) {
      const trackedContainer = document.getElementById('tracked-ids-content');
      const interactionsContainer = document.getElementById('interactions-feed-content');
      const anomalyContainer = document.getElementById('anomaly-evidence-content');
      
      // Reset heatmap bars
      document.getElementById('zone-reception-count').innerText = "0 Entities";
      document.getElementById('zone-reception-bar').style.width = "0%";
      document.getElementById('zone-sitting-count').innerText = "0 Entities";
      document.getElementById('zone-sitting-bar').style.width = "0%";

      // Simulated diagnostics updates
      document.getElementById('diag-latency').innerText = `${(10 + Math.random()*5).toFixed(0)}ms`;
      document.getElementById('diag-cpu').innerText = `${(12.5 + Math.random()*3).toFixed(1)}%`;

      if (!ev) {
        trackedContainer.innerHTML = '<div class="intel-empty" style="padding: 10px 0; text-align: left;">No tracked entities in session.</div>';
        interactionsContainer.innerHTML = '<div class="intel-empty" style="padding: 10px 0; text-align: left;">No social interactions tracked in frame.</div>';
        anomalyContainer.innerHTML = '<div class="intel-empty">No evidence markers requiring review.</div>';
        drawInteractionGraph(null);
        return;
      }

      // 1. Heatmap / Zone Occupancy Calculations
      const people = ev.people_count || 0;
      const zone = ev.zone || "Unknown";
      
      if (zone.toLowerCase().includes("reception")) {
        document.getElementById('zone-reception-count').innerText = `${people} Entities`;
        document.getElementById('zone-reception-bar').style.width = `${Math.min(people * 25, 100)}%`;
      } else if (zone.toLowerCase().includes("sitting") || zone.toLowerCase().includes("lobby")) {
        document.getElementById('zone-sitting-count').innerText = `${people} Entities`;
        document.getElementById('zone-sitting-bar').style.width = `${Math.min(people * 25, 100)}%`;
      } else if (people > 0) {
        document.getElementById('zone-reception-count').innerText = `${Math.ceil(people/2)} Entities`;
        document.getElementById('zone-reception-bar').style.width = `${Math.min(Math.ceil(people/2) * 25, 100)}%`;
        document.getElementById('zone-sitting-count').innerText = `${Math.floor(people/2)} Entities`;
        document.getElementById('zone-sitting-bar').style.width = `${Math.min(Math.floor(people/2) * 25, 100)}%`;
      }

      // 2. Tracked IDs Listing with Advanced Badges
      let postureHistory = [];
      try {
        postureHistory = JSON.parse(ev.posture_history || "[]");
      } catch (err) {
        console.error(err);
      }
      
      if (postureHistory.length === 0) {
        const listHtml = [];
        for (let i = 1; i <= people; i++) {
          listHtml.push(`
            <div class="tracked-id-badge">
              <span class="tracked-id-number">ID:0${i}</span>
              <span class="tracked-id-posture" style="color:var(--cyan)">standing</span>
              <span class="tracked-id-speed">${(ev.avg_speed || 15).toFixed(0)}px/s</span>
            </div>
          `);
        }
        trackedContainer.innerHTML = listHtml.join('') || '<div class="intel-empty" style="padding: 10px 0; text-align: left;">No tracked entities.</div>';
      } else {
        trackedContainer.innerHTML = postureHistory.map(p => {
          let colorStyle = "color:var(--cyan)";
          const pos = (p.posture || "standing").toLowerCase();
          if (["crouching", "kneeling", "crawling", "low_height_stationary"].includes(pos)) {
            colorStyle = "color:var(--neon-yellow)";
          } else if (["lying", "lying_down", "possible_collapse"].includes(pos)) {
            colorStyle = "color:var(--neon-red)";
          } else if (["compact_upper_body", "torso_lowered", "leaning", "bending"].includes(pos)) {
            colorStyle = "color:var(--cyan)";
          } else if (pos === "defensive_posture") {
            colorStyle = "color:var(--text-secondary)";
          }
          return `
            <div class="tracked-id-badge">
              <span class="tracked-id-number">ID:${String(p.track_id).padStart(2, '0')}</span>
              <span class="tracked-id-posture" style="${colorStyle}">${pos}</span>
              <span class="tracked-id-speed">${(ev.avg_speed || 12).toFixed(0)}px/s</span>
            </div>
          `;
        }).join('');
      }

      // 3. Interactions Feed Listing
      let interactions = [];
      try {
        interactions = JSON.parse(ev.interactions || "[]");
      } catch (err) {
        console.error(err);
      }

      if (interactions.length === 0) {
        interactionsContainer.innerHTML = '<div class="intel-empty" style="padding: 10px 0; text-align: left;">No social interactions tracked in frame.</div>';
      } else {
        interactionsContainer.innerHTML = interactions.map(i => {
          const type = i.interaction_type || i.type || "close_contact";
          const elevated = type.includes("instability") || type.includes("convergence") || (i.approach_velocity || 0) > 20;
          const pursuit = type.includes("pursuit");
          const av = i.approach_velocity != null ? ` · approach ${i.approach_velocity}px/s` : '';
          const ti = i.trajectory_intersection != null ? ` · convergence ${(i.trajectory_intersection * 100).toFixed(0)}%` : '';
          const desc = i.description || `${type.replace(/_/g, ' ')} ID:${i.participants[0]}↔ID:${i.participants[1]}${av}${ti}`;
          return `
            <div class="interaction-card ${elevated ? 'struggle' : ''}">
              <div class="interaction-left">
                <div class="interaction-indicator" style="background:${elevated ? 'var(--neon-yellow)' : pursuit ? 'var(--cyber-blue)' : 'var(--cyan)'}"></div>
                <span class="interaction-text">${desc}</span>
              </div>
              <span class="interaction-type-badge">${type.replace(/_/g, ' ')}</span>
            </div>
          `;
        }).join('');
      }

      // 4. Anomaly & Floor Evidence Card
      let floorEv = null;
      let anomalyEv = null;
      let memoryEv = [];
      
      try {
        floorEv = JSON.parse(ev.floor_evidence || "{}");
      } catch (err) {}
      try {
        anomalyEv = JSON.parse(ev.scene_anomaly || "{}");
      } catch (err) {}
      try {
        memoryEv = JSON.parse(ev.track_memory || "[]");
      } catch (err) {}

      if (!floorEv && !anomalyEv && memoryEv.length === 0) {
        anomalyContainer.innerHTML = '<div class="intel-empty">No evidence markers requiring review.</div>';
      } else {
        const floorActive = floorEv && floorEv.floor_contact;
        const motionless = floorEv ? floorEv.motionless_duration : 0.0;
        const drop = floorEv && floorEv.vertical_drop_detected;
        const anomalyScore = anomalyEv ? (anomalyEv.scene_anomaly_score || 0.0) : 0.0;
        const reasons = anomalyEv ? (anomalyEv.anomaly_reasons || []) : [];
        
        let anomalyClass = "low";
        if (anomalyScore >= 0.7) anomalyClass = "high";
        else if (anomalyScore >= 0.4) anomalyClass = "medium";
        
        let reasonsHtml = reasons.map(r => `<div style="display:flex; align-items:center; gap:6px; margin-top:4px; font-size:11px; color:var(--text-secondary);"><span style="color:var(--cyan)">■</span> ${r}</div>`).join('');
        if (!reasonsHtml) reasonsHtml = '<div style="font-size:11px; color:var(--text-muted);">Standard spatial metrics observed.</div>';

        let memoryHtml = memoryEv.map(m => {
          const repeatBadge = m.repeat_presence ? `<span style="font-size:8px; background:rgba(0, 240, 255, 0.08); border: 1px solid rgba(0, 240, 255, 0.25); color:var(--cyan); border-radius:3px; padding:1px 4px; font-family:var(--font-mono); font-weight:700;">REPEATED PRESENCE</span>` : '';
          return `
            <div style="background:rgba(255,255,255,0.02); border:1px solid rgba(255,255,255,0.05); padding:8px; border-radius:4px; margin-top:6px;">
              <div style="display:flex; justify-content:space-between; align-items:center; font-family:var(--font-mono); font-size:11px;">
                <span style="font-weight:700; color:#fff;">Target ID:${String(m.track_id).padStart(2, '0')}</span>
                ${repeatBadge}
              </div>
              <div style="font-size:10px; color:var(--text-secondary); margin-top:4px;">
                <strong>Zones Visited:</strong> ${m.visit_history.join(' → ') || 'None'}
              </div>
              ${m.interactions_history.length > 0 ? `
              <div style="font-size:10px; color:var(--text-secondary); margin-top:2px;">
                <strong>Interactions:</strong> ${m.interactions_history.join(', ')}
              </div>` : ''}
            </div>
          `;
        }).join('');

        anomalyContainer.innerHTML = `
          <div style="display:flex; flex-direction:column; gap:12px;">
            <!-- Anomaly Score bar -->
            <div>
              <div style="display:flex; justify-content:space-between; font-size:10px; color:var(--text-secondary); margin-bottom:4px; font-family:var(--font-mono); font-weight:700;">
                <span>BEHAVIORAL EVIDENCE SCORE</span>
                <span class="badge-risk ${anomalyClass}">${(anomalyScore * 100).toFixed(0)}% EVIDENCE</span>
              </div>
              <div style="height:6px; background:rgba(0, 0, 0, 0.4); border-radius:3px; overflow:hidden; border: 1px solid rgba(255, 255, 255, 0.05)">
                <div style="height:100%; width:${anomalyScore * 100}%; background:linear-gradient(90deg, var(--cyan), ${anomalyClass === 'high' ? 'var(--neon-red)' : 'var(--cyber-blue)'}); border-radius:3px; transition: width 0.4s ease;"></div>
              </div>
              <div style="margin-top:6px;">
                ${reasonsHtml}
              </div>
            </div>

            <!-- Floor Contact Grid -->
            <div style="display:grid; grid-template-columns:repeat(3, 1fr); gap:8px;">
              <div style="background:${floorActive ? 'rgba(255, 49, 49, 0.08)' : 'rgba(0,0,0,0.2)'}; border:1px solid ${floorActive ? 'var(--neon-red)' : 'rgba(255,255,255,0.05)'}; border-radius:4px; padding:8px; text-align:center; transition: all 0.3s;">
                <div style="font-size:9px; color:var(--text-muted); font-family:var(--font-mono); text-transform:uppercase;">Floor Contact</div>
                <div style="font-size:12px; font-weight:700; color:${floorActive ? 'var(--neon-red)' : '#f3f4f6'}; margin-top:2px;">${floorActive ? 'ACTIVE' : 'NONE'}</div>
              </div>
              <div style="background:${motionless > 3.0 ? 'rgba(255, 240, 31, 0.08)' : 'rgba(0,0,0,0.2)'}; border:1px solid ${motionless > 3.0 ? 'var(--neon-yellow)' : 'rgba(255,255,255,0.05)'}; border-radius:4px; padding:8px; text-align:center;">
                <div style="font-size:9px; color:var(--text-muted); font-family:var(--font-mono); text-transform:uppercase;">Motionless</div>
                <div style="font-size:12px; font-weight:700; color:${motionless > 3.0 ? 'var(--neon-yellow)' : '#f3f4f6'}; margin-top:2px;">${motionless.toFixed(1)}s</div>
              </div>
              <div style="background:${drop ? 'rgba(255, 49, 49, 0.08)' : 'rgba(0,0,0,0.2)'}; border:1px solid ${drop ? 'var(--neon-red)' : 'rgba(255,255,255,0.05)'}; border-radius:4px; padding:8px; text-align:center;">
                <div style="font-size:9px; color:var(--text-muted); font-family:var(--font-mono); text-transform:uppercase;">Vert. Drop</div>
                <div style="font-size:12px; font-weight:700; color:${drop ? 'var(--neon-red)' : '#f3f4f6'}; margin-top:2px;">${drop ? 'DETECTED' : 'NONE'}</div>
              </div>
            </div>

            <!-- Person memory profiles -->
            <div style="margin-top: 4px;">
              <div style="font-size:10px; font-family:var(--font-mono); color:var(--cyan); font-weight:700; text-transform:uppercase; letter-spacing:0.05em; border-bottom:1px solid rgba(0, 240, 255, 0.15); padding-bottom:4px;">Persistent Telemetry Registry</div>
              <div style="max-height: 120px; overflow-y: auto; padding-right: 4px;">
                ${memoryHtml || '<div style="font-size:11px; color:var(--text-muted); margin-top:4px;">No histories cataloged.</div>'}
              </div>
            </div>
          </div>
        `;
      }

      // Temporal evidence chains (from interaction graph or sidecar)
      let igBehavioral = null;
      try {
        const ig = JSON.parse(ev.interaction_graph || "{}");
        if (ig.temporal_sequences && ig.temporal_sequences.chains && ig.temporal_sequences.chains.length) {
          const chainsHtml = ig.temporal_sequences.chains.map(c => `
            <div style="font-size:10px; margin-top:4px; padding:6px; background:rgba(0,240,255,0.04); border-left:2px solid var(--cyan); border-radius:2px;">
              <strong style="color:var(--cyan);">${(c.chain_id || 'sequence').replace(/_/g, ' ')}</strong>
              <span style="color:var(--text-muted);"> · conf ${((c.confidence || 0) * 100).toFixed(0)}%</span>
              <div style="color:var(--text-secondary); margin-top:2px;">${(c.steps || []).join(' → ')}</div>
            </div>
          `).join('');
          anomalyContainer.innerHTML += `
            <div style="margin-top:10px;">
              <div style="font-size:10px; font-family:var(--font-mono); color:var(--cyan); font-weight:700;">TEMPORAL EVIDENCE CHAINS</div>
              ${chainsHtml}
            </div>`;
        }
        if (ig.motion_energy) {
          const me = ig.motion_energy;
          anomalyContainer.innerHTML += `
            <div style="display:grid; grid-template-columns:repeat(2,1fr); gap:6px; margin-top:8px;">
              <div style="font-size:10px; padding:6px; background:rgba(0,0,0,0.25); border-radius:4px;">
                <span style="color:var(--text-muted);">Motion energy</span><br><strong>${((me.scene_motion_energy || 0) * 100).toFixed(0)}%</strong>
              </div>
              <div style="font-size:10px; padding:6px; background:rgba(0,0,0,0.25); border-radius:4px;">
                <span style="color:var(--text-muted);">Chaos index</span><br><strong>${((me.chaos_index || 0) * 100).toFixed(0)}%</strong>
              </div>
            </div>`;
        }
        igBehavioral = ig;
      } catch (err) {}

      // 5. Draw Dynamic Nodes Interaction Graph
      let interactionGraphObj = igBehavioral || null;
      if (!interactionGraphObj) {
      try {
        interactionGraphObj = JSON.parse(ev.interaction_graph || "{}");
      } catch (err) {}
      }
      drawInteractionGraph(interactionGraphObj);
    }

    // Canvas drawing function for Interaction Graph
    function drawInteractionGraph(graphObj) {
      const canvas = document.getElementById('interaction-graph-canvas');
      if (!canvas) return;
      const ctx = canvas.getContext('2d');
      ctx.clearRect(0, 0, canvas.width, canvas.height);
      
      if (!graphObj || !graphObj.nodes || graphObj.nodes.length === 0) {
        ctx.fillStyle = '#6b7280';
        ctx.font = '12px var(--font-mono)';
        ctx.textAlign = 'center';
        ctx.fillText('No active interactions mapped', canvas.width/2, canvas.height/2);
        return;
      }
      
      const nodes = graphObj.nodes;
      const edges = graphObj.edges || [];
      const nodePos = {};
      
      const centerX = canvas.width / 2;
      const centerY = canvas.height / 2;
      const radius = Math.min(centerX, centerY) - 35;
      
      nodes.forEach((node, idx) => {
        const angle = (idx / nodes.length) * 2 * Math.PI - Math.PI/2;
        nodePos[node.id] = {
          x: centerX + radius * Math.cos(angle),
          y: centerY + radius * Math.sin(angle),
          label: `ID:${String(node.id).padStart(2, '0')}`,
          posture: node.posture || 'standing'
        };
      });
      
      // Draw Links
      edges.forEach(edge => {
        const from = nodePos[edge.source];
        const to = nodePos[edge.target];
        if (from && to) {
          const type = (edge.type || "close_contact").toLowerCase();
          const isStruggle = type.includes("conflict") || type.includes("struggle");
          const isFollowing = type.includes("following") || type.includes("tailgating");
          
          ctx.beginPath();
          ctx.moveTo(from.x, from.y);
          ctx.lineTo(to.x, to.y);
          
          if (isStruggle) {
            ctx.strokeStyle = '#ff3131';
            ctx.lineWidth = 3;
          } else if (isFollowing) {
            ctx.strokeStyle = '#fff01f';
            ctx.lineWidth = 2.5;
          } else {
            ctx.strokeStyle = '#00f0ff';
            ctx.lineWidth = 1.5;
          }
          ctx.stroke();
          
          // Draw link label
          const midX = (from.x + to.x) / 2;
          const midY = (from.y + to.y) / 2;
          ctx.fillStyle = '#9ca3af';
          ctx.font = 'bold 8px var(--font-mono)';
          ctx.textAlign = 'center';
          ctx.fillText(type.toUpperCase().replace(/_/g, ' '), midX, midY - 4);
        }
      });
      
      // Draw Nodes
      nodes.forEach(node => {
        const pos = nodePos[node.id];
        if (pos) {
          ctx.beginPath();
          ctx.arc(pos.x, pos.y, 13, 0, 2 * Math.PI);
          
          let nodeColor = '#0066ff';
          const lowerPosture = pos.posture.toLowerCase();
          if (['crouching', 'kneeling', 'crawling'].includes(lowerPosture)) {
            nodeColor = '#fff01f';
          } else if (['lying', 'lying_down', 'possible_collapse', 'low_height_stationary'].includes(lowerPosture)) {
            nodeColor = '#ff3131';
          } else if (['leaning', 'bending', 'torso_lowered', 'compact_upper_body'].includes(lowerPosture)) {
            nodeColor = '#00f0ff';
          } else if (lowerPosture === 'defensive_posture') {
            nodeColor = '#9ca3af';
          }
          
          ctx.fillStyle = 'rgba(6, 7, 9, 0.9)';
          ctx.fill();
          ctx.strokeStyle = nodeColor;
          ctx.lineWidth = 2.5;
          ctx.stroke();
          
          ctx.fillStyle = '#fff';
          ctx.font = 'bold 9px var(--font-mono)';
          ctx.textAlign = 'center';
          ctx.textBaseline = 'middle';
          ctx.fillText(String(node.id).padStart(2, '0'), pos.x, pos.y);
          
          ctx.fillStyle = '#9ca3af';
          ctx.font = '8px var(--font-body)';
          ctx.fillText(pos.posture.toUpperCase().replace(/_/g, ' '), pos.x, pos.y + 22);
        }
      });
    }

    /* ── Execute AI Semantic Natural Language Search ── */
    async function executeNlSearch() {
      const query = document.getElementById('nl-search-input').value.trim();
      if (!query) return;

      const grid = document.getElementById('search-results-grid');
      const resultsTitle = document.getElementById('search-results-title');
      
      grid.innerHTML = `
        <div style="grid-column: 1/-1; text-align:center; padding: 48px 0; color:var(--text-secondary)">
          <div class="spinner-mini" style="width:24px; height:24px; margin: 0 auto 12px;"></div>
          Consulting Sentinel AI Semantic Indexing Models...
        </div>
      `;
      resultsTitle.style.display = 'none';

      try {
        const res = await fetch(`${API}/search?query=${encodeURIComponent(query)}`);
        if (!res.ok) throw new Error();
        const json = await res.json();
        const results = json.data || [];

        resultsTitle.style.display = 'block';
        document.getElementById('results-count').innerText = results.length;

        if (results.length === 0) {
          grid.innerHTML = `
            <div style="grid-column: 1/-1; text-align:center; padding: 48px; border: 1px dashed var(--panel-border); border-radius:var(--radius-md); color:var(--text-muted)">
              No surveillance events matched your query. Try a different semantic pattern.
            </div>
          `;
          return;
        }

        grid.innerHTML = results.map(r => {
          const ts = fmtTimestamp(r.timestamp);
          const risk = (r.risk_level || "LOW").toLowerCase();
          const riskClass = risk === "high" ? "high" : (risk === "medium" ? "medium" : "low");
          const matchReason = r.search_match_reason || "Semantic relevance matched.";
          
          return `
            <div class="result-card" onclick="playClip('${r.id}')">
              <div class="result-thumb">
                <img src="${API}/snapshot/${encodeURIComponent(r.id)}" onerror="this.src='data:image/svg+xml;utf8,<svg xmlns=\\'http://www.w3.org/2000/svg\\' width=\\'100%\\' height=\\'100%\\' fill=\\'%230d1017\\'><rect width=\\'100%\\' height=\\'100%\\'/></svg>'"/>
                <div class="result-match-overlay" title="${matchReason}">${matchReason}</div>
              </div>
              <div class="result-info">
                <div class="result-meta">
                  <span class="result-risk" style="color: var(--neon-${riskClass === 'low' ? 'green' : (riskClass === 'medium' ? 'yellow' : 'red')})">${r.risk_level} RISK</span>
                  <span style="font-family:var(--font-mono); color:var(--text-muted)">${ts.time}</span>
                </div>
                <div class="result-summary">${r.summary || "Normal movement detected."}</div>
              </div>
            </div>
          `;
        }).join('');

      } catch (err) {
        console.error("NL Search failed:", err);
        grid.innerHTML = `
          <div style="grid-column: 1/-1; text-align:center; padding: 48px; border: 1px solid var(--neon-red); border-radius:var(--radius-md); color:var(--neon-red)">
            Semantic indexing error: Connection refused or API timeout.
          </div>
        `;
      }
    }

    /* ── Cinematic Video Player modal ── */
    const modal = document.getElementById('videoModal');
    const video = document.getElementById('eventVideo');

    function playClip(id) {
      const url = `${API}/clip/${encodeURIComponent(id)}`;
      video.src = url;
      modal.classList.add('show');
      video.play().catch(e => console.error("Play failed", e));
    }

    document.getElementById('closeModal').onclick = () => {
      modal.classList.remove('show');
      video.pause();
      video.src = '';
    };
    
    modal.addEventListener('click', (e) => {
      if (e.target === modal) document.getElementById('closeModal').click();
    });

    /* ── Helper Time Format ── */
    function fmtTimestamp(iso) {
      const d = new Date(iso);
      return {
        date: d.toLocaleDateString('en-GB', { day: '2-digit', month: 'short', year: 'numeric' }),
        time: d.toLocaleTimeString('en-GB', { hour12: false })
      };
    }

    /* ── Initialize Dashboard ── */
    fetchFeeds();
    fetchEvents();
  