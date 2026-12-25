"""Update only approved app code, never the existing catalog or personal data."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
from datetime import datetime

HERE=Path(__file__).resolve().parent

def blob(path):
    data=path.read_bytes().replace(b'\r\n',b'\n')
    return hashlib.sha1(f'blob {len(data)}\0'.encode()+data).hexdigest()

def apply(base):
    base=Path(base).resolve()
    if not (base/'FULL-PACKAGE.flag').is_file() or not (base/'AudioStudio.exe').is_file():
        raise ValueError('Seleziona la cartella AudioStudio 1.0, quella che contiene AudioStudio.exe.')
    expected=json.loads((HERE/'expected.json').read_text(encoding='utf-8'))
    manifest=json.loads((HERE/'payload-sha256.json').read_text(encoding='utf-8'))
    files=[*expected,'AudioStudio Player.exe']
    if set(files)!=set(manifest):raise ValueError('Manifest aggiornamento non valido.')
    for name in files:
        src=HERE/name;dest=base/name
        if not src.is_file() or hashlib.sha256(src.read_bytes()).hexdigest()!=manifest[name]:
            raise ValueError('Aggiornamento danneggiato: '+name)
        if not dest.is_file() or dest.is_symlink() or not dest.resolve().is_relative_to(base):
            raise ValueError('File non trovato o percorso non valido: '+name)
        # Also accept the first 1.0.1 patch, for users who already installed it.
        previous = {"Launcher/library_patch.py": ("0d11e7333183f614f1d2439fc7e152e51c19fe13", "9e340c91a3e4ca324cfe9eb37472ade45fa0cb4a")}
        if name in expected and blob(dest) not in (expected[name],blob(src),*previous.get(name,())):
            raise ValueError('Versione non compatibile: '+name)
    if (HERE/'AudioStudio Player.exe').read_bytes()[:2]!=b'MZ':raise ValueError('EXE aggiornamento non valido')
    backup=base/('Backup-AudioStudio-1.0-'+datetime.now().strftime('%Y%m%d-%H%M%S-%f'))
    backup.mkdir()
    for name in files:
        dest=backup/name;dest.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(base/name,dest)
    applied=[]
    try:
        # Atomic replacement per file. Roll back touched files if anything fails.
        for name in files:
            dest=base/name
            with tempfile.NamedTemporaryFile(dir=dest.parent,prefix='.as-update-',delete=False) as t:
                stage=Path(t.name)
            try:
                shutil.copy2(HERE/name,stage)
                os.replace(stage,dest);applied.append(name)
            finally:stage.unlink(missing_ok=True)
    except BaseException:
        for name in reversed(applied):
            shutil.copy2(backup/name,base/name)
        raise
    print('Aggiornamento completato. File personali, catalogo e impostazioni intatti.')
    print('Backup sorgenti e launcher:',backup)

if __name__=='__main__':
    try:apply(sys.argv[1])
    except Exception as exc:print('ERRORE:',exc);sys.exit(1)
