import hashlib,json,shutil,subprocess,sys,tempfile
from pathlib import Path
ROOT=Path.cwd()
UPDATE=ROOT/"updates/1.0.6"
out=ROOT/"dist"/"AudioStudio-1.0.6-Music-Library"
out.mkdir(parents=True,exist_ok=True)
expected=json.loads((UPDATE/"expected.json").read_text())
for name in [*expected,"expected.json","apply_update.py","Aggiorna-AudioStudio.cmd","LEGGIMI.txt"]:
    d=out/name;d.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(UPDATE/name,d)
manifest={name:hashlib.sha256((out/name).read_bytes()).hexdigest() for name in expected}
(out/"payload-sha256.json").write_text(json.dumps(manifest,indent=2),encoding="utf-8")
with tempfile.TemporaryDirectory() as d:
    fake=Path(d);(fake/"FULL-PACKAGE.flag").write_text("1.0");(fake/"AudioStudio.exe").write_bytes(b"MZ")
    for name,hashes in expected.items():
        if not hashes:
            (fake/name).parent.mkdir(parents=True,exist_ok=True);continue
        old=ROOT/"updates/1.0.4"/name
        if not old.is_file():old=ROOT/"_src/library"/name.removeprefix("Apps/MusicLibrary/")
        dest=fake/name;dest.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(old,dest)
    catalog=fake/"catalog.sqlite";catalog.write_bytes(b"protected catalog")
    for _ in range(2):
        subprocess.run([sys.executable,"-I",str(out/"apply_update.py"),str(fake)],check=True)
        assert catalog.read_bytes()==b"protected catalog"
        for name,digest in manifest.items():assert hashlib.sha256((fake/name).read_bytes()).hexdigest()==digest
print(shutil.make_archive(str(out),"zip",out))
