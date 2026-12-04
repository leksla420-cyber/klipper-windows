# Add windows-polyfills.js to the Fluidd web files (older browsers on
# Windows 7/8.1) and update the service worker cache list to match.
#   python3 patch_fluidd.py FLUIDD_DIR POLYFILL_JS
import hashlib, os, re, shutil, sys

web, poly = sys.argv[1], sys.argv[2]
shutil.copyfile(poly, os.path.join(web, "windows-polyfills.js"))
index_path = os.path.join(web, "index.html")
with open(index_path, encoding="utf-8") as f:
    index = f.read()
if "windows-polyfills.js" not in index:
    tag = '<script src="./windows-polyfills.js"></script>\n    '
    assert '<script type="module"' in index, "index.html: no module script"
    index = index.replace('<script type="module"', tag + '<script type="module"', 1)
    with open(index_path, "w", encoding="utf-8", newline="\n") as f:
        f.write(index)

def md5(path):
    with open(path, "rb") as f:
        return hashlib.md5(f.read()).hexdigest()

sw_path = os.path.join(web, "sw.js")
with open(sw_path, encoding="utf-8") as f:
    sw = f.read()
entry = '{"revision":"%s","url":"index.html"},{"revision":"%s","url":"windows-polyfills.js"}' % (
    md5(index_path), md5(os.path.join(web, "windows-polyfills.js")))
sw, count = re.subn(r'\{"revision":"[0-9a-f]{32}","url":"index\.html"\}'
                    r'(,\{"revision":"[0-9a-f]{32}","url":"windows-polyfills\.js"\})?',
                    lambda m: entry, sw, count=1)
assert count == 1, "sw.js: index.html entry not found"
with open(sw_path, "w", encoding="utf-8", newline="\n") as f:
    f.write(sw)
print("fluidd patched: index.html + windows-polyfills.js, sw.js updated")
