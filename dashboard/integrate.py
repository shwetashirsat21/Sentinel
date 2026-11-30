import re

with open('NewDashboard.html', 'r') as f:
    html = f.read()

# 1. Update the detail drawer HTML to include containers for timeline, anomaly, interactions, and people list
detail_drawer_old = """              <div id="detail-reasoning-block" style="display:none;">
                <div class="detail-section-title" style="margin-top:6px;">Security Reasoning</div>
                <ul class="reasoning-list-new" id="detail-reasoning-list"></ul>
              </div>"""

detail_drawer_new = """              <div id="detail-reasoning-block" style="display:none;">
                <div class="detail-section-title" style="margin-top:6px;">Security Reasoning</div>
                <ul class="reasoning-list-new" id="detail-reasoning-list"></ul>
              </div>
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

html = html.replace(detail_drawer_old, detail_drawer_new)

# 2. Add selectors to DOM map
dom_old = """    detailReasoningBlock:()=> document.getElementById('detail-reasoning-block'),
    detailReasoningList:()=> document.getElementById('detail-reasoning-list'),"""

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

html = html.replace(dom_old, dom_new)

# Write the file temporarily to check if replacements succeeded
with open('NewDashboard.html.tmp', 'w') as f:
    f.write(html)

print("Detail drawer replaced:", detail_drawer_old in html)
print("DOM replaced:", dom_old in html)

