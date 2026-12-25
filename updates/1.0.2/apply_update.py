"""Install the tiny Video Converter patch, only changing app program files."""
import hashlib,json,os,shutil,sys,tempfile
from datetime import datetime
from pathlib import Path
HERE=Path(__file__).resolve().parent
OLD_HOME='5ab32b2f3bc8d4712fb37cb4f0b1a0b00a3cd2ca'
FILES=('Launcher/home.py','Launcher/video_converter_host.py')

def blob(p):
    data=p.read_bytes().replace(b'\r\n',b'\n')
    return hashlib.sha1(f'blob {len(data)}\0'.encode()+data).hexdigest()

def apply(base):
    base=Path(base).resolve()
    if not (base/'FULL-PACKAGE.flag').is_file() or not (base/'AudioStudio.exe').is_file() or not (base/'Launcher/converter_host.py').is_file():
        raise ValueError('Seleziona la cartella contenente AudioStudio.exe e Launcher.')
    manifest=json.loads((HERE/'payload-sha256.json').read_text(encoding='utf-8'))
    if set(manifest)!=set(FILES):raise ValueError('Manifest aggiornamento non valido.')
    old={}
    for name in FILES:
        src=HERE/name;dest=base/name
        if not src.is_file() or hashlib.sha256(src.read_bytes()).hexdigest()!=manifest[name]:
            raise ValueError('Aggiornamento danneggiato: '+name)
        if dest.is_symlink() or not dest.parent.resolve().is_relative_to(base):
            raise ValueError('Percorso non valido: '+name)
        if dest.exists():
            if not dest.is_file():raise ValueError('File non valido: '+name)
            allowable={blob(src)}
            if name=='Launcher/home.py':allowable.add(OLD_HOME)
            if blob(dest) not in allowable:raise ValueError('Versione non compatibile: '+name)
            old[name]=True
        else:
            if name=='Launcher/home.py':raise ValueError('Home non trovata.')
            old[name]=False
    backup=base/('Backup-AudioStudio-VideoConverter-'+datetime.now().strftime('%Y%m%d-%H%M%S-%f'))
    backup.mkdir()
    for name,exists in old.items():
        if exists:
            dest=backup/name;dest.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(base/name,dest)
    applied=[]
    try:
        for name in FILES:
            dest=base/name
            with tempfile.NamedTemporaryFile(dir=dest.parent,prefix='.as-update-',delete=False) as t:stage=Path(t.name)
            try:shutil.copy2(HERE/name,stage);os.replace(stage,dest);applied.append(name)
            finally:stage.unlink(missing_ok=True)
    except BaseException:
        for name in reversed(applied):
            if old[name]:shutil.copy2(backup/name,base/name)
            else:(base/name).unlink(missing_ok=True)
        raise
    print('Video Converter aggiunto alla suite. Catalogo, playlist e impostazioni intatti.')
    print('Backup sorgenti:',backup)

if __name__=='__main__':
    try:apply(sys.argv[1])
    except Exception as exc:print('ERRORE:',exc);sys.exit(1)
