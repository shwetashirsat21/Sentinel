import re

with open('NewDashboard.html.tmp', 'r') as f:
    html = f.read()

new_render_detail_drawer = """    _renderDetailDrawer(ev) {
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
        let eventType = (ev.event_type || 'Normal Activity').replace(/_/g, ' ').replace(/\b\w/g, c => c.toUpperCase());
        if (eventType.toLowerCase().includes("abnormal")) eventType = "Review Required";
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
            <div class="detail-metric-label">Classification</div>
            <div class="detail-metric-val" style="white-space:nowrap; overflow:hidden; text-overflow:ellipsis;" title="${eventType}">${eventType}</div>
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
          rl.innerHTML = reasoningArr.map(r => `<li>${r}</li>`).join('');
        }
      }

      // VideoDB Semantic (Timeline & Profile)
      const vdb = Utils.safeParse(ev.videodb_semantic, {});
      const tlBlock = DOM.detailTimelineBlock();
      const tlContent = DOM.detailTimelineContent();
      
      let timelineHtml = "";
      if (vdb.timeline && Array.isArray(vdb.timeline)) {
        timelineHtml = `<div style="margin-bottom:6px;"><strong>Semantic Timeline:</strong><br>` + 
          vdb.timeline.map(item => {
            const parts = item.split(" - ");
            if (parts.length >= 2) return `<div><span style="font-family:monospace;color:var(--accent)">${parts[0]}</span> - ${parts.slice(1).join(" - ")}</div>`;
            return `<div>${item}</div>`;
          }).join('') + `</div>`;
      }

      let profileHtml = "";
      if (vdb.evidence_profile || vdb.activity_profile || vdb.observable_assessment) {
        const profileTags = vdb.evidence_profile || vdb.activity_profile || [];
        const assessment = vdb.observable_assessment || vdb.behavior_assessment || "Observable activity recorded.";
        const uncertainty = vdb.uncertainty_notes || "";
        profileHtml = `<div style="background:rgba(255,255,255,0.03); border:1px solid var(--panel-border); border-radius:4px; padding:6px; margin-top:4px;">
            <div style="font-weight:600; color:var(--text-main); margin-bottom:2px;">${assessment}</div>
            ${uncertainty ? `<div style="font-size:10px;color:var(--text-faint);margin-bottom:4px;">Uncertainty: ${uncertainty}</div>` : ''}
            <div style="display:flex; flex-wrap:wrap; gap:4px;">
              ${profileTags.map(tag => `<span style="background:rgba(0,122,255,0.1); color:var(--accent); padding:2px 6px; border-radius:12px; font-size:9px; text-transform:uppercase;">${tag.replace(/_/g, ' ')}</span>`).join('')}
            </div>
          </div>`;
      }

      if (tlBlock && tlContent) {
        if (timelineHtml || profileHtml) {
          tlBlock.style.display = 'block';
          tlContent.innerHTML = timelineHtml + profileHtml;
        } else {
          tlBlock.style.display = 'none';
        }
      }

      // Anomaly & Evidence
      const anBlock = DOM.detailAnomalyBlock();
      const anContent = DOM.detailAnomalyContent();
      const floorEv = Utils.safeParse(ev.floor_evidence, {});
      const anomalyEv = Utils.safeParse(ev.scene_anomaly, {});
      
      const floorActive = floorEv.floor_contact;
      const motionless = floorEv.motionless_duration || 0.0;
      const drop = floorEv.vertical_drop_detected;
      const anomalyScore = anomalyEv.scene_anomaly_score || 0.0;
      const reasons = anomalyEv.anomaly_reasons || [];
      
      let anomalyClass = anomalyScore >= 0.7 ? "var(--critical)" : (anomalyScore >= 0.4 ? "var(--warning)" : "var(--success)");
      let reasonsHtml = reasons.map(r => `<div style="margin-top:2px;">• ${r}</div>`).join('');
      if (!reasonsHtml) reasonsHtml = '<div style="color:var(--text-faint);">Standard spatial metrics observed.</div>';

      if (anBlock && anContent) {
        if (floorActive || motionless > 0 || drop || anomalyScore > 0) {
          anBlock.style.display = 'block';
          anContent.innerHTML = `
            <div>
              <div style="display:flex; justify-content:space-between; margin-bottom:4px; font-weight:600;">
                <span>Behavioral Evidence</span>
                <span style="color:${anomalyClass}">${(anomalyScore * 100).toFixed(0)}%</span>
              </div>
              <div style="height:4px; background:rgba(0,0,0,0.2); border-radius:2px; overflow:hidden;">
                <div style="height:100%; width:${anomalyScore * 100}%; background:${anomalyClass}; transition:width 0.3s;"></div>
              </div>
              <div style="margin-top:4px;">${reasonsHtml}</div>
            </div>
            <div style="display:grid; grid-template-columns:1fr 1fr 1fr; gap:4px; margin-top:8px;">
              <div style="background:rgba(255,255,255,0.03); border:1px solid ${floorActive ? 'var(--critical)' : 'var(--panel-border)'}; border-radius:4px; padding:6px; text-align:center;">
                <div style="font-size:9px; color:var(--text-faint); text-transform:uppercase;">Floor Contact</div>
                <div style="font-weight:600; color:${floorActive ? 'var(--critical)' : 'var(--text-main)'}; margin-top:2px;">${floorActive ? 'ACTIVE' : 'NONE'}</div>
              </div>
              <div style="background:rgba(255,255,255,0.03); border:1px solid ${motionless > 3.0 ? 'var(--warning)' : 'var(--panel-border)'}; border-radius:4px; padding:6px; text-align:center;">
                <div style="font-size:9px; color:var(--text-faint); text-transform:uppercase;">Motionless</div>
                <div style="font-weight:600; color:${motionless > 3.0 ? 'var(--warning)' : 'var(--text-main)'}; margin-top:2px;">${motionless.toFixed(1)}s</div>
              </div>
              <div style="background:rgba(255,255,255,0.03); border:1px solid ${drop ? 'var(--critical)' : 'var(--panel-border)'}; border-radius:4px; padding:6px; text-align:center;">
                <div style="font-size:9px; color:var(--text-faint); text-transform:uppercase;">Vert. Drop</div>
                <div style="font-weight:600; color:${drop ? 'var(--critical)' : 'var(--text-main)'}; margin-top:2px;">${drop ? 'DETECTED' : 'NONE'}</div>
              </div>
            </div>
          `;
        } else {
          anBlock.style.display = 'none';
        }
      }

      // Social Interactions
      const intBlock = DOM.detailInteractionsBlock();
      const intList = DOM.detailInteractionsList();
      let interactions = Utils.safeParse(ev.interactions, []);
      
      if (intBlock && intList) {
        if (interactions.length > 0) {
          intBlock.style.display = 'block';
          intList.innerHTML = interactions.map(i => {
            const type = i.interaction_type || i.type || "close_contact";
            const elevated = type.includes("instability") || type.includes("convergence") || (i.approach_velocity || 0) > 20;
            const desc = i.description || `${type.replace(/_/g, ' ')} ID:${i.participants[0]}↔ID:${i.participants[1]}`;
            return `<div style="background:rgba(255,255,255,0.03); border-left:2px solid ${elevated ? 'var(--warning)' : 'var(--accent)'}; padding:6px; margin-bottom:4px; border-radius:0 4px 4px 0;">
              ${desc}
            </div>`;
          }).join('');
        } else {
          intBlock.style.display = 'none';
        }
      }

      // Tracked Entities
      const pplBlock = DOM.detailPeopleBlock();
      const pplList = DOM.detailPeopleList();
      let postureHistory = Utils.safeParse(ev.posture_history, []);
      
      if (pplBlock && pplList) {
        if (postureHistory.length > 0) {
          pplBlock.style.display = 'block';
          pplList.innerHTML = postureHistory.map(p => {
            const pos = (p.posture || "standing").toLowerCase();
            let color = "var(--text-main)";
            if (["crouching", "kneeling", "crawling"].includes(pos)) color = "var(--warning)";
            if (["lying", "lying_down", "possible_collapse"].includes(pos)) color = "var(--critical)";
            if (["compact_upper_body", "torso_lowered", "leaning", "bending"].includes(pos)) color = "var(--accent)";
            return `<div style="display:flex; justify-content:space-between; background:rgba(255,255,255,0.03); border:1px solid var(--panel-border); padding:6px; margin-bottom:4px; border-radius:4px;">
              <span style="font-weight:600;">ID:${String(p.track_id).padStart(2, '0')}</span>
              <span style="color:${color}; text-transform:uppercase; font-size:9px;">${pos.replace(/_/g, ' ')}</span>
              <span style="font-family:monospace; color:var(--text-faint);">${(ev.avg_speed || 12).toFixed(0)}px/s</span>
            </div>`;
          }).join('');
        } else {
          pplBlock.style.display = 'none';
        }
      }

      // Update interaction graph canvas (hidden by default in NewDashboard but updated)
      const ig = Utils.safeParse(ev.interaction_graph, {});
      if (ig.nodes || ig.temporal_sequences || ig.motion_energy) {
        AnalyticsController.drawInteractionGraph(ig);
        
        // Append temporal chains to anomalies if they exist
        if (anBlock && anContent && ig.temporal_sequences && ig.temporal_sequences.chains && ig.temporal_sequences.chains.length) {
          const chainsHtml = ig.temporal_sequences.chains.map(c => `
            <div style="margin-top:4px; padding:6px; background:rgba(0,122,255,0.05); border-left:2px solid var(--accent); border-radius:0 4px 4px 0;">
              <strong style="color:var(--accent);">${(c.chain_id || 'sequence').replace(/_/g, ' ')}</strong>
              <div style="margin-top:2px;">${(c.steps || []).join(' → ')}</div>
            </div>
          `).join('');
          anContent.innerHTML += `<div style="margin-top:8px;"><div style="font-weight:600; margin-bottom:4px;">Temporal Chains</div>${chainsHtml}</div>`;
          anBlock.style.display = 'block';
        }
      }
    }"""

pattern = r"    _renderDetailDrawer\(ev\) \{.*?      if \(ig\.nodes\) AnalyticsController\.drawInteractionGraph\(ig\);\n    \}"
new_html = re.sub(pattern, lambda m: new_render_detail_drawer, html, flags=re.DOTALL)

with open('NewDashboard.html.new', 'w') as f:
    f.write(new_html)

print("Replaced _renderDetailDrawer?", new_render_detail_drawer in new_html)
