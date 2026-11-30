import re

with open('NewDashboard.html', 'r') as f:
    html = f.read()

# 1. Update DOM mapping
dom_pattern = r"(navItems:\s*\(\)\s*=>\s*document.querySelectorAll\('.nav-item'\),)"
dom_new = r"""\1

    // Test Video UI
    testVideoInput:     () => document.getElementById('test-video-input'),
    testVideoBtn:       () => document.getElementById('test-video-btn'),
    testVideoName:      () => document.getElementById('test-video-name'),
    runAnalysisBtn:     () => document.getElementById('run-analysis-btn'),
    analysisStatus:     () => document.getElementById('analysis-status'),
    testVideoPreview:   () => document.getElementById('test-video-preview'),
    liveSceneSvg:       () => document.querySelector('.cctv-scene'),"""
html = re.sub(dom_pattern, dom_new, html, count=1)

# 2. Update AppConfig
config_pattern = r"(RECENT_EVENT_LIMIT:\s*4,)"
config_new = r"""\1
    ENABLEMOCKANALYSIS: true,
    ALLOWLOCALVIDEOPICKER: true,"""
html = re.sub(config_pattern, config_new, html, count=1)

# 3. Update State
state_pattern = r"(detailDrawerOpen:\s*false,)"
state_new = r"""\1
    selectedTestVideoFile: null,
    selectedTestVideoName: null,
    selectedTestVideoUrl: null,
    analysisMode: 'mock',
    analysisStatus: 'idle',
    isRunningAnalysis: false,"""
html = re.sub(state_pattern, state_new, html, count=1)

# 4. Inject TestVideoController before "/* ══════════════════════════════════════\n     EVENT CONTROLLER"
test_ctrl_inject = r"""  /* ══════════════════════════════════════
     TEST VIDEO CONTROLLER (Mock & Preview)
  ══════════════════════════════════════ */
  const TestVideoController = {
    init() {
      const input = DOM.testVideoInput();
      const selectBtn = DOM.testVideoBtn();
      const runBtn = DOM.runAnalysisBtn();

      if (!input || !selectBtn || !runBtn) return;

      selectBtn.addEventListener('click', () => input.click());
      
      input.addEventListener('change', (e) => {
        const file = e.target.files[0];
        if (!file) return;
        
        State.selectedTestVideoFile = file;
        State.selectedTestVideoName = file.name;
        State.selectedTestVideoUrl = URL.createObjectURL(file);
        
        const nameEl = DOM.testVideoName();
        if (nameEl) nameEl.textContent = file.name;
        
        runBtn.disabled = false;
        
        this.showPreview(State.selectedTestVideoUrl);
      });

      runBtn.addEventListener('click', () => this.runAnalysis());
    },

    showPreview(url) {
      const vid = DOM.testVideoPreview();
      const svg = DOM.liveSceneSvg();
      if (vid && svg) {
        svg.style.display = 'none';
        vid.style.display = 'block';
        vid.src = url;
        vid.play().catch(e => console.warn("Preview autoplay blocked:", e));
      }
      const label = DOM.liveCamLabel();
      if (label) label.textContent = "TEST VIDEO MODE";
    },

    async runAnalysis() {
      if (!State.selectedTestVideoFile) return;
      
      State.isRunningAnalysis = true;
      const runBtn = DOM.runAnalysisBtn();
      const statusEl = DOM.analysisStatus();
      
      runBtn.disabled = true;
      runBtn.textContent = "Analyzing...";
      if (statusEl) {
        statusEl.style.display = 'block';
        statusEl.textContent = "Processing frames...";
      }

      // Simulate network / inference delay
      await new Promise(r => setTimeout(r, 2000));

      const mockEvent = this.generateMockEvent(State.selectedTestVideoName);
      
      // Integrate into existing pipeline
      State.currentEvents.unshift(mockEvent); // Add to top
      EventController.selectEvent(mockEvent.id); // This calls renderTable() and renderAIAnalysis()
      StatsController.update();
      AlertController.check();

      State.isRunningAnalysis = false;
      runBtn.textContent = "Run Analysis";
      runBtn.disabled = false;
      if (statusEl) {
        statusEl.textContent = "Completed";
        statusEl.style.color = "var(--success)";
        setTimeout(() => statusEl.style.display = 'none', 3000);
      }
    },

    generateMockEvent(fileName) {
      const isAbuse = fileName.toLowerCase().includes('abuse') || fileName.toLowerCase().includes('fight');
      const risk = isAbuse ? 'HIGH' : 'LOW';
      const type = isAbuse ? 'physical_altercation' : 'normal_activity';
      const summary = isAbuse ? `Aggressive physical altercation detected in test video: ${fileName}` : `Standard motion detected in test video: ${fileName}`;
      
      return {
        id: 'test_' + Math.random().toString(36).substring(2, 10),
        timestamp: new Date().toISOString(),
        zone: 'Test Upload Zone',
        duration: (Math.random() * 10 + 2).toFixed(1),
        risk_level: risk,
        event_type: type,
        summary: summary,
        confidence: isAbuse ? 0.95 : 0.88,
        people_count: isAbuse ? 2 : 1,
        avg_speed: (Math.random() * 20 + 5).toFixed(1),
        reasoning: JSON.stringify(["Detected human motion", "Evaluated spatial dynamics", isAbuse ? "Identified rapid aggressive movement" : "Motion within standard parameters"]),
        posture_history: JSON.stringify([{track_id: 1, posture: isAbuse?"struggling":"standing"}, {track_id: 2, posture: "standing"}]),
        interactions: JSON.stringify(isAbuse ? [{interaction_type:"physical_conflict", participants:[1,2]}] : []),
        videodb_semantic: JSON.stringify({
          timeline: ["00:00 - Video started", "00:03 - Subjects detected", isAbuse ? "00:05 - Conflict identified" : "00:05 - Routine activity"],
          review_priority: isAbuse ? "urgent" : "watch"
        }),
        interaction_graph: JSON.stringify({
          nodes: [{id:1, posture:isAbuse?"struggling":"standing"}, {id:2, posture:"standing"}],
          edges: isAbuse ? [{source:1, target:2, type:"conflict"}] : []
        }),
        floor_evidence: JSON.stringify({floor_contact: false, motionless_duration: 0.0, vertical_drop_detected: false}),
        scene_anomaly: JSON.stringify({scene_anomaly_score: isAbuse ? 0.85 : 0.1, anomaly_reasons: isAbuse ? ["Rapid unexpected movement"] : []}),
        test_video_url: State.selectedTestVideoUrl
      };
    }
  };

  /* ══════════════════════════════════════
     EVENT CONTROLLER"""
event_ctrl_pattern = r"  /\* ══════════════════════════════════════\n     EVENT CONTROLLER"
html = re.sub(event_ctrl_pattern, test_ctrl_inject, html, count=1)

# 5. Inject TestVideoController.init() into initDashboard
init_pattern = r"(EventController\.init\(\);)"
init_new = r"\1\n    TestVideoController.init();"
html = re.sub(init_pattern, init_new, html, count=1)

# 6. Replace live-header to add Test UI
header_pattern = r'(<div class="live-header">.*?<div class="live-cam" id="live-cam-label">.*?</div>\s*</div>)'
header_new = r"""<div class="live-header" style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:8px;">
            <div style="display:flex; align-items:center; gap:8px;">
              <div class="live-title">
                Live Feed
                <span class="live-dot" aria-hidden="true"></span>
                <span class="live-badge" aria-label="Live stream active">LIVE</span>
              </div>
              <div class="live-cam" id="live-cam-label">CAM 04 — Main Lobby</div>
            </div>
            
            <!-- NEW: Test Video Control -->
            <div class="test-video-control" style="display:flex; align-items:center; gap:8px; background:rgba(0,0,0,0.2); padding:4px 8px; border-radius:6px; border:1px solid var(--panel-border);">
              <input type="file" id="test-video-input" accept="video/*" style="display:none;" />
              <button id="test-video-btn" style="background:var(--panel-bg); color:var(--text-main); border:1px solid var(--panel-border); border-radius:4px; padding:4px 8px; font-size:10px; cursor:pointer; font-family:monospace; transition:background 0.2s;">Select Test Video</button>
              <div id="test-video-name" style="font-size:10px; color:var(--text-faint); max-width:140px; white-space:nowrap; overflow:hidden; text-overflow:ellipsis; font-family:monospace;">No video selected</div>
              <button id="run-analysis-btn" style="background:var(--accent); color:#fff; border:none; border-radius:4px; padding:4px 10px; font-size:10px; cursor:pointer; font-weight:600; font-family:monospace; transition:opacity 0.2s;" disabled>Run Analysis</button>
              <div id="analysis-status" style="font-size:10px; color:var(--text-secondary); margin-left:4px; display:none; font-family:monospace;"></div>
            </div>
          </div>"""
html = re.sub(header_pattern, header_new, html, flags=re.DOTALL, count=1)

# 7. Add video tag into live-viewport
viewport_pattern = r'(<div class="live-viewport" role="img" aria-label="Live CCTV feed with person tracking">)'
viewport_new = r"""\1
            <!-- NEW: Test Video Preview Layer -->
            <video id="test-video-preview" style="display:none; width:100%; height:100%; object-fit:cover; position:absolute; top:0; left:0; z-index:10;" loop muted playsinline controls></video>"""
html = re.sub(viewport_pattern, viewport_new, html, count=1)

# 8. Fix snapshot URL fallback for test videos in EventController.renderTable()
snapshot_pattern = r'<img src="\$\{ApiService\.snapshotUrl\(ev\.id\)\}"'
snapshot_new = r'<img src="${ev.test_video_url || ApiService.snapshotUrl(ev.id)}"'
html = re.sub(snapshot_pattern, snapshot_new, html, count=1)

# 9. Fix VideoModal.play() fallback for test videos
modal_pattern = r"(video\.src = ApiService\.clipUrl\(id\);)"
modal_new = r"""const ev = State.currentEvents.find(e => e.id === id);
      video.src = (ev && ev.test_video_url) ? ev.test_video_url : ApiService.clipUrl(id);"""
html = re.sub(modal_pattern, modal_new, html, count=1)

with open('NewDashboard.html.test', 'w') as f:
    f.write(html)

print("Check dom mapping:", "testVideoBtn" in html)
print("Check controller:", "TestVideoController" in html)
print("Check header:", "test-video-control" in html)
