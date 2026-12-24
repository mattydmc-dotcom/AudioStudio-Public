"""Smoke all native entrypoints and mount the seven verified modules.
Run only on the relocated staging copy; the published package stays clean.
"""
import json
import os
import sqlite3
import subprocess
import sys
import time
from pathlib import Path
BASE=Path(__file__).resolve().parent.parent
HERE=BASE/'Launcher'
DATA=HERE/'DATA'
sys.path.insert(0,str(HERE))

def check_launchers():
    for mode,name in [('home','AudioStudio'),('player','AudioStudio Player'),('video','AudioStudio Video Studio'),('library','AudioStudio Music Library')]:
        marker=DATA/f'launch-check-{mode}.txt';marker.unlink(missing_ok=True)
        p=subprocess.Popen([str(BASE/(name+'.exe')),'--verify-launcher'],cwd=BASE)
        p.wait(timeout=20)
        deadline=time.monotonic()+15
        while not marker.is_file() and time.monotonic()<deadline:time.sleep(.1)
        assert marker.is_file() and Path(marker.read_text(encoding='utf-8'))==BASE,name

def run_modules(mode):
    from PySide6.QtCore import Qt,QCoreApplication,QTimer
    from PySide6.QtWidgets import QApplication,QMainWindow
    QCoreApplication.setAttribute(Qt.ApplicationAttribute.AA_ShareOpenGLContexts)
    app=QApplication(['AudioStudio CI'])
    window=QMainWindow();window.resize(1200,780)
    noop=lambda:None
    kwargs=dict(engine_folders=[BASE/'Engine'],data_dir=DATA)
    if mode=='library':
        from library_host import mount
        view=mount(BASE/'Apps/MusicLibrary',window,noop,False,noop)
        result=[]
        db=BASE/'Dati-Collaudo-Music-Library/music_library/catalog.sqlite'
        def ready(ok):
            if not ok:app.exit(20);return
            # Verify the WebChannel actual catalogue is initialized by the mounted backend.
            QTimer.singleShot(1000,check_page)
        def check_page():
            def verified(ready):
                if ready and db.is_file():
                    result.append(True);app.exit(0)
                else:QTimer.singleShot(300,check_page)
            view.page().runJavaScript("typeof window.pywebview !== 'undefined'",verified)
        view.loadFinished.connect(ready)
        app.aboutToQuit.connect(view.close_library)
    elif mode=='player':
        from player_host import mount
        view=mount(BASE/'Apps/Player',window,noop,False,noop,noop,standalone=True)
        app.aboutToQuit.connect(view.close_player)
        QTimer.singleShot(800,app.quit)
    else:
        module=__import__({'converter':'converter_host','normalizer':'normalizer_host','release':'release_host','downloader':'downloader_host'}[mode])
        view=module.mount(window,noop,False,noop,**kwargs)
        assert view.ffmpeg and Path(view.ffmpeg).is_relative_to(BASE), mode
        if mode=='downloader':assert Path(view.downloader).is_relative_to(BASE)
        close=getattr(view,'close_'+mode,None)
        if close:app.aboutToQuit.connect(close)
        QTimer.singleShot(500,app.quit)
    window.setCentralWidget(view);window.show()
    QTimer.singleShot(20000,lambda:app.exit(99))
    status=app.exec()
    if status:return status
    if mode=='library':
        db=BASE/'Dati-Collaudo-Music-Library/music_library/catalog.sqlite'
        assert db.is_file(),'Catalog not initialized'
        with sqlite3.connect(db) as c:
            assert c.execute('SELECT count(*) FROM tracks').fetchone()[0]==0
            assert c.execute('PRAGMA quick_check').fetchone()[0]=='ok'
    return 0

def main():
    if len(sys.argv)>1:return run_modules(sys.argv[1])
    check_launchers()
    for mode in ('library','player','converter','normalizer','release','downloader'):
        print('Smoke:',mode,flush=True)
        subprocess.run([sys.executable,'-I',__file__,mode],cwd=BASE,timeout=45,check=True)
    for name in ('ffmpeg.exe','ffprobe.exe','yt-dlp.exe','deno.exe'):
        subprocess.run([str(BASE/'Engine'/name),'--version' if name in ('yt-dlp.exe','deno.exe') else '-version'],cwd=BASE/'Engine',timeout=30,check=True)
    return 0
if __name__=='__main__':sys.exit(main())
