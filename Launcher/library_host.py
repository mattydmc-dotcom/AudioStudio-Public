"""Mount the verified Music Library source in a persistent native Qt page."""
import base64
from contextlib import ExitStack
import json
from pathlib import Path
import sys

from library_patch import verified_live, carbon_live, allowed_methods

HERE=Path(__file__).resolve().parent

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
