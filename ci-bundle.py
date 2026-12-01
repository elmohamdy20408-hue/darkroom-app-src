# CI helper: fetch and open the encrypted private test bundle, and seal outputs. Key comes from the DR_KEY Actions secret; nothing is printed except counts.
import os, sys, shutil, urllib.request, zipfile, pyzipper
K = os.environ['DR_KEY'].encode()
def dec(fid, root, pdir):
    u = 'https://drive.usercontent.google.com/download?id=%s&export=download&confirm=t' % fid
    tmp = 'dr-bundle.bin'; urllib.request.urlretrieve(u, tmp)
    with pyzipper.AESZipFile(tmp) as z:
        z.setpassword(K); n = len(z.namelist()); z.extractall(root)
    os.remove(tmp); os.makedirs(pdir, exist_ok=True)
    for s, d in (('couple-day-main.jpg', 'portrait-day.jpg'), ('couple-night.jpg', 'portrait-night.jpg')):
        if os.path.exists(os.path.join(root, 'portraits', s)): shutil.move(os.path.join(root, 'portraits', s), os.path.join(pdir, d))
    shutil.rmtree(os.path.join(root, 'portraits'), ignore_errors=True)
    print('bundle opened, entries', n, 'portraits', len(os.listdir(pdir)))
def enc(out, paths):
    c = 0
    with pyzipper.AESZipFile(out, 'w', compression=zipfile.ZIP_DEFLATED, compresslevel=1, encryption=pyzipper.WZ_AES) as z:
        z.setpassword(K)
        for p in paths:
            if os.path.isfile(p): z.write(p, p); c += 1
            elif os.path.isdir(p):
                for r, _, fs in os.walk(p):
                    for f in fs: z.write(os.path.join(r, f), os.path.join(r, f)); c += 1
    print('sealed', out, 'files', c, 'bytes', os.path.getsize(out))
if sys.argv[1] == 'dec': dec(sys.argv[2], sys.argv[3], sys.argv[4])
else: enc(sys.argv[2], sys.argv[3:])
