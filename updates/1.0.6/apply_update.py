"""Install only the checked Music Library program files."""
import hashlib,json,os,shutil,sys,tempfile
from datetime import datetime
from pathlib import Path
HERE=Path(__file__).resolve().parent

def blob(p):
    data=p.read_bytes().replace(b"\r\n",b"\n")
    return hashlib.sha1(f"blob {len(data)}\0".encode()+data).hexdigest()

def apply(base):
    base=Path(base).resolve()
    if not (base/"FULL-PACKAGE.flag").is_file() or not (base/"AudioStudio.exe").is_file():
        raise ValueError("Seleziona la cartella contenente AudioStudio.exe.")
    expected=json.loads((HERE/"expected.json").read_text(encoding="utf-8"))
    manifest=json.loads((HERE/"payload-sha256.json").read_text(encoding="utf-8"))
    if set(expected)!=set(manifest):raise ValueError("Manifest aggiornamento non valido")
    old={}
    for name,hashes in expected.items():
        src,dest=HERE/name,base/name
        if not src.is_file() or hashlib.sha256(src.read_bytes()).hexdigest()!=manifest[name]:
            raise ValueError("Aggiornamento danneggiato: "+name)
        if dest.is_symlink() or not dest.parent.resolve().is_relative_to(base):
            raise ValueError("Percorso non valido: "+name)
        if dest.exists():
            if not dest.is_file() or blob(dest) not in {*hashes,blob(src)}:
                raise ValueError("Versione non compatibile: "+name+". Installare prima l’aggiornamento 1.0.4.")
            old[name]=True
        else:
            if hashes:raise ValueError("File mancante: "+name)
            old[name]=False
    backup=base/("Backup-AudioStudio-106-"+datetime.now().strftime("%Y%m%d-%H%M%S-%f"))
    backup.mkdir()
    for name,exists in old.items():
        if exists:
            d=backup/name;d.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(base/name,d)
    applied=[]
    try:
        for name in expected:
            dest=base/name
            with tempfile.NamedTemporaryFile(dir=dest.parent,prefix=".as-update-",delete=False) as t:stage=Path(t.name)
            try:shutil.copy2(HERE/name,stage);os.replace(stage,dest);applied.append(name)
            finally:stage.unlink(missing_ok=True)
    except BaseException:
        for name in reversed(applied):
            if old[name]:shutil.copy2(backup/name,base/name)
            else:(base/name).unlink(missing_ok=True)
        raise
    print("Music Library aggiornata. Nessuna modifica ai file audio o al catalogo durante l'installazione.")
    print("Backup sorgenti:",backup)

if __name__=="__main__":
    try:apply(sys.argv[1])
    except Exception as exc:print("ERRORE:",exc);sys.exit(1)
