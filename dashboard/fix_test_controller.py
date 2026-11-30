import re

with open('NewDashboard.html', 'r') as f:
    html = f.read()

# Replace the entire TestVideoController block
old_ctrl_pattern = r"(const TestVideoController = \{.*?\n  };\n\n  /\* ══════════════════════════════════════\n     EVENT CONTROLLER)"

new_ctrl = """const AnalysisService = {
    async analyzeVideo(file) {
      // Try to send to a backend endpoint (e.g. Gemini analysis)
      const endpoint = AppConfig.ANALYZEVIDEOENDPOINT || '/analyze-video';
      try {
        const formData = new FormData();
        formData.append('video', file);
        
        const response = await fetch(`${AppConfig.API}${endpoint}`, {
          method: 'POST',
          body: formData
        });
        
        if (!response.ok) throw new Error(`Backend analysis failed: ${response.status}`);
        return await response.json();
      } catch (err) {
        console.warn("[AnalysisService] Backend unavailable or failed:", err);
        return null;
      }
    },

    normalizeAnalysisToEvents(result, selectedVideoMeta) {
      // Priority 1: Backend returns array of events
      if (result && Array.isArray(result.events)) {
        return result.events.map(ev => ({
          ...ev,
          test_video_url: selectedVideoMeta.url
        }));
      }
      
      // Priority 2: Backend returns a single summary string or object
      if (result && (typeof result === 'string' || result.summary)) {
        const summaryText = typeof result === 'string' ? result : result.summary;
        return [{
          id: 'test_gen_' + Math.random().toString(36).substring(2, 10),
          timestamp: new Date().toISOString(),
          zone: 'Test Video Analysis',
          duration: "10.0",
          risk_level: result.risk_level || 'MEDIUM',
          event_type: result.event_type || 'backend_analysis',
          summary: summaryText,
          confidence: result.confidence || 0.90,
          people_count: result.people_count || 1,
          avg_speed: "10.0",
          reasoning: JSON.stringify(result.reasoning || ["Video analyzed by backend", "Summary generated"]),
          posture_history: "[]",
          interactions: "[]",
          videodb_semantic: JSON.stringify({
            timeline: ["00:00 - Video started", "00:05 - Backend analysis applied"],
            review_priority: "watch"
          }),
          interaction_graph: "{}",
          floor_evidence: "{}",
          scene_anomaly: "{}",
          test_video_url: selectedVideoMeta.url
        }];
      }
      
      return null; // Signals fallback to mock is needed
    }
  };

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
        this.updateDebugLog(`Video selected: ${file.name}`);
      });

      runBtn.addEventListener('click', () => this.runAnalysis());
    },

    updateDebugLog(msg) {
      const statusEl = DOM.analysisStatus();
      if (!statusEl) return;
      statusEl.style.display = 'block';
      statusEl.textContent = msg;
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
      
      runBtn.disabled = true;
      runBtn.textContent = "Analyzing...";
      
      this.updateDebugLog("Analysis started... querying backend");

      // Attempt backend analysis
      let rawResult = await AnalysisService.analyzeVideo(State.selectedTestVideoFile);
      let normalizedEvents = null;
      let usedMock = false;

      if (rawResult) {
        this.updateDebugLog("Analysis response received from backend");
        normalizedEvents = AnalysisService.normalizeAnalysisToEvents(rawResult, {
          name: State.selectedTestVideoName,
          url: State.selectedTestVideoUrl
        });
      }

      // Fallback to mock if backend fails or returns unparseable
      if (!normalizedEvents || normalizedEvents.length === 0) {
        this.updateDebugLog("Backend unavailable. Fallback mock mode used.");
        const mockEvent = this.generateMockEvent(State.selectedTestVideoName);
        normalizedEvents = [mockEvent];
        usedMock = true;
      }

      this.updateDebugLog(`Events normalized: ${normalizedEvents.length} | Selected event: ${normalizedEvents[0].id} ${usedMock ? '(MOCK)' : ''}`);

      // Integrate into existing pipeline
      State.currentEvents = [...normalizedEvents, ...State.currentEvents]; // Prepend new events
      State.selectedEventId = normalizedEvents[0].id;
      
      // Force UI updates
      EventController.renderTable();
      RenderService.renderAIAnalysis();
      StatsController.update();
      AlertController.check();

      // Open detail drawer explicitly to show results
      State.detailDrawerOpen = true;
      const drawer = DOM.detailDrawer();
      if (drawer) drawer.classList.add('open');
      const aiLabel = DOM.aiLinkLabel();
      if (aiLabel) aiLabel.textContent = 'Hide Analysis';

      State.isRunningAnalysis = false;
      runBtn.textContent = "Run Analysis";
      runBtn.disabled = false;
      
      // Clear debug log after a few seconds
      setTimeout(() => {
        const statusEl = DOM.analysisStatus();
        if (statusEl && statusEl.textContent.includes(normalizedEvents[0].id)) {
          statusEl.style.display = 'none';
        }
      }, 6000);
    },

    generateMockEvent(fileName) {
      const isAbuse = fileName.toLowerCase().includes('abuse') || fileName.toLowerCase().includes('fight');
      const risk = isAbuse ? 'HIGH' : 'LOW';
      const type = isAbuse ? 'physical_altercation' : 'normal_activity';
      const summary = isAbuse ? `Aggressive physical altercation detected in test video: ${fileName}` : `Standard motion detected in test video: ${fileName}. Routine behavior observed across all analyzed frames.`;
      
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
        reasoning: JSON.stringify([
          "Detected human motion", 
          "Evaluated spatial dynamics", 
          isAbuse ? "Identified rapid aggressive movement" : "Motion within standard parameters",
          "Generated mock analysis fallback"
        ]),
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

html = re.sub(old_ctrl_pattern, new_ctrl, html, flags=re.DOTALL, count=1)

with open('NewDashboard.html.fix', 'w') as f:
    f.write(html)

print("Replaced ctrl?", "AnalysisService" in html)
