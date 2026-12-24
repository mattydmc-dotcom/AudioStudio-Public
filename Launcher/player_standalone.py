"""Portable standalone Carbon Player. Same verified engine and IPC as the suite."""
from pathlib import Path
import json
import sys

HERE=Path(__file__).resolve().parent
DATA=HERE/'DATA'
CONFIG=DATA/'player-launch.json'
EXTENSIONS=(".mp3",".wav",".flac",".aac",".m4a",".aiff",".aif",".ogg",".opus",".wma")
PROGID="AudioStudioPlayer.Carbon.Audio"
APP="AudioStudio Player (Carbon)"
CAPABILITIES=r"Software\AudioStudioPlayer\Carbon\Capabilities"

def remember_launch(source,light):
    DATA.mkdir(parents=True,exist_ok=True)
    python=Path(sys.executable).resolve()
    console=python.with_name('python.exe')
    if console.is_file():python=console
    temp=CONFIG.with_suffix('.tmp')
    from portable_paths import stored
    temp.write_text(json.dumps({'source':stored(source),'light':bool(light)},ensure_ascii=False),encoding='utf-8')
    temp.replace(CONFIG)
    # The packaged EXEs always resolve the adjacent runtime; no absolute cache.
    if not (HERE.parent/'VERSION.txt').is_file():
        (DATA/'player-runtime.txt').write_text(str(python),encoding='utf-8')

def register_windows(parent=None):
    """Only invoked by the user's explicit registration button, not at launch."""
    from PySide6.QtWidgets import QMessageBox
    from PySide6.QtCore import QUrl
    from PySide6.QtGui import QDesktopServices
    if sys.platform!='win32':
        QMessageBox.warning(parent,'Windows','Disponibile solo su Windows.');return
    if (HERE.parent/'AudioStudio Player.exe').is_file():
        from portable_entry import register
        return register('player',parent)
    if not CONFIG.is_file():
        QMessageBox.warning(parent,'Windows','Apri prima il Player dalla Home.');return
    pythonw=Path(sys.executable).resolve().with_name('pythonw.exe')
    if not pythonw.is_file():
        QMessageBox.warning(parent,'Windows','Il runtime portable non contiene pythonw.exe. Serve la versione eseguibile finale per registrarlo.');return
    if QMessageBox.question(parent,'Registra Player','Aggiungere AudioStudio Player (Carbon) tra le app disponibili per i file audio? Non modifica il lettore predefinito finché non lo scegli nelle impostazioni di Windows.')!=QMessageBox.StandardButton.Yes:return
    try:
        import winreg as reg
        exe=str(pythonw);script=str(Path(__file__).resolve())
        def put(path,name,value):
            with reg.CreateKey(reg.HKEY_CURRENT_USER,path) as key:reg.SetValueEx(key,name,0,reg.REG_SZ,value)
        base="Software\\Classes\\"+PROGID
        put(base,"","File audio AudioStudio Player (Carbon)")
        put(base+r"\DefaultIcon","",f'"{exe}",0')
        put(base+r"\shell\open\command","",f'"{exe}" -I "{script}" "%1"')
        put(CAPABILITIES,"ApplicationName",APP)
        put(CAPABILITIES,"ApplicationDescription","Lettore audio locale e portable")
        put(CAPABILITIES,"ApplicationIcon",f'"{exe}",0')
        for ext in EXTENSIONS:
            put(CAPABILITIES+r"\FileAssociations",ext,PROGID)
            put("Software\\Classes\\"+ext+r"\OpenWithProgids",PROGID,"")
        put(r"Software\RegisteredApplications",APP,CAPABILITIES)
        import ctypes
        ctypes.windll.shell32.SHChangeNotify(0x08000000,0,None,None)
    except (OSError,ValueError) as exc:
        QMessageBox.warning(parent,'Windows',str(exc));return
    QDesktopServices.openUrl(QUrl('ms-settings:defaultapps'))

def main():
    sys.path.insert(0,str(HERE))
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication,QMainWindow,QMessageBox,QFileDialog,QSizePolicy
    from PySide6.QtGui import QFontDatabase,QFont,QIcon
    from player_host import mount,verify_source,ForwardedPlayer
    from home import apply_native_titlebar
    app=QApplication(sys.argv);app.setApplicationName('AudioStudio Player')
    icon=DATA/'Icons'/'player.ico'
    if icon.is_file():app.setWindowIcon(QIcon(str(icon)))
    font=HERE/'assets'/'Jost-Regular.ttf'
    if font.is_file():QFontDatabase.addApplicationFont(str(font))
    app.setFont(QFont('Jost',11))
    try:config=json.loads(CONFIG.read_text(encoding='utf-8'))
    except (OSError,ValueError):config={}
    if not config:
        try:config=json.loads((DATA/'home.json').read_text(encoding='utf-8'));config={'source':config.get('player_source',''),'light':config.get('light',False)}
        except (OSError,ValueError):config={}
    if not isinstance(config,dict):config={}
    from portable_paths import absolute
    source=absolute(config.get('source','') or '')
    try:source=verify_source(source)
    except (ValueError,OSError):
        picked=QFileDialog.getExistingDirectory(None,'Seleziona il sorgente AudioStudio Player',str(HERE.parent))
        if not picked:return 0
        try:source=verify_source(picked)
        except (ValueError,OSError) as exc:QMessageBox.warning(None,'AudioStudio Player',str(exc));return 1
    light=bool(config.get('light',False))
    remember_launch(source,light)
    window=QMainWindow();window.setWindowTitle('AudioStudio Player')
    view=None;last_mode=None
    def layout(v):
        nonlocal last_mode
        if window.centralWidget() is not v:return
        w,h=v.logical_size()
        if v.mode=='full':
            window.setMinimumSize(900,575)
            if last_mode!=v.mode:window.resize(w,h)
        else:
            window.setMinimumSize(0,0)
            if window.isMaximized():window.showNormal()
            window.resize(w,h)
        last_mode=v.mode
        if bool(window.windowFlags()&Qt.WindowStaysOnTopHint)!=v.pinned:
            visible=window.isVisible();window.setWindowFlag(Qt.WindowStaysOnTopHint,v.pinned)
            if visible:window.show()
    def skin():
        c=view.colors()
        app.setStyleSheet(f"QWidget{{background:{c['bg']};color:{c['text']};}} QMenu{{background:{c['surface']};color:{c['text']};border:1px solid {c['line']};}} QMenu::item:selected{{background:{c['selected']};}}")
        apply_native_titlebar(int(window.winId()),not light,c)
    def theme():
        nonlocal light
        light=not light;view.set_player_theme(light);remember_launch(source,light);skin()
    def activate():
        # The shared Player host restores and activates the window after IPC.
        pass
    paths=[str(Path(x).resolve()) for x in sys.argv[1:] if Path(x).is_file() and Path(x).suffix.lower() in EXTENSIONS]
    try:
        view=mount(source,window,None,light,theme,activate,on_layout=layout,standalone=True,paths=paths,on_register=lambda:register_windows(window))
    except ForwardedPlayer:return 0
    except (RuntimeError,ImportError,ValueError,OSError) as exc:QMessageBox.warning(None,'AudioStudio Player',str(exc));return 1
    view.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Ignored)
    window.setCentralWidget(view);layout(view);app.aboutToQuit.connect(view.close_player);window.show();skin();view.setFocus()
    return app.exec()

if __name__=='__main__':sys.exit(main())
