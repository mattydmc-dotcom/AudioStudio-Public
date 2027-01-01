"""Virtual multi-file archives; only explicit metadata changes write to audio files."""
import base64
import io
import json
import math
import subprocess
from pathlib import Path
from uuid import uuid4

KINDS={'album','compilation'}
EXTENSIONS={'.mp3','.wav','.flac','.m4a','.aac','.ogg','.opus','.aiff','.aif','.wma'}
PREFIX='album-disc:'

def require(ok,message):
    if not ok:raise ValueError(message)

def ensure(c):
    c.execute("""CREATE TABLE IF NOT EXISTS suite_albums(
        id TEXT PRIMARY KEY,kind TEXT NOT NULL CHECK(kind IN ('album','compilation')),
        title TEXT NOT NULL,artist TEXT NOT NULL,label TEXT NOT NULL,genre TEXT NOT NULL,
        year INTEGER,cover BLOB)""")
    c.execute("""CREATE TABLE IF NOT EXISTS suite_album_discs(
        id TEXT PRIMARY KEY,album_id TEXT NOT NULL REFERENCES suite_albums(id) ON DELETE CASCADE,
        position INTEGER NOT NULL, path TEXT NOT NULL,duration REAL NOT NULL,
        UNIQUE(album_id,position), UNIQUE(album_id,path))""")

def text(value,required=False):
    require(isinstance(value,str) and len(value)<=512,'Testo non valido')
    value=value.strip()
    require(not required or value,'Inserisci il nome')
    return value

def image_data(path):
    from PIL import Image,ImageOps
    p=Path(path)
    require(p.is_file() and p.stat().st_size<=24*1024**2,'Copertina non valida o troppo grande')
    with Image.open(p) as im:
        require(im.width*im.height<=40_000_000,'Copertina troppo grande')
        im=ImageOps.exif_transpose(im).convert('RGB')
        im.thumbnail((640,640))
        out=io.BytesIO();im.save(out,format='JPEG',quality=85,optimize=True)
        return out.getvalue()

def cover_url(data):
    return 'data:image/jpeg;base64,'+base64.b64encode(data).decode('ascii') if data else None

def probe_audio(path,ffprobe):
    require(ffprobe,'FFprobe non disponibile')
    try:
        result=subprocess.run([str(ffprobe),'-v','error','-select_streams','a:0','-show_entries','stream=duration:format=duration','-of','json',str(path)],capture_output=True,check=True,timeout=60,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        meta=json.loads(result.stdout);streams=meta.get('streams',[])
        require(streams,'Il file non contiene audio: '+path.name)
        duration=float(meta.get('format',{}).get('duration') or streams[0].get('duration') or 0)
    except (subprocess.SubprocessError,OSError,ValueError,TypeError) as exc:raise ValueError('File audio non leggibile: '+path.name) from exc
    require(math.isfinite(duration) and duration>0,'Durata non valida: '+path.name)
    return duration

def list_albums(catalog,kind):
    require(kind in KINDS,'Archivio non valido')
    with catalog.connect() as c:
        ensure(c)
        rows=c.execute("""SELECT id,kind,title,artist,label,genre,year,
            cover IS NOT NULL AS has_cover,
            (SELECT COUNT(*) FROM suite_album_discs d WHERE d.album_id=a.id) AS discs
            FROM suite_albums a WHERE kind=? ORDER BY title COLLATE NOCASE,artist COLLATE NOCASE,id""",(kind,)).fetchall()
        return [dict(r) for r in rows]

def details(catalog,album_id,include_tags=True):
    with catalog.connect() as c:
        ensure(c)
        row=c.execute('SELECT * FROM suite_albums WHERE id=?',(album_id,)).fetchone()
        require(row is not None,'Album non presente')
        album=dict(row);album['cover']=cover_url(album['cover'])
        rows=c.execute('SELECT * FROM suite_album_discs WHERE album_id=? ORDER BY position',(album_id,)).fetchall()
        album['discs']=[dict(r,available=Path(r['path']).is_file(),name=Path(r['path']).name) for r in rows]
        if include_tags:
            for item in album['discs']:
                if not item['available']:continue
                try:
                    from music_library.metadata import read_tag
                    tag=read_tag(Path(item['path']),duration=False)
                    item['track_title']=tag.title or ''
                    item['track_artist']=tag.artist or ''
                except Exception:
                    pass  # Keep the filename playable even if tags cannot be read.
        return album

def artwork(catalog,album_id):
    with catalog.connect() as c:
        ensure(c)
        row=c.execute('SELECT cover FROM suite_albums WHERE id=?',(album_id,)).fetchone()
        return cover_url(row[0]) if row else None

def save_album(catalog,kind,album_id,fields,paths,cover_action,probe):
    require(kind in KINDS and isinstance(fields,dict),'Archivio non valido')
    require(isinstance(paths,list) and 1<=len(paths)<=100,'Aggiungi almeno un CD o una traccia (massimo 100 file)')
    title=text(fields.get('title',''),True);artist=text(fields.get('artist',''))
    label=text(fields.get('label',''));genre=text(fields.get('genre',''))
    year=fields.get('year')
    require(year is None or (type(year) is int and 1000<=year<=9999),'Anno non valido')
    require(cover_action is None or isinstance(cover_action,str),'Copertina non valida')
    # Preserve the cover with None; empty string removes it.
    cover=image_data(cover_action) if cover_action else None
    from music_library.catalog import _path_key
    old={}
    if album_id is not None:
        previous=details(catalog,album_id,False)
        require(previous['kind']==kind,'Archivio non valido')
        old={_path_key(d['path']):d for d in previous['discs']}
    seen=set();discs=[]
    for raw in paths:
        require(isinstance(raw,str) and raw,'Percorso non valido')
        p=Path(raw).resolve();key=_path_key(p)
        require(p.suffix.lower() in EXTENSIONS,'Formato audio non supportato: '+p.name)
        require(key not in seen,'File audio già presente in questo album: '+p.name);seen.add(key)
        existing=old.get(key)
        if existing:
            duration=existing['duration'];disc_id=existing['id']
        else:
            require(p.is_file(),'File audio non disponibile: '+p.name)
            duration=probe(p);disc_id=uuid4().hex
            require(isinstance(duration,(int,float)) and math.isfinite(duration) and duration>0,'Durata non valida')
        discs.append((disc_id,str(p),duration))
    with catalog.connect() as c:
        c.execute('BEGIN IMMEDIATE');ensure(c)
        if album_id is None:
            album_id=uuid4().hex
            c.execute('INSERT INTO suite_albums VALUES(?,?,?,?,?,?,?,?)',(album_id,kind,title,artist,label,genre,year,cover))
        else:
            result=c.execute('UPDATE suite_albums SET title=?,artist=?,label=?,genre=?,year=? WHERE id=? AND kind=?',(title,artist,label,genre,year,album_id,kind))
            require(result.rowcount==1,'Album non presente')
            if cover_action is not None:c.execute('UPDATE suite_albums SET cover=? WHERE id=?',(cover,album_id))
            c.execute('DELETE FROM suite_album_discs WHERE album_id=?',(album_id,))
        c.executemany('INSERT INTO suite_album_discs VALUES(?,?,?,?,?)',[(disc_id,album_id,pos,path,duration) for pos,(disc_id,path,duration) in enumerate(discs,1)])
    return album_id

def remove(catalog,album_id):
    with catalog.connect() as c:
        ensure(c)
        require(c.execute('DELETE FROM suite_albums WHERE id=?',(album_id,)).rowcount==1,'Album non presente')
    return True

def disc(catalog,track_id):
    require(isinstance(track_id,str) and track_id.startswith(PREFIX),'File non valido')
    with catalog.connect() as c:
        ensure(c)
        row=c.execute('SELECT d.*,a.cover FROM suite_album_discs d JOIN suite_albums a ON a.id=d.album_id WHERE d.id=?',(track_id[len(PREFIX):],)).fetchone()
        require(row is not None,'File non presente')
        return dict(row)

def open_disc(playback,track_id):
    playback._check_thread()
    d=disc(playback.catalog,track_id)
    require(Path(d['path']).is_file(),'File audio non disponibile: individua nuovamente il file')
    playback.error=''
    playback.engine.open(d['path'])
    playback.track_id=track_id
    return playback.snapshot()


def _read_fields(path):
    from music_library.metadata import read_metadata
    tags=read_metadata(path)
    return {"title":path.stem,"album":tags["title"] or "",
            "artist":tags["artist"] or "","label":tags["label"] or "",
            "genre":tags["genre"] or "","year":tags["year"]}

def track_fields(catalog,track_id):
    from music_library.catalog import _file_signature,_assert_file_signature
    row=disc(catalog,track_id);path=Path(row["path"])
    require(path.is_file() and not path.is_symlink(),"File audio non disponibile")
    signature=_file_signature(path.stat())
    fields=_read_fields(path)
    _assert_file_signature(path,signature)
    # Encode nanosecond timestamps as text, not JavaScript numbers.
    return {"fields":fields,"stamp":json.dumps(signature),"path":str(path)}

def edit_track_fields(catalog,track_id,changes,stamp):
    from music_library.catalog import _sha256_file,_assert_file_signature,_path_key
    from music_library.file_tags import transaction,TEXT_FIELDS,_release_destination
    require(isinstance(changes,dict) and changes and set(changes)<=set(TEXT_FIELDS),"Campi non validi")
    require(isinstance(stamp,str) and len(stamp)<=256,"Riapri la scheda metadati")
    values={}
    for key,value in changes.items():
        if key=="year":
            require(type(value) is int and 1000<=value<=9999,"Anno non valido")
        else:
            require(isinstance(value,str) and value.strip() and len(value)<=4096,"Campo non valido: "+key)
            value=value.strip()
        values[key]=value
    require(isinstance(track_id,str) and track_id.startswith(PREFIX),"File non valido")
    with transaction(catalog) as (c,writer):
        c.execute("BEGIN IMMEDIATE");ensure(c)
        require(writer.enabled,"Scrittura metadati non disponibile")
        row=c.execute("SELECT path FROM suite_album_discs WHERE id=?",(track_id[len(PREFIX):],)).fetchone()
        require(row is not None,"File non presente")
        path=Path(row["path"])
        require(path.is_file() and not path.is_symlink(),"File audio non disponibile")
        digest,signature=_sha256_file(path)
        require(json.dumps(signature)==stamp,"File modificato esternamente: riapri la scheda")
        key=_path_key(path)
        loc=c.execute("SELECT * FROM locations WHERE path_key=?",(key,)).fetchone()
        if loc is not None:
            require(loc["available"] and loc["digest"]==digest,"File modificato esternamente: aggiorna la libreria prima di salvare")
            require(c.execute("SELECT COUNT(*) FROM locations WHERE track_id=?",(loc["track_id"],)).fetchone()[0]==1,
                    "Il brano ha più copie associate: modificalo dalla Libreria")
            for field,value in values.items():
                c.execute("""INSERT INTO metadata_overrides(track_id,field,value,provider,external_id,source_url)
                    VALUES(?,?,?,'manual','','') ON CONFLICT(track_id,field) DO UPDATE SET
                    value=excluded.value,provider='manual',external_id='',source_url='',updated_at=CURRENT_TIMESTAMP""",
                    (loc["track_id"],field,json.dumps(value,ensure_ascii=False)))
            writer.write(loc["track_id"],values)
        else:
            writer.write_archive_path(path,values,digest)
        target=_release_destination(path,values["title"]) if "title" in values else path
        actual=_read_fields(target)
        require(all(actual[k]==v for k,v in values.items()),"Verifica dei tag non riuscita: file originale ripristinato")
    return {"updated":1,"fields":actual,"path":str(target)}
