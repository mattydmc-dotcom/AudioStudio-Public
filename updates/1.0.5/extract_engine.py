import shutil,sys,zipfile
from pathlib import Path,PurePosixPath
archive=Path(sys.argv[1]);out=Path(sys.argv[2]);out.mkdir(parents=True,exist_ok=True)
with zipfile.ZipFile(archive) as z:
    engines=[n for n in z.namelist() if n.endswith("Engine/VideoStudio.exe")]
    if len(engines)!=1:raise ValueError("Motore originale non identificato")
    prefix=engines[0][:-len("Engine/VideoStudio.exe")]
    for info in z.infolist():
        n=info.filename
        if not n.startswith(prefix):continue
        rel=n[len(prefix):]
        if not (rel.startswith("Engine/") or rel=="Launcher/DATA/Icons/video.ico"):continue
        if info.is_dir():continue
        path=PurePosixPath(rel)
        if path.is_absolute() or ".." in path.parts:raise ValueError("Percorso non valido")
        dst=out.joinpath(*path.parts);dst.parent.mkdir(parents=True,exist_ok=True)
        with z.open(info) as src,dst.open("wb") as dest:shutil.copyfileobj(src,dest)
assert (out/"Engine/VideoStudio.exe").is_file()
assert (out/"Launcher/DATA/Icons/video.ico").is_file()
