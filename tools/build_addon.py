"""Bundle the page into the companion add-on and build its zip.   python tools/build_addon.py [OUT.zip]
The page is index.html of this repository, so page and server always match."""
import os, shutil, sys, zipfile
root = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
addon = os.path.join(root, 'addon', 'script.cablebox42.editor')
shutil.copyfile(os.path.join(root, 'index.html'), os.path.join(addon, 'resources', 'www', 'index.html'))
out = sys.argv[1] if len(sys.argv) > 1 else os.path.join(root, 'script.cablebox42.editor.zip')
with zipfile.ZipFile(out, 'w', zipfile.ZIP_DEFLATED) as z:
    for d, _, files in os.walk(addon):
        if '__pycache__' in d: continue
        for f in files:
            if f.endswith('.pyc'): continue
            p = os.path.join(d, f); z.write(p, os.path.join('script.cablebox42.editor', os.path.relpath(p, addon)))
print('built', out)
