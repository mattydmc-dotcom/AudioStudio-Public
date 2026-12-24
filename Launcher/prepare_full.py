"""Fresh package initialization; no personal configurations or media are copied."""
import json
import shutil
import sys
from pathlib import Path

HERE=Path(__file__).resolve().parent
BASE=HERE.parent
sys.path.insert(0,str(HERE))
from home import defaults,save
from player_host import verify_source
from library_patch import verified_live

def main():
    library=BASE/'Apps/MusicLibrary'
    player=BASE/'Apps/Player'
    verify_source(player)
    verified_live(library)
    data=HERE/'DATA'
    data.mkdir(exist_ok=True)
    obj=defaults()
    obj['library_source']='Apps/MusicLibrary'
    obj['player_source']='Apps/Player'
    for a in obj['apps']:
        if a['id']=='video':a['path']='Engine/VideoStudio.exe'
    save(data/'home.json',obj)
    (data/'player-launch.json').write_text(json.dumps({'source':'Apps/Player','light':False}),encoding='utf-8')
    (data/'converter-settings.json').write_text(json.dumps({'engine':'Engine'}),encoding='utf-8')
    (data/'downloader-settings.json').write_text(json.dumps({'ffmpeg':'Engine','downloader':'Engine/yt-dlp.exe'}),encoding='utf-8')
    (data/'normalizer-engine.txt').write_text('Engine',encoding='utf-8')
    (BASE/'VERSION.txt').write_text('AudioStudio 1.0 Portable\n',encoding='utf-8')
    (BASE/'FULL-PACKAGE.flag').write_text('1.0\n',encoding='utf-8')
    trial=BASE/'Dati-Collaudo-Music-Library'
    (trial/'music_library').mkdir(parents=True)
    (trial/'collaudo.flag').write_text('AudioStudio 1.0 - nuovo catalogo vuoto\n',encoding='utf-8')
    # Native EXEs are generated with the relocated runtime, not the build-host Python.
    import build_launchers
    assert build_launchers.main()==0
    (data/'runtime-path.txt').unlink(missing_ok=True)
    # Use the exact same Silver icon for the C++ video window as for its wrapper.
    from PIL import Image
    Image.open(data/'Icons/video.ico').save(BASE/'video-brand.png')
    shutil.copy2(data/'Icons/video.ico',BASE/'video-brand.ico')

if __name__=='__main__':main()
