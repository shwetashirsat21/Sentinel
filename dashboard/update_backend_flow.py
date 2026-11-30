import re

with open('NewDashboard.html', 'r') as f:
    html = f.read()

# 1. Replace AnalysisService
analysis_pattern = r"(const AnalysisService = \{.*?\n  };\n\n  const TestVideoController = \{)"

new_analysis = """const AnalysisService = {
    async analyzeVideo(file) {
      const endpoint = AppConfig.ANALYZEVIDEOENDPOINT || '/analyze-video';
      try {
        const formData = new FormData();
        formData.append('video', file);
        
        console.log(`[AnalysisService] Request URL: ${AppConfig.API}${endpoint}`);
        const response = await fetch(`${AppConfig.API}${endpoint}`, {
          method: 'POST',
          body: formData
        });
        
        if (!response.ok) {
          console.warn(`[AnalysisService] Backend analysis failed: HTTP ${response.status}`);
          return null;
        }
        
        const data = await response.json();
        console.log(`[AnalysisService] Response received:`, data);
        return data;
      } catch (err) {
        console.warn("[AnalysisService] Backend unavailable or failed:", err);
        return null;
      }
    },

    extractSummaryFromBackendResult(result) {
      if (!result) return null;
      if (typeof result === 'string') return { summary: result };
      
      let core = result;
      if (result.analysis) core = result.analysis;
      if (result.result) core = result.result;
      if (result.candidates && result.candidates[0]) {
        const text = result.candidates[0].content?.parts?.[0]?.text || '';
        return { summary: text };
      }
      if (core.events && core.events.length > 0) {
        return core.events; 
      }
      
      return {
        summary: core.summary || core.text || core.description || JSON.stringify(core),
        risk_level: core.risk_level || core.severity || 'MEDIUM',
        confidence: core.confidence || core.score || 0.85,
        reasoning: core.reasoning || core.incidents || ["Analysis successful"]
      };
    },

    normalizeAnalysisToEvents(result, selectedVideoMeta) {
      const extracted = this.extractSummaryFromBackendResult(result);
      if (!extracted) return null;
      
      if (Array.isArray(extracted)) {
        return extracted.map(ev => ({
          ...ev,
          test_video_url: selectedVideoMeta.url
        }));
      }
      
      if (extracted.summary) {
        const summaryText = typeof extracted.summary === 'string' ? extracted.summary : JSON.stringify(extracted.summary);
        
        let risk = extracted.risk_level || 'LOW';
        if (risk === 'LOW') {
           const lowerSummary = summaryText.toLowerCase();
           if (lowerSummary.includes('abuse') || lowerSummary.includes('fight') || lowerSummary.includes('aggressive')) risk = 'HIGH';
           else if (lowerSummary.includes('abnormal') || lowerSummary.includes('suspicious')) risk = 'MEDIUM';
        }

        return [{
          id: 'test_real_' + Math.random().toString(36).substring(2, 10),
          timestamp: new Date().toISOString(),
          zone: 'Test Video Analysis',
          duration: "10.0",
          risk_level: risk,
          event_type: 'backend_analysis',
          summary: summaryText,
          confidence: extracted.confidence || 0.90,
          people_count: extracted.people_count || 1,
          avg_speed: "10.0",
          reasoning: JSON.stringify(Array.isArray(extracted.reasoning) ? extracted.reasoning : [extracted.reasoning]),
          posture_history: "[]",
          interactions: "[]",
          videodb_semantic: JSON.stringify({
            timeline: ["00:00 - Video started", "00:05 - Backend analysis applied"],
            review_priority: risk === 'HIGH' ? "urgent" : "watch"
          }),
          interaction_graph: "{}",
          floor_evidence: "{}",
          scene_anomaly: "{}",
          test_video_url: selectedVideoMeta.url
        }];
      }
      
      return null;
    }
  };

  const TestVideoController = {"""

html = re.sub(analysis_pattern, lambda m: new_analysis, html, flags=re.DOTALL)

# 2. Replace TestVideoController.runAnalysis()
run_analysis_pattern = r"(    async runAnalysis\(\) \{.*?\n    \},\n\n    generateMockEvent)"

new_run_analysis = """    async runAnalysis() {
      if (!State.selectedTestVideoFile) return;
      
      State.isRunningAnalysis = true;
      const runBtn = DOM.runAnalysisBtn();
      
      runBtn.disabled = true;
      runBtn.textContent = "Analyzing...";
      
      this.updateDebugLog("Backend request started...");

      let rawResult = await AnalysisService.analyzeVideo(State.selectedTestVideoFile);
      let normalizedEvents = null;
      let usedMock = false;

      if (rawResult) {
        this.updateDebugLog("Backend connected successfully. Response parsed.");
        console.log("[AnalysisService] Parsed summary:", rawResult);
        normalizedEvents = AnalysisService.normalizeAnalysisToEvents(rawResult, {
          name: State.selectedTestVideoName,
          url: State.selectedTestVideoUrl
        });
      }

      if (!normalizedEvents || normalizedEvents.length === 0) {
        console.log("[AnalysisService] Falling back to mock mode because backend unavailable or result unparseable.");
        this.updateDebugLog("Backend unavailable -> using MOCK fallback");
        const mockEvent = this.generateMockEvent(State.selectedTestVideoName);
        normalizedEvents = [mockEvent];
        usedMock = true;
      }

      const logMsg = usedMock 
          ? `Events normalized: ${normalizedEvents.length} | Selected event: ${normalizedEvents[0].id} (MOCK)`
          : `Real analysis mode active | Events normalized: ${normalizedEvents.length} | Selected event: ${normalizedEvents[0].id}`;
      this.updateDebugLog(logMsg);

      State.currentEvents = [...normalizedEvents, ...State.currentEvents];
      State.selectedEventId = normalizedEvents[0].id;
      
      EventController.renderTable();
      RenderService.renderAIAnalysis();
      StatsController.update();
      AlertController.check();

      State.detailDrawerOpen = true;
      const drawer = DOM.detailDrawer();
      if (drawer) drawer.classList.add('open');
      const aiLabel = DOM.aiLinkLabel();
      if (aiLabel) aiLabel.textContent = 'Hide Analysis';

      State.isRunningAnalysis = false;
      runBtn.textContent = "Run Analysis";
      runBtn.disabled = false;
      
      setTimeout(() => {
        const statusEl = DOM.analysisStatus();
        if (statusEl && statusEl.textContent.includes(normalizedEvents[0].id)) {
          statusEl.style.display = 'none';
        }
      }, 6000);
    },

    generateMockEvent"""

html = re.sub(run_analysis_pattern, lambda m: new_run_analysis, html, flags=re.DOTALL)

with open('NewDashboard.html.updated', 'w') as f:
    f.write(html)

print("Updated AnalysisService?", "extractSummaryFromBackendResult" in html)
print("Updated runAnalysis?", "Real analysis mode active" in html)

