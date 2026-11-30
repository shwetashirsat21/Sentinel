import re

def extract_js(filename, out_filename):
    with open(filename, 'r') as f:
        content = f.read()
    scripts = re.findall(r'<script>(.*?)</script>', content, re.DOTALL)
    with open(out_filename, 'w') as f:
        f.write('\n'.join(scripts))

extract_js('index1.html', 'index1_scripts.js')
extract_js('NewDashboard.html', 'newdash_scripts.js')
