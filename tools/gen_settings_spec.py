"""Rebuild the settings list inside index.html from the add-on's own files.
usage: python tools/gen_settings_spec.py PATH/TO/script.cablebox42 [MADE_FOR_VERSION]
   (the folder with addon.xml; MADE_FOR_VERSION defaults to its addon.xml version, pass it when addon.xml is not yet bumped)
Reads resources/settings.xml and the English strings.po; shows the visible, editable settings
(not hidden ones, not action buttons, not read-only status rows) grouped as the add-on groups them."""
import json, os, re, sys, xml.etree.ElementTree as ET

# Choices that a CableBox 42 older than the given version does not know (the editor hides or refuses them there).
OPTION_SINCE = {'banner_secs': {'Off': '1.2.3'}}

root = sys.argv[1]
po = open(os.path.join(root, 'resources/language/resource.language.en_gb/strings.po'), encoding='utf-8').read()
S = {}
for m in re.finditer(r'msgctxt "#(\d+)"\s*\nmsgid "((?:[^"\\]|\\.)*)"', po):
    S[m.group(1)] = bytes(m.group(2), 'utf-8').decode('unicode_escape').encode('latin-1', 'ignore').decode('utf-8', 'ignore') if '\\' in m.group(2) else m.group(2)
ver = re.search(r'<addon[^>]*\sversion="([^"]+)"', open(os.path.join(root, 'addon.xml'), encoding='utf-8').read()).group(1)
if len(sys.argv) > 2: ver = sys.argv[2]
tree = ET.parse(os.path.join(root, 'resources/settings.xml')).getroot()
cats = []
for c in tree.findall('category'):
    rows = []
    for s in c.findall('setting'):
        t, label = s.get('type'), S.get(s.get('label', ''), s.get('label'))
        if t == 'lsep':
            rows.append({'h': label}); continue
        if t == 'action' or s.get('visible') == 'false' or s.get('enable') == 'false' or not s.get('id'):
            continue
        r = {'id': s.get('id'), 't': t, 'l': label, 'd': s.get('default', '')}
        if t == 'enum': r['o'] = [S.get(i, i) for i in s.get('lvalues').split('|')]
        if t == 'labelenum': r['o'] = s.get('values').split('|')
        if s.get('id') in OPTION_SINCE: r['since'] = OPTION_SINCE[s.get('id')]
        if t == 'folder': r['src'] = s.get('source', '')
        if s.get('enable') and s.get('enable').startswith(('eq', '!eq')): r['dep'] = s.get('enable')
        rows.append(r)
    rows = [r for i, r in enumerate(rows) if not ('h' in r and (i + 1 == len(rows) or 'h' in rows[i + 1]))]
    if any('id' in r for r in rows): cats.append({'l': S.get(c.get('label'), c.get('label')), 'rows': rows})
spec = json.dumps({'addon': ver, 'cats': cats}, ensure_ascii=False, separators=(',', ':'))
p = os.path.join(os.path.dirname(__file__), '..', 'index.html')
h = open(p, encoding='utf-8').read()
h2 = re.sub(r'(<script id="spec" type="application/json">).*?(</script>)', lambda m: m.group(1) + spec.replace('</', '<\\/') + m.group(2), h, flags=re.S)
assert h2 != h or '"addon":"%s"' % ver in h, 'spec marker not found'
open(p, 'w', encoding='utf-8').write(h2)
print('settings spec for add-on', ver, ':', sum(1 for c in cats for r in c['rows'] if 'id' in r), 'settings in', len(cats), 'groups')
