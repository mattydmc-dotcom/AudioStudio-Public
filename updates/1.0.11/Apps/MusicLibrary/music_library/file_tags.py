"""Write selected audio tags on verified local files, without re-encoding."""
import base64
import io
import json
import math
import os
import re
import shutil
import tempfile
from contextlib import contextmanager
from pathlib import Path

from .catalog import _sha256_file, _assert_file_signature, _path_key
from .importer import scan_signature, mapped_signature

TEXT_FIELDS = ("title", "artist", "album", "label", "genre", "year")
ID3_FIELDS = dict(zip(TEXT_FIELDS + ("bpm", "musical_key"),
                      ("TIT2", "TPE1", "TALB", "TPUB", "TCON", "TDRC", "TBPM", "TKEY")))
VORBIS_FIELDS = dict(zip(TEXT_FIELDS + ("bpm", "musical_key"),
                         ("title", "artist", "album", "label", "genre", "date", "bpm", "initialkey")))
MP4_FIELDS = dict(zip(TEXT_FIELDS + ("bpm", "musical_key"),
                      ("\xa9nam", "\xa9ART", "\xa9alb", "----:com.apple.iTunes:LABEL", "\xa9gen",
                       "\xa9day", "tmpo", "----:com.apple.iTunes:INITIALKEY")))


def bpm_int(value):
    return int(math.floor(float(value) + .5))


RIFF_FIELDS={b"INAM":"title",b"TITL":"title",b"IPRD":"album",b"IART":"artist",
             b"IBPM":"bpm",b"ICRD":"year",b"YEAR":"year",b"IGNR":"genre",b"IPUB":"label"}
AIFF_FIELDS={b"NAME":"title",b"AUTH":"artist"}


def _native_chunks(path,changes):
    """Rewrite only existing RIFF INFO / AIFF text tags, preserving every audio chunk."""
    if not changes:
        return
    with path.open("rb") as f:header=f.read(12)
    wav=header[:4]==b"RIFF" and header[8:12]==b"WAVE"
    aiff=header[:4]==b"FORM" and header[8:12] in {b"AIFF",b"AIFC"}
    if not (wav or aiff):return
    endian="little" if wav else "big"
    mapping=RIFF_FIELDS if wav else AIFF_FIELDS
    if not set(changes).intersection(mapping.values()):return
    end=8+int.from_bytes(header[4:8],endian)
    if end!=path.stat().st_size:
        raise ValueError("Dimensione contenitore WAV/AIFF non valida")
    stage=_temp(path,".tmp")
    changed=False
    def chunk(key,data):
        return key+len(data).to_bytes(4,endian)+data+(b"\0" if len(data)%2 else b"")
    def value(key):
        v=changes[mapping[key]]
        return str(v).encode("utf-8")+(b"\0" if wav else b"") if v is not None else b""
    try:
        with path.open("rb") as src,stage.open("wb") as dst:
            src.seek(12);dst.write(header)
            while src.tell()<end:
                h=src.read(8)
                if len(h)!=8:raise ValueError("Chunk audio incompleto")
                key,size=h[:4],int.from_bytes(h[4:],endian)
                padded=size+size%2
                if src.tell()+padded>end:raise ValueError("Chunk audio non valido")
                if aiff and key in mapping and mapping[key] in changes:
                    src.seek(padded,1);dst.write(chunk(key,value(key)));changed=True
                elif wav and key==b"LIST" and size>=4:
                    kind=src.read(4)
                    if kind==b"INFO":
                        if size>32*1024*1024:raise ValueError("Metadati RIFF troppo grandi")
                        data=src.read(size-4);src.seek(size%2,1)
                        pos=0;out=bytearray(kind)
                        while pos<len(data):
                            if len(data)-pos<8:raise ValueError("Metadati RIFF non validi")
                            k=data[pos:pos+4];n=int.from_bytes(data[pos+4:pos+8],"little")
                            stop=pos+8+n+n%2
                            if stop>len(data):raise ValueError("Metadati RIFF incompleti")
                            if k in mapping and mapping[k] in changes:
                                out.extend(chunk(k,value(k)));changed=True
                            else:out.extend(data[pos:stop])
                            pos=stop
                        dst.write(chunk(key,out))
                    else:
                        src.seek(-4,1);dst.write(h)
                        remaining=padded
                        while remaining:
                            b=src.read(min(remaining,1024*1024))
                            if not b:raise ValueError("Chunk audio incompleto")
                            dst.write(b);remaining-=len(b)
                else:
                    dst.write(h);remaining=padded
                    while remaining:
                        b=src.read(min(remaining,1024*1024))
                        if not b:raise ValueError("Chunk audio incompleto")
                        dst.write(b);remaining-=len(b)
            length=dst.tell()
            dst.seek(4);dst.write((length-8).to_bytes(4,endian))
        if changed:
            shutil.copystat(path,stage)
            os.replace(stage,path)
    finally:
        stage.unlink(missing_ok=True)


def _apply_tags(path, changes, artwork):
    _native_chunks(path,changes)
    import mutagen
    from mutagen.id3 import ID3, ID3NoHeaderError, APIC, Frames
    from mutagen.mp4 import MP4, MP4Cover
    from mutagen.flac import FLAC, Picture
    from mutagen.oggvorbis import OggVorbis
    from mutagen.oggopus import OggOpus
    # Raw ADTS AAC has no native tags; use the ID3 convention already read by Music Library.
    from .metadata import _raw_aac, _aac_info
    raw = _raw_aac(path)
    if raw:
        _aac_info(path)
        try: tags = ID3(path)
        except ID3NoHeaderError: tags = ID3()
        audio = None
    else:
        audio = mutagen.File(path)
        if audio is None:
            raise ValueError("Formato audio non riconosciuto")
        if audio.tags is None:
            audio.add_tags()
        tags = audio.tags

    if isinstance(tags, ID3):
        for key, value in changes.items():
            frame = ID3_FIELDS[key]
            tags.delall(frame)
            aliases={"label":{"label","publisher","organization","organisation"},
                     "musical_key":{"key","initialkey","initial_key","musical_key"},
                     "bpm":{"bpm","tempo"}}
            for item in tags.getall("TXXX"):
                if item.desc.casefold() in aliases.get(key,set()):
                    tags.delall(item.HashKey)
            if key == "year":
                # Avoid legacy date frames overriding the selected release year.
                for old in ("TYER", "TDAT", "TIME"):
                    tags.delall(old)
            if value is not None:
                tags.add(Frames[frame](encoding=3, text=[str(value)]))
        if artwork is not None:
            tags.delall("APIC")
            tags.add(APIC(encoding=3, mime="image/jpeg", type=3, desc="Cover", data=artwork))
        if raw:
            tags.save(path, v2_version=3)
        else:
            audio.save(v2_version=3)
    elif isinstance(audio, MP4):
        for key, value in changes.items():
            atom = MP4_FIELDS[key]
            if key == "label":
                tags.pop("\xa9pub",None)
                for old in list(tags.keys()):
                    if old.casefold() in {"----:com.apple.itunes:label", "----:com.apple.itunes:publisher",
                                           "----:com.apple.itunes:organization"}:
                        del tags[old]
            if key == "musical_key":
                for old in list(tags.keys()):
                    if old.casefold() in {"----:com.apple.itunes:initialkey", "----:com.apple.itunes:key"}:
                        del tags[old]
            tags.pop(atom, None)
            if value is not None:
                tags[atom] = [int(value) if key == "bpm" else
                              str(value).encode("utf-8") if atom.startswith("----:") else str(value)]
        if artwork is not None:
            tags["covr"] = [MP4Cover(artwork, imageformat=MP4Cover.FORMAT_JPEG)]
        audio.save()
    elif isinstance(audio, (FLAC, OggVorbis, OggOpus)):
        aliases = {"label": ("organization","organisation","publisher"),
                   "musical_key": ("key","initial_key","musical_key"), "year": ("year",),
                   "bpm": ("tempo",)}
        for key, value in changes.items():
            for old in (VORBIS_FIELDS[key], *aliases.get(key, ())):
                if old in tags:del tags[old]
            if value is not None:
                tags[VORBIS_FIELDS[key]] = [str(value)]
        if artwork is not None:
            pic = Picture()
            pic.type, pic.mime, pic.data = 3, "image/jpeg", artwork
            from PIL import Image
            with Image.open(io.BytesIO(artwork)) as im:
                pic.width, pic.height, pic.depth = im.width, im.height, 24
            if isinstance(audio, FLAC):
                audio.clear_pictures()
                audio.add_picture(pic)
            else:
                for key in ("coverart", "coverartmime", "metadata_block_picture"):
                    if key in tags:del tags[key]
                tags["metadata_block_picture"] = [base64.b64encode(pic.write()).decode("ascii")]
        audio.save()
    else:
        raise ValueError("Scrittura tag non supportata per questo formato")


def _temp(path, suffix):
    fd, name = tempfile.mkstemp(prefix=".as-tags-", suffix=suffix, dir=path.parent)
    os.close(fd)
    return Path(name)


def _release_destination(path, release):
    # The suite's UI aliases are intentional: internal title = filename,
    # internal album = Windows Title. Keep the original format and directory.
    if not isinstance(release, str) or not release or release != release.strip():
        raise ValueError("Release non valida per il nome del file")
    if re.search(r'[<>:"/\\|?*\x00-\x1f]', release) or release.endswith((" ", ".")) or release.split(".")[0].upper() in {
            "CON","PRN","AUX","NUL","CONIN$","CONOUT$",
            *("COM"+n for n in "123456789¹²³"), *("LPT"+n for n in "123456789¹²³")}:
        raise ValueError("Release contiene caratteri o un nome non consentiti da Windows: "+release)
    name = release + path.suffix
    if len(name.encode("utf-16-le")) // 2 > 255:
        raise ValueError("Nome file troppo lungo: "+release)
    return path.with_name(name)


def _move_new(source, destination):
    # Windows rename refuses an existing target. POSIX rename would overwrite
    # it, so use an exclusive hard link in the same directory instead.
    if os.name == "nt":
        os.rename(source, destination)
    else:
        os.link(source, destination)


class Writer:
    def __init__(self, connection, enabled):
        self.c, self.enabled, self.replaced = connection, enabled, []

    def write(self, track_id, changes=None, artwork=None):
        if not self.enabled:
            return
        changes = dict(changes or {})
        if not changes and artwork is None:
            return
        if "bpm" in changes and changes["bpm"] is not None:
            changes["bpm"] = bpm_int(changes["bpm"])
        if not set(changes) <= set(ID3_FIELDS):
            raise ValueError("Campo tag non supportato")
        c = self.c
        # Only the physical write mapping changes; stored catalog keys, values
        # and overrides stay untouched. Do not overwrite the Album tag.
        file_changes = {k: v for k, v in changes.items() if k not in ("title", "album")}
        if "album" in changes:
            file_changes["title"] = changes["album"]
        locations = c.execute("SELECT * FROM locations WHERE track_id=? ORDER BY id", (track_id,)).fetchall()
        if not locations:
            raise ValueError("File audio non disponibile")
        for loc in locations:
            self._write_location(loc, changes, file_changes, artwork)
        for key, value in changes.items():
            if key in TEXT_FIELDS:
                c.execute("UPDATE tracks SET "+key+"=? WHERE id=?", (value,track_id))
            else:
                c.execute("INSERT OR IGNORE INTO imported_details(track_id) VALUES(?)", (track_id,))
                c.execute("UPDATE imported_details SET "+key+"=? WHERE track_id=?", (value,track_id))

    def write_archive_path(self, path, changes, digest):
        if not self.enabled:
            raise ValueError("Scrittura dei metadati non disponibile")
        if not changes or not set(changes) <= set(TEXT_FIELDS):
            raise ValueError("Campi non validi")
        file_changes = {k:v for k,v in changes.items() if k not in ("title","album")}
        if "album" in changes:
            file_changes["title"] = changes["album"]
        loc = {"id":None,"path":str(path),"path_key":_path_key(path),"available":1,"digest":digest}
        self._write_location(loc,changes,file_changes,None)

    def _write_location(self, loc, changes, file_changes, artwork):
        c = self.c
        path = Path(loc["path"])
        if not loc["available"] or path.is_symlink() or not path.is_file():
            raise ValueError("File audio non disponibile: " + path.name)
        target = _release_destination(path, changes["title"]) if "title" in changes else path
        rename = target.name != path.name
        target_key = _path_key(target)
        if rename:
            if (target.exists() or target.is_symlink()) and not (
                os.name == "nt" and target_key == loc["path_key"] and not target.is_symlink()
                and os.path.samefile(path, target)):
                raise ValueError("Nome file già esistente: "+target.name)
            if c.execute("SELECT 1 FROM locations WHERE path_key=? AND id IS NOT ?", (target_key,loc["id"])).fetchone():
                raise ValueError("Nome file già presente in libreria: "+target.name)
        old_digest, signature = _sha256_file(path)
        if old_digest != loc["digest"]:
            raise ValueError("File modificato esternamente: aggiorna la libreria prima di salvare ("+path.name+")")
        # Temporary names are intentionally not supported audio extensions;
        # the scanner must not import a staged copy or a rollback backup.
        staged = _temp(path, ".tmp")
        backup = None
        try:
            shutil.copy2(path, staged)
            _assert_file_signature(path, signature)
            backup = _temp(path, ".bak")
            shutil.copy2(staged, backup)
            # Raw AAC identification needs its real extension. Mutagen uses
            # content detection for every other format; explicitly pass it.
            if file_changes or artwork is not None:
                if path.suffix.lower()==".aac":
                    _apply_aac_stage(staged, path, file_changes, artwork)
                else:
                    _apply_tags(staged, file_changes, artwork)
            new_digest, _ = _sha256_file(staged)
            _assert_file_signature(path, signature)
            if rename:
                # Move original aside first, including case-only renames.
                # Track it for rollback before installing the new filename.
                os.replace(path, backup)
                entry = [path, target, backup, False]
                self.replaced.append(entry)
                backup = None
                _move_new(staged, target)
                entry[3] = True
                staged.unlink(missing_ok=True)
            else:
                os.replace(staged, path)
                self.replaced.append([path, target, backup, True])
                backup = None
            new_digest_actual, new_sig = _sha256_file(target)
            if new_digest_actual != new_digest:
                raise ValueError("Verifica del file scritto non riuscita")
            if loc["id"] is not None:
                c.execute("UPDATE locations SET path=?,path_key=?,digest=? WHERE id=?", (str(target),target_key,new_digest,loc["id"]))
                previous_scan = c.execute("SELECT signature FROM scan_signatures WHERE path_key=?", (loc["path_key"],)).fetchone()
                if target_key != loc["path_key"]:
                    c.execute("DELETE FROM scan_signatures WHERE path_key=?", (loc["path_key"],))
                    if c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='excluded_paths'").fetchone():
                        c.execute("DELETE FROM excluded_paths WHERE path_key=?", (target_key,))
                c.execute("INSERT OR REPLACE INTO scan_signatures VALUES(?,?,?)",
                          (target_key, new_digest, scan_signature(new_sig) if previous_scan and mapped_signature(previous_scan[0]) else json.dumps(new_sig)))
                # The bytes changed, but the audio signal did not. Retain cached
                # waveform/analysis and in-flight analysis selection membership.
                c.execute("INSERT OR IGNORE INTO analysis_cache SELECT ?,version,payload FROM analysis_cache WHERE digest=?",
                          (new_digest, old_digest))
                for table in ("enrichment_attempts", "enrichment_scan_targets"):
                    if c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)).fetchone():
                        if table == "enrichment_attempts":
                            c.execute("INSERT OR IGNORE INTO enrichment_attempts SELECT track_id,?,stage,outcome FROM enrichment_attempts WHERE track_id=? AND digest=?", (new_digest,loc["track_id"],old_digest))
                        else:
                            c.execute("UPDATE enrichment_scan_targets SET digest=? WHERE track_id=? AND digest=?", (new_digest,loc["track_id"],old_digest))
            if rename and c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='suite_album_discs'").fetchone():
                # Keep every virtual album/compilation reference to this file.
                for ref in c.execute("SELECT id,path FROM suite_album_discs").fetchall():
                    if _path_key(ref["path"]) == loc["path_key"]:
                        c.execute("UPDATE suite_album_discs SET path=? WHERE id=?", (str(target),ref["id"]))
        finally:
            staged.unlink(missing_ok=True)
            if backup is not None:
                backup.unlink(missing_ok=True)

    def rollback(self):
        failures = []
        for path, target, backup, installed in reversed(self.replaced):
            try:
                if target.name != path.name:
                    if installed:
                        target.unlink()
                    _move_new(backup, path)
                    backup.unlink(missing_ok=True)
                else:
                    os.replace(backup, path)
            except OSError:
                failures.append(str(backup))
        if failures:
            raise RuntimeError("Ripristino non riuscito. Copie originali: "+", ".join(failures))

    def cleanup(self):
        for _, _, backup, _ in self.replaced:
            try: backup.unlink(missing_ok=True)
            except OSError: pass


def _apply_aac_stage(staged, original, changes, artwork):
    from .metadata import _raw_aac
    if not _raw_aac(original):
        _apply_tags(staged, changes, artwork)
        return
    # ID3 on raw ADTS. No need to rename the temporary file to .aac.
    from mutagen.id3 import ID3, ID3NoHeaderError, APIC, Frames
    try: tags=ID3(staged)
    except ID3NoHeaderError: tags=ID3()
    for key,value in changes.items():
        tags.delall(ID3_FIELDS[key])
        if value is not None: tags.add(Frames[ID3_FIELDS[key]](encoding=3,text=[str(value)]))
    if artwork is not None:
        tags.delall("APIC")
        tags.add(APIC(encoding=3,mime="image/jpeg",type=3,desc="Cover",data=artwork))
    tags.save(staged,v2_version=3)


@contextmanager
def transaction(catalog):
    """Keep original bytes until the SQLite transaction commits."""
    writer = None
    try:
        with catalog.connect() as c:
            writer = Writer(c, getattr(catalog, "write_file_tags", False))
            yield c, writer
    except BaseException:
        if writer:
            writer.rollback()
        raise
    else:
        if writer:
            writer.cleanup()


def replace_cover(catalog, track_id, path, cache_dir):
    from .covers import cache_image, MAX_BYTES
    path = Path(path)
    if not path.is_file() or path.stat().st_size > MAX_BYTES:
        raise ValueError("Immagine non valida o superiore a 20 MB")
    with path.open("rb") as stream:
        target = cache_image(stream.read(MAX_BYTES+1), cache_dir)
    if target is None:
        raise ValueError("Immagine non valida")
    with transaction(catalog) as (c, writer):
        c.execute("BEGIN IMMEDIATE")
        if not c.execute("SELECT 1 FROM tracks WHERE id=?", (track_id,)).fetchone():
            raise ValueError("Brano non presente")
        writer.write(track_id, artwork=target.read_bytes())
        c.execute("""INSERT INTO imported_details(track_id,cover) VALUES(?,?)
            ON CONFLICT(track_id) DO UPDATE SET cover=excluded.cover""", (track_id,target.name))
        if c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='cover_art_sources'").fetchone():
            c.execute("DELETE FROM cover_art_sources WHERE track_id=?", (track_id,))
    return {"updated":1}


def sync_catalog(catalog, ids, cache_dir):
    """Explicitly export current catalog metadata for tracks edited before writeback."""
    from .query import BASE, SORTS
    if not isinstance(ids,list) or not ids or len(ids)>10000 or not all(isinstance(i,str) and i for i in ids):
        raise ValueError("Selezione non valida")
    count=0
    with transaction(catalog) as (c,writer):
        c.execute("BEGIN IMMEDIATE")
        for track_id in dict.fromkeys(ids):
            row=c.execute("SELECT t.*, "+SORTS["bpm"]+" AS bpm,"+SORTS["key"]+" AS musical_key,d.cover"+BASE+" WHERE t.id=?",(track_id,)).fetchone()
            if row is None:raise ValueError("Brano non presente")
            changes={k:row[k] for k in ID3_FIELDS if row[k] not in (None,"","—")}
            artwork=None
            if row["cover"]:
                path=Path(cache_dir)/row["cover"]
                if path.is_file() and path.resolve().is_relative_to(Path(cache_dir).resolve()):
                    artwork=path.read_bytes()
                else:raise ValueError("Copertina del catalogo non disponibile")
            writer.write(track_id,changes,artwork)
            count+=1
    return {"updated":count}
