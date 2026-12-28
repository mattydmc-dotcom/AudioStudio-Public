"""Offline analysis cache; never modifies source audio or imported metadata."""
import json
from pathlib import Path
from .catalog import _sha256_file, _assert_file_signature
from .file_tags import transaction, bpm_int

def analyze_track(catalog, track_id, ffmpeg, ffprobe, overwrite=False):
    from music_analysis import inspect_audio, ANALYSIS_VERSION
    with catalog.connect() as c:
        row = c.execute("SELECT path,digest FROM locations WHERE track_id=? AND available=1 ORDER BY id LIMIT 1",(track_id,)).fetchone()
    if not row:
        raise ValueError("Brano non disponibile")
    path = Path(row["path"])
    digest, signature = _sha256_file(path)
    if digest != row["digest"]:
        raise ValueError("File modificato: aggiornare il catalogo")
    with catalog.connect() as c:
        cached = c.execute("SELECT payload FROM analysis_cache WHERE digest=? AND version=?",(digest,ANALYSIS_VERSION)).fetchone()
    if cached:
        result=json.loads(cached[0])
    else:
        result=inspect_audio(path,ffmpeg,ffprobe,disk_backed=None)
    payload=json.dumps(result,allow_nan=False)
    with transaction(catalog) as (c,writer):
        c.execute("BEGIN IMMEDIATE")
        _assert_file_signature(path,signature)
        if not c.execute("SELECT 1 FROM locations WHERE track_id=? AND path=? AND digest=? AND available=1",(track_id,str(path),digest)).fetchone():
            raise ValueError("Catalogo modificato durante l'analisi")
        c.execute("INSERT OR IGNORE INTO analysis_cache VALUES(?,?,?)",(digest,ANALYSIS_VERSION,payload))
        if writer.enabled:
            details=c.execute("SELECT bpm,musical_key FROM imported_details WHERE track_id=?",(track_id,)).fetchone()
            manual=c.execute("SELECT bpm,camelot FROM analysis_corrections WHERE track_id=?",(track_id,)).fetchone()
            changes={}
            bpm=result.get("bpm")
            key=result.get("camelot")
            if bpm and (not manual or manual[0] is None) and (not details or not details[0] or overwrite and bpm_int(bpm)!=details[0]):
                changes["bpm"]=bpm_int(bpm)
            if key not in (None,"","—") and (not manual or manual[1] is None) and (not details or not details[1] or overwrite and key!=details[1]):
                changes["musical_key"]=key
            writer.write(track_id,changes)
    return result
