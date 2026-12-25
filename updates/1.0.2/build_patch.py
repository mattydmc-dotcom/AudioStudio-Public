import hashlib,json,shutil,subprocess,sys,tempfile
from pathlib import Path
ROOT=Path.cwd()
UPDATE=ROOT/'updates/1.0.2'
BASELINE=ROOT/'_baseline'
out=ROOT/'dist'/'AudioStudio-1.0.2-Video-Converter'
out.mkdir(parents=True,exist_ok=True)
files=['Launcher/home.py','Launcher/video_converter_host.py']
for name in files:
    dest=out/name;dest.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(ROOT/name,dest)
for name in ['apply_update.py','Aggiorna-AudioStudio.cmd','LEGGIMI.txt']:shutil.copy2(UPDATE/name,out/name)
manifest={name:hashlib.sha256((out/name).read_bytes()).hexdigest() for name in files}
(out/'payload-sha256.json').write_text(json.dumps(manifest,indent=2),encoding='utf-8')
with tempfile.TemporaryDirectory() as d:
    fake=Path(d);(fake/'FULL-PACKAGE.flag').write_text('1.0');(fake/'AudioStudio.exe').write_bytes(b'MZ')
    (fake/'Launcher').mkdir()
    for name in ['home.py','converter_host.py','portable_paths.py']:shutil.copy2(BASELINE/'Launcher'/name,fake/'Launcher'/name)
    data=fake/'Launcher'/'DATA';data.mkdir()
    catalog=fake/'catalog.sqlite';catalog.write_bytes(b'protected catalog fixture')
    config=data/'home.json';config.write_bytes(b'protected home setting fixture')
    for _ in range(2):
        subprocess.run([sys.executable,'-I',str(out/'apply_update.py'),str(fake)],check=True)
        assert catalog.read_bytes()==b'protected catalog fixture' and config.read_bytes()==b'protected home setting fixture'
        for name,digest in manifest.items():assert hashlib.sha256((fake/name).read_bytes()).hexdigest()==digest
archive=shutil.make_archive(str(out),'zip',out)
print(archive)
