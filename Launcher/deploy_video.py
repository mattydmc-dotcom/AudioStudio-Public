"""Copy Qt/QML plugins and the native dependency closure from MSYS2."""
import re
import shutil
import subprocess
import sys
from pathlib import Path

def deploy(out,prefix,exe):
    out.mkdir(parents=True,exist_ok=True)
    shutil.copy2(exe,out/'VideoStudio.exe')
    for name in ('ffmpeg.exe','ffprobe.exe'):
        shutil.copy2(prefix/'bin'/name,out/name)
    for name in ('plugins','qml'):
        source=next((p for p in (prefix/'share/qt6'/name,prefix/'lib/qt6'/name,prefix/'lib'/name,prefix/name) if p.is_dir()),None)
        if source is None:raise ValueError('Qt directory not found: '+name)
        shutil.copytree(source,out/name,dirs_exist_ok=True)
    (out/'qt.conf').write_text('[Paths]\nPrefix=.\nPlugins=plugins\nQmlImports=qml\n',encoding='utf-8')
    pending=list(out.rglob('*.exe'))+list(out.rglob('*.dll'))
    seen=set()
    while pending:
        p=pending.pop()
        if p in seen:continue
        seen.add(p)
        deps=subprocess.check_output(['objdump','-p',str(p)],text=True,errors='replace')
        for dll in re.findall(r'DLL Name:\s*(\S+)',deps):
            src=prefix/'bin'/dll
            dest=out/dll
            if src.is_file() and not dest.exists():
                shutil.copy2(src,dest);pending.append(dest)
    shutil.copytree(prefix/'share/licenses',out/'licenses',dirs_exist_ok=True)
    with (out/'BUILD-PACKAGES.txt').open('w',encoding='utf-8') as f:
        subprocess.run(['pacman','-Q'],stdout=f,check=True)
    with (out/'FFMPEG-LICENSE.txt').open('w',encoding='utf-8') as f:
        subprocess.run([str(out/'ffmpeg.exe'),'-L'],stdout=f,stderr=subprocess.STDOUT,check=True)

if __name__=='__main__':deploy(*(Path(x).resolve() for x in sys.argv[1:]))
