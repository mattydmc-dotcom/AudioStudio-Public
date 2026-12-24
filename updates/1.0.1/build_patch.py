import hashlib,json,os,shutil,subprocess,sys
from pathlib import Path
ROOT=Path.cwd()
UPDATE=ROOT/'updates/1.0.1'
sys.path.insert(0,str(ROOT/'Launcher'))
import build_launchers as original
# Use original icon graphics; compile only the revised Player launcher.
sys.path.pop(0)
import importlib.util
spec=importlib.util.spec_from_file_location('new_launcher',UPDATE/'Launcher/build_launchers.py')
new=importlib.util.module_from_spec(spec);spec.loader.exec_module(new)
out=ROOT/'dist'/'AudioStudio-1.0.1-Aggiornamento'
out.mkdir(parents=True,exist_ok=True)
expected=json.loads((UPDATE/'expected.json').read_text())
for name in [*expected,'expected.json','apply_update.py','Aggiorna-AudioStudio.cmd','LEGGIMI.txt']:
    dest=out/name;dest.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(UPDATE/name,dest)
from PySide6.QtWidgets import QApplication
app=QApplication([])
stage=ROOT/'patch-build';stage.mkdir(exist_ok=True)
original.make_icons(stage)
src=stage/'player.cs';src.write_text(new.CS.replace('APP_MODE','player').replace('APP_TITLE','AudioStudio Player'),encoding='utf-8')
compiler=Path(os.environ['WINDIR'])/'Microsoft.NET/Framework64/v4.0.30319/csc.exe'
exe=out/'AudioStudio Player.exe'
subprocess.run([str(compiler),'/nologo','/target:winexe','/platform:anycpu','/optimize+','/reference:System.Windows.Forms.dll',f'/win32icon:{stage/"player.ico"}',f'/out:{exe}',str(src)],check=True)
assert exe.read_bytes()[:2]==b'MZ'
manifest={name:hashlib.sha256((out/name).read_bytes()).hexdigest() for name in [*expected,exe.name]}
(out/'payload-sha256.json').write_text(json.dumps(manifest,indent=2),encoding='utf-8')
# Smoke patch application against a disposable 1.0 directory (not real catalog).
fake=ROOT/'patch-install-test';fake.mkdir(exist_ok=True)
(fake/'FULL-PACKAGE.flag').write_text('1.0')
(fake/'AudioStudio.exe').write_bytes(b'MZ')
(fake/'AudioStudio Player.exe').write_bytes(b'MZ')
for name in expected:
    source=ROOT/name if name.startswith('Launcher/') else ROOT/'_src/library'/name.removeprefix('Apps/MusicLibrary/')
    dest=fake/name;dest.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(source,dest)
data=fake/'Dati-Collaudo-Music-Library'/'music_library';data.mkdir(parents=True);(data/'catalog.sqlite').write_bytes(b'untouched catalog fixture')
subprocess.run([sys.executable,'-I',str(out/'apply_update.py'),str(fake)],check=True)
assert (data/'catalog.sqlite').read_bytes()==b'untouched catalog fixture'
for name,digest in manifest.items():assert hashlib.sha256((fake/name).read_bytes()).hexdigest()==digest
archive=shutil.make_archive(str(out),'zip',out)
print(archive)
