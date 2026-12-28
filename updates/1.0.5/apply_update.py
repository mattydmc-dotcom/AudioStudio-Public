"""Replace the verified native Video Studio executable, retaining its runtime."""
import hashlib,json,os,shutil,sys,tempfile
from datetime import datetime
from pathlib import Path
HERE=Path(__file__).resolve().parent

def digest(p):
    with p.open("rb") as f:return hashlib.file_digest(f,"sha256").hexdigest()

def apply(root):
    root=Path(root).resolve()
    target=root/"Engine"/"VideoStudio.exe"
    if not (root/"FULL-PACKAGE.flag").is_file() or not (root/"AudioStudio.exe").is_file() or not target.is_file() or target.is_symlink() or not target.parent.resolve().is_relative_to(root):
        raise ValueError("Seleziona la cartella AudioStudio 1.0 contenente AudioStudio.exe e Engine/VideoStudio.exe")
    source=HERE/"VideoStudio.exe"
    manifest=json.loads((HERE/"manifest.json").read_text(encoding="utf-8"))
    if digest(source)!=manifest["new"]:raise ValueError("Pacchetto danneggiato")
    if digest(target)==manifest["new"]:print("Video Studio già aggiornato.");return
    if digest(target)!=manifest["old"]:raise ValueError("Versione del motore non corrispondente ad AudioStudio 1.0. Nessun file modificato.")
    backup=root/("Backup-VideoStudio-"+datetime.now().strftime("%Y%m%d-%H%M%S-%f"))
    backup.mkdir()
    shutil.copy2(target,backup/target.name)
    with tempfile.NamedTemporaryFile(dir=target.parent,prefix=".as-video-",delete=False) as f:temp=Path(f.name)
    try:
        shutil.copy2(source,temp)
        os.replace(temp,target)
    finally:temp.unlink(missing_ok=True)
    print("Video Studio aggiornato. Nessun file video o database modificato. Backup:",backup)
if __name__=="__main__":
    try:apply(sys.argv[1])
    except Exception as e:print("ERRORE:",e);sys.exit(1)
