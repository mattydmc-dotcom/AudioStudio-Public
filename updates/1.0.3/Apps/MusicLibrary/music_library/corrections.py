"""User corrections, independent of imported tags and automatic analysis."""
import math
import re
from .file_tags import transaction, bpm_int

_UNSET = object()

def correct(catalog, track_id, bpm=_UNSET, camelot=_UNSET):
    if bpm is not _UNSET and bpm is not None and (isinstance(bpm,bool) or not isinstance(bpm,(int,float)) or not math.isfinite(bpm) or bpm <= 0):
        raise ValueError("BPM non valido")
    if camelot is not _UNSET and camelot is not None and (not isinstance(camelot,str) or not re.fullmatch(r"(?:[1-9]|1[0-2])[AB]",camelot)):
        raise ValueError("Tonalità Camelot non valida")
    specified_bpm, specified_key = bpm is not _UNSET, camelot is not _UNSET
    with transaction(catalog) as (c,writer):
        c.execute("CREATE TABLE IF NOT EXISTS analysis_corrections(track_id TEXT PRIMARY KEY REFERENCES tracks(id) ON DELETE CASCADE,bpm REAL,camelot TEXT)")
        c.execute("BEGIN IMMEDIATE") if not c.in_transaction else None
        previous = c.execute("SELECT bpm,camelot FROM analysis_corrections WHERE track_id=?", (track_id,)).fetchone()
        if bpm is _UNSET: bpm = previous[0] if previous else None
        if camelot is _UNSET: camelot = previous[1] if previous else None
        if writer.enabled:
            from .query import BASE
            auto=c.execute("SELECT json_extract(a.payload,'$.bpm'),json_extract(a.payload,'$.camelot')"+BASE+" WHERE t.id=?",(track_id,)).fetchone()
            c.execute("""CREATE TABLE IF NOT EXISTS analysis_tag_baseline(
                track_id TEXT PRIMARY KEY REFERENCES tracks(id) ON DELETE CASCADE,bpm REAL,musical_key TEXT)""")
            c.execute("""INSERT OR IGNORE INTO analysis_tag_baseline
                SELECT t.id,d.bpm,d.musical_key FROM tracks t LEFT JOIN imported_details d ON d.track_id=t.id WHERE t.id=?""",(track_id,))
            baseline=c.execute("SELECT bpm,musical_key FROM analysis_tag_baseline WHERE track_id=?",(track_id,)).fetchone()
            changes={}
            if specified_bpm:
                if bpm is not None:bpm=bpm_int(bpm);changes["bpm"]=bpm
                elif previous and previous[0] is not None:
                    original=auto[0] if auto and auto[0] else baseline[0]
                    changes["bpm"]=bpm_int(original) if original else None
            if specified_key:
                if camelot is not None:changes["musical_key"]=camelot
                elif previous and previous[1] is not None:
                    changes["musical_key"]=auto[1] if auto and auto[1] not in (None,"","—") else baseline[1]
            writer.write(track_id,changes)
        c.execute("INSERT INTO analysis_corrections VALUES(?,?,?) ON CONFLICT(track_id) DO UPDATE SET bpm=excluded.bpm,camelot=excluded.camelot",(track_id,bpm,camelot))
    return {"bpm":bpm,"camelot":camelot}

def scale_bpm(catalog, track_id, current_bpm, factor, camelot=_UNSET):
    if factor not in (0.5,2):
        raise ValueError("Fattore non valido")
    if isinstance(current_bpm,bool) or not isinstance(current_bpm,(int,float)):
        raise ValueError("BPM non valido")
    return correct(catalog,track_id,current_bpm*factor,camelot)
