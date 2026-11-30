import re

with open('NewDashboard.html', 'r') as f:
    html = f.read()

# Use regex to replace the DOM mapping
dom_old_pattern = r"detailReasoningBlock:\(\)=> document\.getElementById\('detail-reasoning-block'\),\s*detailReasoningList:\(\)=> document\.getElementById\('detail-reasoning-list'\),"
dom_new = """    detailReasoningBlock:()=> document.getElementById('detail-reasoning-block'),
    detailReasoningList:()=> document.getElementById('detail-reasoning-list'),
    detailTimelineBlock:()=> document.getElementById('detail-timeline-block'),
    detailTimelineContent:()=> document.getElementById('detail-timeline-content'),
    detailAnomalyBlock:()=> document.getElementById('detail-anomaly-block'),
    detailAnomalyContent:()=> document.getElementById('detail-anomaly-content'),
    detailInteractionsBlock:()=> document.getElementById('detail-interactions-block'),
    detailInteractionsList:()=> document.getElementById('detail-interactions-list'),
    detailPeopleBlock:()=> document.getElementById('detail-people-block'),
    detailPeopleList:()=> document.getElementById('detail-people-list'),"""

html = re.sub(dom_old_pattern, dom_new, html, count=1)

# detail-reasoning-block replacement
detail_drawer_old_pattern = r'(<div id="detail-reasoning-block".*?</div>\s*</div>)'
detail_drawer_new = r"""\1
              <div id="detail-timeline-block" style="display:none; margin-top:8px;">
                <div class="detail-section-title">Timeline & Profile</div>
                <div id="detail-timeline-content" style="font-size:11px; color:var(--text-secondary); margin-top:4px;"></div>
              </div>
              <div id="detail-anomaly-block" style="display:none; margin-top:8px;">
                <div class="detail-section-title">Evidence & Anomalies</div>
                <div id="detail-anomaly-content" style="font-size:11px; color:var(--text-secondary); margin-top:4px;"></div>
              </div>
              <div id="detail-interactions-block" style="display:none; margin-top:8px;">
                <div class="detail-section-title">Social Interactions</div>
                <div id="detail-interactions-list" style="font-size:11px; color:var(--text-secondary); margin-top:4px;"></div>
              </div>
              <div id="detail-people-block" style="display:none; margin-top:8px;">
                <div class="detail-section-title">Tracked Entities</div>
                <div id="detail-people-list" style="font-size:11px; color:var(--text-secondary); margin-top:4px;"></div>
              </div>"""

html = re.sub(detail_drawer_old_pattern, detail_drawer_new, html, flags=re.DOTALL, count=1)

with open('NewDashboard.html.tmp', 'w') as f:
    f.write(html)

print("Replaced DOM?", "detailTimelineBlock" in html)
print("Replaced Drawer?", "detail-interactions-block" in html)

