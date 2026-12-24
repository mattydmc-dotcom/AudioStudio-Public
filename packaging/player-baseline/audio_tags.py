from pathlib import Path
from mutagen import File
from mutagen.id3 import APIC
from mutagen.mp4 import MP4

def read_tags(path):
    result={"title":Path(path).stem,"artist":"","details":Path(path).suffix[1:].upper(),"cover":b""}
    try:
        audio=File(path)
        if audio is None: return result
        easy=File(path,easy=True)
        tags=easy.tags if easy is not None else None
        if tags:
            for key in ("title","artist"):
                values=tags.get(key)
                if values: result[key]=str(values[0])
        info=audio.info
        bitrate=getattr(info,"bitrate",0)
        rate=getattr(info,"sample_rate",0)
        if bitrate: result["details"]+=f" · {bitrate/1000:.0f} kbps"
        if rate: result["details"]+=f" · {rate/1000:g} kHz"
        pictures=getattr(audio,"pictures",[])
        if pictures:
            result["cover"]=next((p.data for p in pictures if p.type==3),pictures[0].data)
        elif isinstance(audio,MP4) and audio.tags:
            covers=audio.tags.get("covr",[])
            if covers: result["cover"]=bytes(covers[0])
        elif audio.tags:
            pictures=[v for v in audio.tags.values() if isinstance(v,APIC)]
            if pictures: result["cover"]=next((p.data for p in pictures if p.type==3),pictures[0].data)
    except Exception:
        pass
    return result
