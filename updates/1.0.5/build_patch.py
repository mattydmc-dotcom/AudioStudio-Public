import hashlib,json,shutil,subprocess,sys,tempfile
from pathlib import Path
root=Path.cwd();src=root/"updates/1.0.5"
old=root/"original/Engine/VideoStudio-original.exe"
new=root/"original/Engine/VideoStudio.exe"
out=root/"dist/AudioStudio-1.0.5-Video-Studio";out.mkdir(parents=True,exist_ok=True)
def hash(p):
    with p.open("rb") as f:return hashlib.file_digest(f,"sha256").hexdigest()
shutil.copy2(new,out/"VideoStudio.exe")
for n in ("Aggiorna-AudioStudio.cmd","apply_update.py","LEGGIMI.txt"):shutil.copy2(src/n,out/n)
(out/"manifest.json").write_text(json.dumps({"old":hash(old),"new":hash(new)},indent=2),encoding="utf-8")
with tempfile.TemporaryDirectory() as d:
    fake=Path(d);(fake/"Engine").mkdir()
    (fake/"FULL-PACKAGE.flag").write_text("1.0");(fake/"AudioStudio.exe").write_bytes(b"MZ")
    dest=fake/"Engine/VideoStudio.exe";shutil.copy2(old,dest)
    catalog=fake/"library.db";catalog.write_bytes(b"catalog")
    for _ in range(2):
        subprocess.run([sys.executable,"-I",str(out/"apply_update.py"),str(fake)],check=True)
        assert hash(dest)==hash(new) and catalog.read_bytes()==b"catalog"
print(shutil.make_archive(str(out),"zip",out))
