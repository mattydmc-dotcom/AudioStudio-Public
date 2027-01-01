"""Mount the verified Music Library source in a persistent native Qt page."""
import base64
from contextlib import ExitStack
import json
import os
import math
import tempfile
from pathlib import Path
import sys

from library_patch import verified_live, carbon_live, allowed_methods

HERE=Path(__file__).resolve().parent

def _validate_columns(value):
    if not isinstance(value,dict) or set(value)!={"order","hidden","widths"}:
        raise ValueError("Preferenze colonne non valide")
    order,hidden,widths=value["order"],value["hidden"],value["widths"]
    keys=set(range(11))
    if not isinstance(order,list) or len(order)!=11 or any(type(i) is not int for i in order) or set(order)!=keys:
        raise ValueError("Ordine colonne non valido")
    if not isinstance(hidden,list) or len(hidden)>10 or any(type(i) is not int for i in hidden) or len(set(hidden))!=len(hidden) or not set(hidden)<=keys:
        raise ValueError("Visibilità colonne non valida")
    if widths is not None and (not isinstance(widths,list) or len(widths)!=11 or any(type(v) not in (int,float) or not math.isfinite(v) or not 28<=v<=100000 for v in widths)):
        raise ValueError("Larghezza colonne non valida")
    return value

def load_columns(path):
    if not path.is_file():
        return None
    return _validate_columns(json.loads(path.read_text(encoding="utf-8")))

def save_columns(path,value):
    value=_validate_columns(value)
    path.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="w",encoding="utf-8",dir=path.parent,prefix=".columns-",delete=False) as f:
        tmp=Path(f.name)
        try:
            json.dump(value,f,ensure_ascii=False,allow_nan=False)
            f.flush();os.fsync(f.fileno())
        except BaseException:
            f.close();tmp.unlink(missing_ok=True);raise
    try:os.replace(tmp,path)
    finally:tmp.unlink(missing_ok=True)

def find_source(link):
    p=Path(link).resolve()
    for folder in (p.parent,p.parent.parent):
        if (folder/"web_desktop/music_library_live.js").is_file():
            try: verified_live(folder)
            except ValueError: continue
            return folder
    return None

def mount(source, host, on_home, light, on_theme):
    # The source and runtime must be explicitly selected local files.
    source=Path(source).resolve()
    live=verified_live(source)
    entry=source/"web_desktop/music_library.html"
    if not entry.is_file():
        raise ValueError("Sorgente Music Library incompleto.")
    runtime=Path(sys.executable).resolve()
    prepared=runtime.parents[3]
    if runtime != (prepared/".portable-build/python/tools/python.exe").resolve():
        raise ValueError("Avvia la Home con il runtime portable Music Library già preparato.")
    # Keep one instance of this data store even while the Home is displayed.
    sys.path.insert(0,str(source))
    sys.path.insert(0,str(source/"web_desktop"))
    from scripts.launch_trial import portable_paths, check_dependencies, ensure_trial_data, trial_lock
    # Full 1.0 uses the common Engine folder and requires no legacy executable.
    if (prepared/"FULL-PACKAGE.flag").is_file():
        expected=prepared/".portable-build/python/tools/python.exe"
        portable=prepared
        for name in ("ffmpeg.exe","ffprobe.exe"):
            if not (portable/"Engine"/name).is_file():raise ValueError("Motore mancante: "+name)
    else:
        prepared,expected,portable=portable_paths(prepared)
    if runtime!=expected.resolve():
        raise ValueError("Runtime Music Library non corrispondente.")
    check_dependencies(source/"requirements.txt")
    stack=ExitStack()
    try:
        stack.enter_context(trial_lock(prepared))
        data,_=ensure_trial_data(prepared,portable)
        import app_paths
        app_paths.ROOT=portable
        app_paths.DATA=data
        app_paths.TRIAL_MODE=True
        from PySide6.QtCore import QObject, Slot, QFile, QIODevice, QUrl
        from PySide6.QtWebEngineCore import QWebEngineScript
        from PySide6.QtWebChannel import QWebChannel
        from qt_desktop import AudioView, LocalPage
        from qt_backend import DesktopBridge, resolve_ffmpeg
        from qt_channel import AudioChannel, METHODS
        from music_library.auto_enrichment import AutoEnrichment
        import shutil

        class LocalOnly(AutoEnrichment):
            def settings(self):
                return dict(super().settings(),online=False,itunes=False,coverart=False)

        class Backend(DesktopBridge):
            def library_episode_pick(self, action, number=None):
                from PySide6.QtWidgets import QFileDialog
                if action=="album-discs":
                    return QFileDialog.getOpenFileNames(self._window,"Aggiungi CD o file musicali","","Audio (*.mp3 *.wav *.flac *.m4a *.aac *.ogg *.opus *.aiff *.aif *.wma)")[0]
                if action=="album-release-playback":
                    # This call runs on the Qt GUI thread. Release the loaded
                    # file before the metadata transaction, including paused media.
                    from album_archive import disc
                    from music_library.catalog import _path_key
                    playback=getattr(self,"_playback",None)
                    if playback is None:return False
                    target=disc(self._library_api().model.catalog,number)["path"]
                    loaded=playback.engine.player.source().toLocalFile()
                    if not loaded or _path_key(loaded)!=_path_key(target):return False
                    playback.engine.stop()
                    playback.engine.player.setSource(QUrl())
                    playback.track_id=None
                    return True
                if action=="album-cover":
                    return QFileDialog.getOpenFileName(self._window,"Scegli copertina","","Immagini (*.jpg *.jpeg *.png *.webp *.bmp)")[0] or None
                return super().library_episode_pick(action,number)

            def library_episode(self, action, args):
                if not isinstance(action,str) or not action.startswith("album-"):
                    return super().library_episode(action,args)
                from album_archive import list_albums, details, artwork, save_album, remove, probe_audio, track_fields, edit_track_fields
                if not isinstance(args,list):raise ValueError("Parametri non validi")
                catalog=self._library_api().model.catalog
                ops={"album-list":list_albums,"album-details":details,"album-cover":artwork,"album-remove":remove,"album-track-fields":track_fields}
                if action in ops and len(args)==1:return ops[action](catalog,*args)
                if action=="album-track-edit" and len(args)==3:return edit_track_fields(catalog,*args)
                if action=="album-save" and len(args)==5:
                    probe=next((str(p) for p in (portable/"Engine/ffprobe.exe",portable/"Engine/ffprobe") if p.is_file()),None) or shutil.which("ffprobe")
                    return save_album(catalog,*args,lambda path:probe_audio(path,probe))
                raise ValueError("Operazione archivio non valida")

            def library_play(self, track_id):
                from album_archive import PREFIX, open_disc
                if isinstance(track_id,str) and track_id.startswith(PREFIX):
                    return open_disc(self._library_playback(),track_id)
                return super().library_play(track_id)

            def library_artwork(self, track_id):
                from album_archive import PREFIX, disc, cover_url
                if isinstance(track_id,str) and track_id.startswith(PREFIX):
                    return cover_url(disc(self._library_api().model.catalog,track_id)["cover"])
                return super().library_artwork(track_id)

            def library_playback_waveform(self, track_id):
                from album_archive import PREFIX
                if isinstance(track_id,str) and track_id.startswith(PREFIX):
                    # Long CD mixes should not block the serial catalog worker.
                    return []
                return super().library_playback_waveform(track_id)

            def _enrichment(self):
                if not hasattr(self,"_auto_enrichment"):
                    probe=next((str(p) for p in (portable/"Engine/ffprobe.exe",portable/"Engine/ffprobe") if p.is_file()),None) or shutil.which("ffprobe")
                    self._auto_enrichment=LocalOnly(self._library_api().model.catalog,data/"music_library/covers",resolve_ffmpeg(),probe)
                return self._auto_enrichment
            def library_enrichment_configure(self, paused=None, online=None, retry=False, itunes=None, coverart=None):
                if any(v is not None for v in (online,itunes,coverart)):
                    raise ValueError("L'unica fonte online della suite è Beatport tramite consultazione visiva.")
                return self._enrichment().configure(paused,None,retry,None,None)
            def library_scan_start(self, use_ai=False, ai_limit=10, track_ids=None):
                return self._enrichment().scan_start(False,ai_limit,track_ids)

        enabled=allowed_methods(METHODS)
        class Channel(AudioChannel):
            @Slot(str,str,str)
            def invoke(self,request_id,method,raw_args):
                if method not in enabled:
                    self.completed.emit(request_id,json.dumps({"ok":False,"error":"Azione non disponibile nella suite"}))
                else:
                    super().invoke(request_id,method,raw_args)

        class Navigation(QObject):
            @Slot()
            def home(self):
                on_home()
            @Slot()
            def toggle_theme(self):
                on_theme()
            @Slot(result=str)
            def load_columns(self):
                try:return json.dumps({"ok":True,"value":load_columns(data/"music_library/columns.json")})
                except Exception as e:return json.dumps({"ok":False,"error":str(e)})
            @Slot(str,result=str)
            def save_columns(self,raw):
                try:
                    if len(raw)>4096:raise ValueError("Preferenze colonne troppo grandi")
                    save_columns(data/"music_library/columns.json",json.loads(raw))
                    return json.dumps({"ok":True})
                except Exception as e:return json.dumps({"ok":False,"error":str(e)})

        view=AudioView(host)
        view.setAcceptDrops(True)
        page=LocalPage(view);view.setPage(page)
        backend=Backend();backend._window=view
        adapter=Channel(backend,page)
        stack.callback(adapter.close)
        nav=Navigation(page)
        channel=QWebChannel(page);channel.registerObject("audioBackend",adapter);channel.registerObject("suiteNavigation",nav)
        page.setWebChannel(channel)
        resource=QFile(":/qtwebchannel/qwebchannel.js")
        if not resource.open(QIODevice.OpenModeFlag.ReadOnly):raise RuntimeError("Risorsa Qt WebChannel non disponibile.")
        bridge=bytes(resource.readAll()).decode("utf-8");resource.close()
        bridge+="""
new QWebChannel(qt.webChannelTransport,function(channel){
 const bridge=channel.objects.audioBackend,pending=new Map();let seq=0;
 bridge.completed.connect((id,raw)=>{const p=pending.get(id);if(!p)return;pending.delete(id);
 try{const r=JSON.parse(raw);if(r.ok)p.resolve(r.value);else p.reject(new Error(r.error));}catch(e){p.reject(e);}});
 const api={};for(const method of METHODS_PLACEHOLDER){api[method]=(...args)=>new Promise((resolve,reject)=>{
 const id=String(++seq);pending.set(id,{resolve,reject});try{bridge.invoke(id,method,JSON.stringify(args));}catch(e){pending.delete(id);reject(e);}});}
 window.audioSuiteHome=()=>channel.objects.suiteNavigation.home();
 window.audioSuiteToggleTheme=()=>channel.objects.suiteNavigation.toggle_theme();
 const navigation=channel.objects.suiteNavigation;
 const columnReply=(resolve,reject)=>(raw)=>{try{const r=JSON.parse(raw);if(r.ok)resolve(r.value);else reject(new Error(r.error));}catch(e){reject(e);}};
 window.audioSuiteColumns={
   load:()=>new Promise((resolve,reject)=>navigation.load_columns(columnReply(resolve,reject))),
   save:value=>new Promise((resolve,reject)=>navigation.save_columns(JSON.stringify(value),columnReply(resolve,reject)))
 };
 window.pywebview={api};window.dispatchEvent(new Event('pywebviewready'));
});
""".replace("METHODS_PLACEHOLDER",json.dumps(sorted(enabled)))
        css=(HERE/"library_carbon.css").read_text(encoding="utf-8")
        font=HERE/"assets/Jost-Regular.ttf"
        script=carbon_live(live,css,light,base64.b64encode(font.read_bytes()).decode("ascii") if font.is_file() else "")
        def inject(name,code):
            s=QWebEngineScript();s.setName(name);s.setInjectionPoint(QWebEngineScript.InjectionPoint.DocumentReady)
            s.setWorldId(QWebEngineScript.ScriptWorldId.MainWorld);s.setRunsOnSubFrames(False);s.setSourceCode(code);page.scripts().insert(s)
        inject("AudioStudio bridge",bridge)
        inject("Music Library Carbon",script)
        def drop_filter(ok):
            if not ok:return
            target=view.focusProxy()
            if target is not None and target is not view:target.installEventFilter(view)
        view.loadFinished.connect(drop_filter)
        # Native objects must stay alive for the lifetime of the page.
        view._suite_objects=(backend,adapter,nav,channel,stack)
        view.close_library=stack.close
        view.set_library_theme=lambda is_light:page.runJavaScript("document.documentElement.dataset.carbonTheme="+json.dumps("light" if is_light else "dark"))
        view.load(QUrl.fromLocalFile(str(entry)))
        return view
    except BaseException:
        stack.close()
        raise
