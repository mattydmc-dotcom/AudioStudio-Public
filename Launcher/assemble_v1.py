"""Assemble a new, relocatable 1.0 folder entirely from local working assets.
The existing installation and its catalog are never modified. No downloads.
"""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

HERE=Path(__file__).resolve().parent
BASE=HERE.parent
sys.path.insert(0,str(HERE))
from portable_paths import absolute
from home import load,save,defaults
from player_host import verify_source,SOURCES
from library_patch import verified_live

VERSION='1.0'
NAMES=('AudioStudio','AudioStudio Player','AudioStudio Video Studio','AudioStudio Music Library')
RUNTIME=Path('.portable-build/python/tools/python.exe')
TRIAL='Dati-Collaudo-Music-Library'
REQUIRED=('home.py','portable_entry.py','player_standalone.py','library_host.py','library_patch.py',
          'library_carbon.css','player_host.py','converter_host.py','normalizer_host.py','release_host.py','downloader_host.py','portable_paths.py')
SKIP={'__pycache__','.git','.github','.pytest_cache'}

def path_in(value,base=BASE):
    return Path(absolute(value,base)) if value else None

def read_json(path):
    if not path.is_file():return {}
    obj=json.loads(path.read_text(encoding='utf-8'))
    if not isinstance(obj,dict):raise ValueError('Configurazione non valida: '+str(path))
    return obj

def write_json(path,value):
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(value,ensure_ascii=False,indent=2),encoding='utf-8')

def check_file(path):
    if not path.is_file():raise ValueError('File mancante: '+str(path))
    return path

def confirm(msg):
    return input(msg+' [s/N] ').strip().lower() in ('s','si','sì')

def select_path(label,initial,valid):
    p=initial
    while True:
        if p:
            try:return valid(p)
            except (OSError,ValueError) as exc:print(str(exc),flush=True)
        s=input(label+' (Invio per annullare): ').strip().strip('"')
        if not s:raise RuntimeError('Operazione annullata.')
        p=Path(s).resolve()

def verify_library(p):
    p=p.resolve()
    verified_live(p)
    for x in ('requirements.txt','scripts/launch_trial.py','music_library/__init__.py','web_desktop/qt_backend.py','web_desktop/music_library.html'):
        check_file(p/x)
    return p

def verify_video(p):
    p=check_file(p.resolve())
    if p.name.casefold()!='videostudio.exe':raise ValueError('Seleziona il VideoStudio.exe originale (non il launcher della suite).')
    if BASE.is_relative_to(p.parent) or p.parent in (p.parent.parent,Path.home(),Path.home()/'Desktop',Path.home()/'Downloads',Path.home()/'Documents'):
        raise ValueError('Video Studio deve trovarsi in una propria cartella portable dedicata.')
    with p.open('rb') as f:
        if f.read(2)!=b'MZ':raise ValueError('VideoStudio.exe non valido.')
    return p

def verify_downloader(p):
    if p.name.lower()!='yt-dlp.exe':raise ValueError('Seleziona yt-dlp.exe')
    return check_file(p)

def check_directory_copy(source,target):
    # Never follow reparse-point directories into unrelated data.
    def ignore(folder,names):
        omitted=[]
        for n in names:
            p=Path(folder)/n
            if n in SKIP or n.endswith('.pyc'):
                omitted.append(n)
            elif p.is_symlink() or getattr(p,'is_junction',lambda:False)():
                raise ValueError('Collegamento simbolico o junction non trasferibile: '+str(p))
        return omitted
    if source.is_symlink() or getattr(source,'is_junction',lambda:False)():
        raise ValueError('Cartella collegata non trasferibile: '+str(source))
    shutil.copytree(source,target,ignore=ignore)

def copy_file(source,target):
    check_file(source)
    target.parent.mkdir(parents=True,exist_ok=True)
    shutil.copy2(source,target)

def copy_library_source(source,target):
    target.mkdir(parents=True)
    for name in ('music_library','web_desktop','scripts'):
        check_directory_copy(source/name,target/name)
    for p in source.iterdir():
        if p.is_file() and (p.suffix.lower()=='.py' or p.name.lower() in ('requirements.txt','license','license.txt','readme.md','notice')):
            copy_file(p,target/p.name)
    if (source/'assets').is_dir():check_directory_copy(source/'assets',target/'assets')
    verify_library(target)

def copy_ffmpeg(source,target):
    for name in ('ffmpeg.exe','ffprobe.exe'):
        copy_file(source/name,target/name)
    for p in source.iterdir():
        if p.is_file() and (p.suffix.lower()=='.dll' or p.name.lower().startswith(('license','copying','notice'))):
            copy_file(p,target/p.name)

def stage_settings(stage,config,video):
    data=stage/'Launcher/DATA'
    # Keep user ordering/categories and external links, omit phase 2.
    config=dict(config)
    config['apps']=[dict(x) for x in config['apps'] if x['id'] not in ('mix','dj')]
    # Ensure all seven shipped applications exist even if a test card had been removed.
    seen={x['id'] for x in config['apps']}
    for x in defaults()['apps']:
        if x['id'] not in seen and x['id'] not in ('audacity','djstudio'):config['apps'].append(x)
    for item in config['apps']:
        mode=item['id']
        if mode=='video':item['path']='Apps/VideoStudio/'+video.name
        elif mode in ('library','player','converter','normalizer','release','downloader'):item['path']=''
        elif item['path']:
            # External software is not part of this package. Keep its explicit path
            # as a reference; on the new machine it may need to be relinked.
            item['path']=str(path_in(item['path']))
    config['library_source']='Apps/MusicLibrary'
    config['player_source']='Apps/Player'
    save(data/'home.json',config)
    write_json(data/'player-launch.json',{'source':'Apps/Player','light':bool(config['light'])})
    cfg=read_json(data/'converter-settings.json')
    cfg['engine']='Engine';write_json(data/'converter-settings.json',cfg)
    (data/'normalizer-engine.txt').write_text('Engine',encoding='utf-8')
    cfg=read_json(data/'downloader-settings.json')
    cfg['ffmpeg']='Engine';cfg['downloader']='Engine/yt-dlp.exe'
    if cfg.get('output') and not Path(cfg['output']).is_absolute():cfg['output']=str(path_in(cfg['output']))
    write_json(data/'downloader-settings.json',cfg)
    for filename in ('runtime-path.txt','player-runtime.txt','launch-error.log'):
        (data/filename).unlink(missing_ok=True)
    # No test music data, trial catalogue, artwork or imported playlists.
    trial=stage/TRIAL
    (trial/'music_library').mkdir(parents=True)
    (trial/'collaudo.flag').write_text('AudioStudio 1.0: nuovo catalogo vuoto\n',encoding='utf-8')

def check_package(stage):
    for name in NAMES:
        with check_file(stage/(name+'.exe')).open('rb') as f:
            if f.read(2)!=b'MZ':raise ValueError('EXE non valido: '+name)
    check_file(stage/RUNTIME)
    verify_library(stage/'Apps/MusicLibrary')
    verify_source(stage/'Apps/Player')
    check_file(stage/'Apps/VideoStudio/VideoStudio.exe')
    check_file(stage/'Engine/yt-dlp.exe')
    # Run the copied runtime and engine binaries with their new working directory.
    code="""import sys,pathlib
root=pathlib.Path(sys.argv[1])
sys.path.insert(0,str(root/'Launcher/PlayerDeps'))
sys.path.insert(0,str(root/'Apps/MusicLibrary'))
from PySide6 import QtWidgets,QtMultimedia,QtWebEngineWidgets
import mutagen,imageio_ffmpeg
from scripts.launch_trial import check_dependencies,portable_paths
portable_paths(root)
check_dependencies(root/'Apps/MusicLibrary/requirements.txt')
"""
    subprocess.run([str(stage/RUNTIME),'-I','-c',code,str(stage)],cwd=stage,check=True,timeout=60)
    for folder in (stage/'Engine',stage/'AudioStudioMusicLibrary/Engine'):
        for name in ('ffmpeg.exe','ffprobe.exe'):
            subprocess.run([str(folder/name),'-version'],cwd=folder,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,check=True,timeout=30)
    subprocess.run([str(stage/'Engine/yt-dlp.exe'),'--ignore-config','--version'],cwd=stage/'Engine',check=True,timeout=30)
    assert not (stage/TRIAL/'music_library/catalog.sqlite').exists()

def main():
    if os.name!='nt':raise RuntimeError('Esegui questo script sul PC Windows preparato.')
    print('AudioStudio 1.0 — assemblaggio locale. Chiudi tutte le applicazioni AudioStudio prima di proseguire.')
    if not confirm('Hai chiuso Home, Player, Video Studio e Music Library?'):return 1
    prep=Path(sys.executable).resolve().parents[3]
    if Path(sys.executable).resolve()!=(prep/RUNTIME).resolve():raise ValueError('Runtime non corrispondente alla preparazione Music Library.')
    portable=prep/'AudioStudioMusicLibrary'
    for name in ('portable.flag','AudioStudioMusicLibrary.exe','Engine/ffmpeg.exe','Engine/ffprobe.exe'):
        check_file(portable/name)
    for filename in REQUIRED:check_file(HERE/filename)
    for name in NAMES:check_file(BASE/(name+'.exe'))
    previous=BASE/'Launcher'
    if HERE==previous or not previous.is_dir():previous=HERE
    data=previous/'DATA'
    check_file(data/'home.json')
    config=load(data/'home.json')
    player_cfg=read_json(data/'player-launch.json')
    library=select_path('Cartella sorgente Music Library collaudata',path_in(config.get('library_source')),verify_library)
    player=select_path('Cartella sorgente AudioStudio Player collaudata',path_in(config.get('player_source') or player_cfg.get('source')),verify_source)
    video_cfg=next((x.get('path') for x in config['apps'] if x['id']=='video'),None)
    video=select_path('Percorso del VideoStudio.exe originale',path_in(video_cfg),verify_video)
    conv=read_json(data/'converter-settings.json')
    down=read_json(data/'downloader-settings.json')
    folders=[path_in(conv.get('engine')),path_in(down.get('ffmpeg')),BASE/'Engine',previous/'Engine',HERE/'Engine',portable/'Engine',video.parent/'Engine',video.parent]
    engine=next((p for p in folders if p and (p/'ffmpeg.exe').is_file() and (p/'ffprobe.exe').is_file()),portable/'Engine')
    from downloader_host import locate_downloader
    downloader=select_path('Percorso del file yt-dlp.exe',path_in(locate_downloader([path_in(down.get('downloader')),*folders,BASE])),verify_downloader)
    default=BASE.parent/'AudioStudio-1.0'
    dest_text=input('Cartella NUOVA di destinazione [Invio = '+str(default)+']: ').strip().strip('"')
    dest=Path(dest_text).resolve() if dest_text else default.resolve()
    if dest.exists():raise ValueError('La cartella di destinazione esiste già. Scegline una nuova.')
    if not dest.parent.is_dir():raise ValueError('La cartella superiore della destinazione non esiste.')
    if any(dest.is_relative_to(p) for p in (BASE,prep,library,player,video.parent)):
        raise ValueError('Scegli una cartella di destinazione esterna alle cartelle di origine.')
    print('\nOrigine Launcher:',HERE,'\nRuntime:',prep,'\nSorgente Library:',library,'\nSorgente Player:',player,'\nCartella Video Studio (copiata integralmente):',video.parent,'\nFFmpeg:',engine,'\nyt-dlp:',downloader,'\nDestinazione:',dest)
    print('Music Library parte vuota. Nessun brano viene copiato. La versione precedente resta intatta.')
    if not confirm('Procedere con la copia locale?'):return 1
    with tempfile.TemporaryDirectory(prefix='.AudioStudio-1.0-',dir=dest.parent) as tmp:
        stage=Path(tmp)/'payload';stage.mkdir()
        print('1/6 Copia Launcher e avvii...',flush=True)
        check_directory_copy(HERE,stage/'Launcher')
        if previous!=HERE:
            for name in ('DATA','PlayerDeps'):
                if (previous/name).is_dir():
                    target=stage/'Launcher'/name
                    if target.exists():raise ValueError('Il nuovo Launcher non deve contenere '+name+'; usa la copia sorgente originale.')
                    check_directory_copy(previous/name,target)
        for name in NAMES:copy_file(BASE/(name+'.exe'),stage/(name+'.exe'))
        for mode in ('Player','Video Studio'):
            name='AudioStudio '+mode
            (stage/('Registra '+name+'.cmd')).write_text(f'@echo off\nstart "" "%~dp0{name}.exe" --register\n',encoding='ascii')
        print('2/6 Copia runtime Python/Qt...',flush=True)
        check_directory_copy(prep/'.portable-build/python',stage/'.portable-build/python')
        print('3/6 Copia motori Library e sorgenti...',flush=True)
        for name in ('portable.flag','AudioStudioMusicLibrary.exe'):
            copy_file(portable/name,stage/'AudioStudioMusicLibrary'/name)
        check_directory_copy(portable/'Engine',stage/'AudioStudioMusicLibrary/Engine')
        for p in portable.iterdir():
            if p.is_file() and p.name.lower().startswith(('license','copying','notice')):
                copy_file(p,stage/'AudioStudioMusicLibrary'/p.name)
        copy_library_source(library,stage/'Apps/MusicLibrary')
        for name in SOURCES:copy_file(player/(name+'.py'),stage/'Apps/Player'/(name+'.py'))
        for name in ('app_icon.svg','Jost.ttf'):
            if (player/name).is_file():copy_file(player/name,stage/'Apps/Player'/name)
        if (player/'icons').is_dir():check_directory_copy(player/'icons',stage/'Apps/Player/icons')
        for p in player.iterdir():
            if p.is_file() and p.name.lower().startswith(('license','copying','notice')):
                copy_file(p,stage/'Apps/Player'/p.name)
        print('4/6 Copia Video Studio e motori condivisi...',flush=True)
        check_directory_copy(video.parent,stage/'Apps/VideoStudio')
        copy_ffmpeg(engine,stage/'Engine')
        copy_file(downloader,stage/'Engine/yt-dlp.exe')
        deno=next((x for x in (downloader.parent/'deno.exe',BASE/'Engine/deno.exe',Path(shutil.which('deno') or 'deno.exe')) if x.is_file()),None)
        if deno:copy_file(deno,stage/'Engine/deno.exe')
        print('5/6 Impostazioni portabili e Library vuota...',flush=True)
        stage_settings(stage,config,video)
        copy_file(HERE/'LEGGIMI-1.0.txt',stage/'LEGGIMI-1.0.txt')
        (stage/'VERSION.txt').write_text('AudioStudio 1.0 Portable\n',encoding='utf-8')
        print('6/6 Verifica runtime e motori dalla nuova cartella...',flush=True)
        check_package(stage)
        # Recheck destination: no overwrite of a previous installation.
        if dest.exists():raise ValueError('Destinazione comparsa durante la copia; nessun file sovrascritto.')
        stage.rename(dest)
    print('\nAudioStudio 1.0 creato in:',dest,flush=True)
    print('Apri AudioStudio.exe. La Music Library e nuova e vuota.')
    return 0

if __name__=='__main__':
    try:sys.exit(main())
    except Exception as exc:print('\nERRORE:',exc,flush=True);sys.exit(1)
