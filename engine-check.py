import json, os, sys, tempfile
sys.path.insert(0, os.getcwd())
import numpy as np
from PIL import Image
from darkroom import lrpreset, lrrender

res = {}
img = Image.fromarray((np.random.RandomState(1).rand(360, 640, 3) * 255).astype(np.uint8))
try:
    res['identity'] = lrrender.render(img, {}).tobytes() == img.tobytes()
except Exception:
    res['identity'] = False
try:
    a = lrrender.render(img, {'Exposure2012': 0.4, 'GrainAmount': 40})
    b = lrrender.render(img, {'Exposure2012': 0.4, 'GrainAmount': 40})
    res['determinism'] = a.tobytes() == b.tobytes()
except Exception:
    res['determinism'] = False
try:
    lrpreset.parse_preset('no-such-file-darkroom.xmp')
    res['missing_file_raises'] = False
except FileNotFoundError:
    res['missing_file_raises'] = True
except Exception:
    res['missing_file_raises'] = False
bad = os.path.join(tempfile.gettempdir(), 'broken-darkroom-check.xmp')
with open(bad, 'w') as fh:
    fh.write('<x:xmpmeta><rdf:RDF><rdf:Description crs:Broken="1"')
try:
    lrpreset.parse_preset(bad)
    res['malformed_xmp_raises'] = False
except Exception:
    res['malformed_xmp_raises'] = True
try:
    lrrender.render(img, {'Exposure2012': 'banana', 'GrainAmount': None, 'SharpenRadius': 'x'})
    res['bad_values_tolerated'] = True
except Exception:
    res['bad_values_tolerated'] = False
try:
    xp = os.path.join(tempfile.mkdtemp(), 'selfmade-test.xmp')
    open(xp, 'w', encoding='utf-8').write('<x:xmpmeta xmlns:x="adobe:ns:meta/"><rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#"><rdf:Description xmlns:crs="http://ns.adobe.com/camera-raw-settings/1.0/" crs:Exposure2012="+0.30" crs:Contrast2012="+12" crs:Saturation="-6" crs:Highlights2012="-20"/></rdf:RDF></x:xmpmeta>')
    s, raw, fmt = lrpreset.parse_preset(xp)
    out = lrrender.render(img, s)
    res['preset_render'] = (out.size == img.size)
except Exception:
    res['preset_render'] = False
try:
    import scipy.ndimage
    res['blur_backend_scipy'] = True
except ImportError:
    res['blur_backend_scipy'] = False

print(json.dumps(res))
sys.exit(0 if all(res.values()) else 1)
