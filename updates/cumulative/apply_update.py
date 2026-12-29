"""Install a cumulative AudioStudio program-only update with checked rollback."""
import hashlib
import json
import os
import shutil
import sys
import tempfile
from datetime import datetime
from pathlib import Path, PurePosixPath

HERE = Path(__file__).resolve().parent


def sha(data):
    return hashlib.sha256(data).hexdigest()


def blob(data):
    data = data.replace(b"\r\n", b"\n")
    return hashlib.sha1(f"blob {len(data)}\0".encode()+data).hexdigest()


def safe_name(name):
    p = PurePosixPath(name)
    if p.is_absolute() or p.as_posix() != name or ".." in p.parts or "\\" in name or ":" in name:
        raise ValueError("Percorso non valido: "+name)
    if name in ("AudioStudio Player.exe", "Engine/VideoStudio.exe"):
        return p
    if p.suffix == ".py" and (
        (len(p.parts)==2 and p.parts[0]=="Launcher") or
        (len(p.parts)==4 and p.parts[:2]==("Apps","MusicLibrary") and p.parts[2] in ("music_library","web_desktop"))
    ):
        return p
    raise ValueError("File non autorizzato nel pacchetto: "+name)


def apply(root, payload=HERE, *, quiet=False):
    base = Path(root).resolve()
    payload = Path(payload).resolve()
    if not (base/"FULL-PACKAGE.flag").is_file() or not (base/"AudioStudio.exe").is_file():
        raise ValueError("Seleziona la cartella contenente AudioStudio.exe (suite portable 1.0).")
    manifest = json.loads((payload/"manifest.json").read_text(encoding="utf-8"))
    version = manifest["version"]
    files = manifest["files"]
    if not files:
        raise ValueError("Manifest vuoto")
    changes = []
    for name, info in files.items():
        p = safe_name(name)
        src, dest = payload.joinpath("payload", *p.parts), base.joinpath(*p.parts)
        if not src.is_file() or src.is_symlink() or sha(src.read_bytes()) != info["new"]:
            raise ValueError("Pacchetto danneggiato: "+name)
        if not dest.parent.is_dir() or dest.parent.resolve() != dest.parent or dest.is_symlink():
            raise ValueError("Percorso programma non valido: "+name)
        # Reject junctions / symlinks even when their target is within the suite.
        for parent in dest.parents:
            if parent == base:
                break
            if parent.is_symlink() or (hasattr(parent, "is_junction") and parent.is_junction()):
                raise ValueError("Percorso programma non valido: "+name)
        exists = dest.exists()
        if exists:
            if not dest.is_file():
                raise ValueError("File programma non valido: "+name)
            data = dest.read_bytes()
            if sha(data) == info["new"]:
                continue
            if sha(data) not in info["accepted_sha256"] and (
                p.suffix!=".py" or blob(data) not in info["accepted_git_blob"]
            ):
                raise ValueError("Versione non riconosciuta: "+name+". Nessun file modificato; conserva il pacchetto originale.")
        elif not info["new_in_updates"]:
            raise ValueError("File originale mancante: "+name+". Nessun file modificato.")
        changes.append((name, src, dest, exists))
    if not changes:
        if not quiet: print("AudioStudio "+version+" già aggiornato. Nessuna modifica necessaria.")
        return None
    backup = base/("Backup-AudioStudio-"+version+"-"+datetime.now().strftime("%Y%m%d-%H%M%S-%f"))
    backup.mkdir()
    for name, _, dest, exists in changes:
        if exists:
            saved = backup/name
            saved.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(dest, saved)
    (backup/"modifiche.json").write_text(json.dumps({name:exists for name,_,_,exists in changes},indent=2),encoding="utf-8")
    stages, applied = [], []
    try:
        # Prepare every replacement before writing any live program file.
        for name, src, dest, exists in changes:
            with tempfile.NamedTemporaryFile(dir=dest.parent,prefix=".as-cumulative-",delete=False) as t:
                stage = Path(t.name)
            stages.append((name,stage,dest,exists))
            shutil.copy2(src,stage)
        for name,stage,dest,exists in stages:
            os.replace(stage,dest)
            applied.append((name,dest,exists))
    except BaseException as exc:
        failed = []
        for name,dest,exists in reversed(applied):
            try:
                if exists:
                    with tempfile.NamedTemporaryFile(dir=dest.parent,prefix=".as-rollback-",delete=False) as t:
                        restore=Path(t.name)
                    try:
                        shutil.copy2(backup/name,restore)
                        os.replace(restore,dest)
                    finally:
                        restore.unlink(missing_ok=True)
                else:
                    dest.unlink(missing_ok=True)
            except OSError:
                failed.append(name)
        if failed:
            raise RuntimeError("Ripristino incompleto; non avviare AudioStudio. Backup: "+str(backup)+". File: "+", ".join(failed)) from exc
        raise RuntimeError("Aggiornamento annullato; file originali ripristinati. "+str(exc)) from exc
    finally:
        for _,stage,_,_ in stages:
            stage.unlink(missing_ok=True)
    if not quiet:
        print("AudioStudio "+version+" cumulativo installato. File personali, catalogo e impostazioni intatti.")
        print("Backup dei file aggiornati:",backup)
    return backup


if __name__ == "__main__":
    try:
        apply(sys.argv[1])
    except Exception as exc:
        print("ERRORE:",exc)
        sys.exit(1)
