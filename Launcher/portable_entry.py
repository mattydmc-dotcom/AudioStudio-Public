"""Entrypoints for the four portable Windows EXEs; reuse the approved engines."""
import os
import subprocess
import sys
import traceback
from pathlib import Path

HERE=Path(__file__).resolve().parent
BASE=HERE.parent
DATA=HERE/'DATA'
CONFIG=DATA/'home.json'
NAMES={'home':'AudioStudio','player':'AudioStudio Player','video':'AudioStudio Video Studio','library':'AudioStudio Music Library'}
VIDEO_EXTENSIONS=('.mp4','.mkv','.avi','.mov','.wmv','.webm','.m4v','.mpeg','.mpg','.ts','.m2ts','.flv','.3gp')
sys.path.insert(0,str(HERE))

def qt_app(mode):
    from PySide6.QtCore import Qt,QCoreApplication
    from PySide6.QtGui import QIcon
    from PySide6.QtWidgets import QApplication
    QCoreApplication.setAttribute(Qt.ApplicationAttribute.AA_ShareOpenGLContexts)
    app=QApplication([NAMES[mode]])
    app.setApplicationName(NAMES[mode])
    icon=DATA/'Icons'/f'{mode}.ico'
    if icon.is_file():app.setWindowIcon(QIcon(str(icon)))
    return app

def library():
    from PySide6.QtWidgets import QMainWindow,QFileDialog,QMessageBox
    from PySide6.QtGui import QFontDatabase,QFont
    from home import load,save,resolve_path,apply_native_titlebar
    from library_host import mount,find_source
    app=qt_app('library')
    font=HERE/'assets/Jost-Regular.ttf'
    if font.is_file():QFontDatabase.addApplicationFont(str(font))
    app.setFont(QFont('Jost',11))
    data=load(CONFIG)
    source=data.get('library_source')
    if not isinstance(source,str) or not Path(source).is_dir():
        source=None
        entry=next((x for x in data['apps'] if x['id']=='library'),None)
        if entry and entry['path']:
            try:source=find_source(resolve_path(BASE,entry['path']))
            except ValueError:pass
        if not source:source=QFileDialog.getExistingDirectory(None,'Seleziona il sorgente Music Library collaudato',str(BASE))
    if not source:return 0
    window=QMainWindow()
    window.setWindowTitle('AudioStudio — Music Library')
    window.setMinimumSize(1100,680)
    light=bool(data['light'])
    def skin():
        apply_native_titlebar(int(window.winId()),not light,{'bg':'#F0F1F2' if light else '#15191C','text':'#22282D' if light else '#E4E8EB','line':'#D1D5D8' if light else '#32383D'})
    def theme():
        nonlocal light
        light=not light
        view.set_library_theme(light)
        latest=load(CONFIG);latest['light']=light;save(CONFIG,latest)
        skin()
    try:
        view=mount(source,window,window.close,light,theme)
    except (ValueError,RuntimeError,ImportError,OSError) as exc:
        QMessageBox.warning(window,'Music Library',str(exc));return 1
    app.aboutToQuit.connect(view.close_library)
    # The independent application has no Home navigation.
    from PySide6.QtWebEngineCore import QWebEngineScript
    script=QWebEngineScript();script.setName('Standalone navigation')
    script.setInjectionPoint(QWebEngineScript.InjectionPoint.DocumentReady)
    script.setWorldId(QWebEngineScript.ScriptWorldId.MainWorld)
    script.setSourceCode("(()=>{const s=document.createElement('style');s.textContent='button.suite-home{display:none!important}';document.head.append(s)})()")
    view.page().scripts().insert(script)
    view.loadFinished.connect(lambda ok: view.page().runJavaScript("document.querySelector('button.suite-home')?.remove()") if ok else None)
    window.setCentralWidget(view)
    latest=load(CONFIG);latest['library_source']=str(Path(source).resolve());save(CONFIG,latest)
    window.showMaximized();skin()
    return app.exec()

def video_exe(parent=None):
    from PySide6.QtWidgets import QFileDialog
    from home import load,save,resolve_path,store_path
    data=load(CONFIG)
    entry=next((a for a in data['apps'] if a['id']=='video'),None)
    if entry is None:raise ValueError('Ripristina prima la scheda Video Studio dalla Home.')
    wrapper=(BASE/(NAMES['video']+'.exe')).resolve()
    try:
        exe=resolve_path(BASE,entry['path'])
        if exe.suffix.lower()!='.exe' or exe==wrapper:raise ValueError('Serve il VideoStudio.exe originale.')
        return exe
    except ValueError:
        file,_=QFileDialog.getOpenFileName(parent,'Collega il VideoStudio.exe originale',str(BASE),'Eseguibili (*.exe)')
        if not file:return None
        exe=Path(file).resolve(strict=True)
        if exe==wrapper or exe.suffix.lower()!='.exe':raise ValueError('Seleziona il VideoStudio.exe originale, non il nuovo avvio.')
        entry['path']=store_path(BASE,exe);save(CONFIG,data)
        return exe

def video(args):
    app=qt_app('video')
    exe=video_exe()
    if not exe:return 0
    paths=[str(Path(x).resolve()) for x in args if Path(x).is_file() and Path(x).suffix.lower() in VIDEO_EXTENSIONS]
    subprocess.Popen([str(exe),*paths],cwd=str(exe.parent),shell=False)
    return 0

def register(mode,parent=None):
    """Offer Windows a user-selectable app, without modifying UserChoice."""
    from PySide6.QtWidgets import QMessageBox
    from PySide6.QtCore import QUrl
    from PySide6.QtGui import QDesktopServices
    if mode=='player':
        from player_standalone import EXTENSIONS
        exts=EXTENSIONS
    else:exts=VIDEO_EXTENSIONS
    exe=BASE/(NAMES[mode]+'.exe')
    if not exe.is_file():
        QMessageBox.warning(parent,'AudioStudio','Esegui prima Crea-EXE.cmd.');return
    if QMessageBox.question(parent,'App predefinite',f'Registrare {NAMES[mode]} tra le app disponibili in Windows? La scelta del programma predefinito resta tua.')!=QMessageBox.StandardButton.Yes:return
    import winreg
    progid='AudioStudio.Portable.'+mode
    caps='Software\\AudioStudioPortable\\'+mode+'\\Capabilities'
    def put(path,name,value):
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER,path) as k:winreg.SetValueEx(k,name,0,winreg.REG_SZ,value)
    base='Software\\Classes\\'+progid
    put(base,'',NAMES[mode])
    put(base+r'\DefaultIcon','',f'"{exe}",0')
    put(base+r'\shell\open\command','',f'"{exe}" "%1"')
    put(caps,'ApplicationName',NAMES[mode])
    put(caps,'ApplicationDescription','Lettore multimediale portable AudioStudio')
    put(caps,'ApplicationIcon',f'"{exe}",0')
    put(r'Software\RegisteredApplications',NAMES[mode],caps)
    for ext in exts:
        put(caps+r'\FileAssociations',ext,progid)
        put('Software\\Classes\\'+ext+r'\OpenWithProgids',progid,'')
    import ctypes
    ctypes.windll.shell32.SHChangeNotify(0x08000000,0,None,None)
    QDesktopServices.openUrl(QUrl('ms-settings:defaultapps'))

def main():
    # The portable bundle carries its optional YouTube JavaScript runtime.
    if (BASE/'VERSION.txt').is_file():
        os.environ['PATH']=str(BASE/'Engine')+os.pathsep+os.environ.get('PATH','')
    mode,*args=sys.argv[1:]
    if mode not in NAMES:raise ValueError('Avvio non riconosciuto.')
    sys.argv=[str(HERE/'portable_entry.py'),*args]
    if args==['--verify-launcher'] and (BASE/'FULL-PACKAGE.flag').is_file():
        (DATA/f'launch-check-{mode}.txt').write_text(str(BASE),encoding='utf-8');return 0
    if mode in ('player','video') and args==['--register']:
        app=qt_app(mode);register(mode);return 0
    if mode=='home':
        from home import main as launch
        return launch()
    if mode=='library':return library()
    if mode=='video':return video(args)
    import player_standalone as player
    player.register_windows=lambda parent=None:register('player',parent)
    return player.main()

if __name__=='__main__':
    try:sys.exit(main())
    except Exception as exc:
        try:
            DATA.mkdir(exist_ok=True)
            (DATA/'launch-error.log').write_text(traceback.format_exc(),encoding='utf-8')
        except OSError:pass
        if os.name=='nt':
            import ctypes
            ctypes.windll.user32.MessageBoxW(None,str(exc)+'\nDettagli: Launcher/DATA/launch-error.log','AudioStudio',0x10)
        else:traceback.print_exc()
        sys.exit(1)
