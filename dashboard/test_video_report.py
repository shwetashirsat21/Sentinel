import re

with open('NewDashboard.html.test', 'r') as f:
    html = f.read()

# Add to the report
report_addition = """
• Test Video Workflow:
  - Added TestVideoController for local video file selection and playback testing.
  - Injects a `test-video-preview` layer over the live CCTV SVG.
  - Simulates backend analysis natively (mock mode) to allow end-to-end UI testing without an active API.
  - Automatically normalizes mock output into the `State.currentEvents` pipeline."""

html = html.replace("• Migrated architecture/modules:", "• Migrated architecture/modules:" + report_addition)

with open('NewDashboard.html', 'w') as f:
    f.write(html)

