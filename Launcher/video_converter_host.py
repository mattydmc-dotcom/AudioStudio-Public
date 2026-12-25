"""AudioStudio Video Converter — Carbon / Soft Olive.

Reuses Audio Converter's portable engine lookup, duration/size formatting and
queue architecture. Conversion happens locally and never overwrites originals.
"""
from pathlib import Path
from dataclasses import dataclass
import json
import math
import os
import queue
import shutil
import subprocess
import tempfile
import threading
import time

from portable_paths import stored
from converter_host import engine_pair, duration_text, size_text, NO_WINDOW

INPUT_EXT={'.mp4','.mkv','.mov','.webm','.avi','.m4v','.mpeg','.mpg','.wmv','.ts','.mts','.m2ts','.flv','.3gp'}
RESOLUTIONS={'480p (SD)':(854,480),'720p (HD)':(1280,720),'1080p (Full HD)':(1920,1080)}
QUALITY={'480p (SD)':{'Alta qualità':2000,'Bilanciata':1200,'Dimensione minima':650},
         '720p (HD)':{'Alta qualità':4000,'Bilanciata':2500,'Dimensione minima':1250},
         '1080p (Full HD)':{'Alta qualità':6000,'Bilanciata':4000,'Dimensione minima':2500}}
AUDIO={'AAC · 128 kbps':128,'AAC · 160 kbps':160,'AAC · 192 kbps':192,'AAC · 320 kbps':320,'Senza audio':0}
FPS={'Originale':None,'25 fps':25,'30 fps':30,'50 fps':50,'60 fps':60}
ENCODERS=('h264_qsv','h264_nvenc','h264_amf','libx264')

@dataclass(frozen=True)
class VideoInfo:
    index:int
    width:int
    height:int
    duration:float|None
    audio_count:int
    sar:float=1.
    rotation:int=0

class Cancelled(RuntimeError):pass

def positive(raw):
    try:
        n=float(raw)
        return n if math.isfinite(n) and n>0 else None
    except (TypeError,ValueError):return None

def probe_video(path,ffprobe):
    if not ffprobe:raise ValueError('Motore FFprobe non disponibile.')
    r=subprocess.run([str(ffprobe),'-v','error','-show_streams','-show_format','-of','json',str(path)],capture_output=True,creationflags=NO_WINDOW,timeout=30)
    if r.returncode:raise ValueError('Video non leggibile.')
    data=json.loads(r.stdout);streams=data.get('streams',[])
    v=next((s for s in streams if s.get('codec_type')=='video' and not s.get('disposition',{}).get('attached_pic') and positive(s.get('width')) and positive(s.get('height'))),None)
    if not v:raise ValueError('Nessuna traccia video valida.')
    rotation=v.get('tags',{}).get('rotate',0)
    for side in v.get('side_data_list',[]):
        if 'rotation' in side:rotation=side['rotation'];break
    try:rotation=round(float(rotation)/90)*90%360
    except (TypeError,ValueError):rotation=0
    try:
        a,b=v.get('sample_aspect_ratio','1:1').split(':');sar=float(a)/float(b)
        if not math.isfinite(sar) or sar<=0:sar=1.
    except (ValueError,TypeError,ZeroDivisionError):sar=1.
    duration=positive(data.get('format',{}).get('duration')) or positive(v.get('duration'))
    return VideoInfo(int(v['index']),int(v['width']),int(v['height']),duration,
                     sum(s.get('codec_type')=='audio' for s in streams),sar,rotation)

def dimensions(info,resolution):
    # Display dimensions, accounting for anamorphic pixels and autorotation.
    w,h=info.width*info.sar,info.height
    if info.rotation in (90,270):w,h=h,w
    bw,bh=RESOLUTIONS[resolution]
    if h>w:bw,bh=bh,bw
    scale=min(1.,bw/w,bh/h)
    return max(2,int(w*scale)//2*2),max(2,int(h*scale)//2*2)

def estimated_bytes(info,resolution,quality,audio):
    if not info or not info.duration:return None
    rate=QUALITY[resolution][quality]+AUDIO[audio]*info.audio_count
    return round(info.duration*rate*1000/8*1.01)

def expand_video_inputs(items):
    seen=set()
    for item in items:
        p=Path(item)
        if p.is_symlink():continue
        for f in p.rglob('*') if p.is_dir() else [p]:
            try:
                if f.is_symlink() or not f.is_file() or f.suffix.lower() not in INPUT_EXT:continue
                f=f.resolve();k=os.path.normcase(str(f))
                if k not in seen:seen.add(k);yield f
            except OSError:continue

def available_encoders(ffmpeg,mode):
    if mode=='CPU (compatibile)':return ['libx264']
    try:
        r=subprocess.run([str(ffmpeg),'-hide_banner','-encoders'],capture_output=True,creationflags=NO_WINDOW,timeout=15)
        names={line.split()[1] for line in r.stdout.decode(errors='replace').splitlines() if line.strip().startswith('V') and len(line.split())>=2}
        return [e for e in ENCODERS if e in names] or ['libx264']
    except (OSError,subprocess.TimeoutExpired):return ['libx264']

def command(ffmpeg,source,temp,info,resolution,quality,fps,audio,encoder):
    w,h=dimensions(info,resolution);rate=QUALITY[resolution][quality]
    vf=f'scale={w}:{h}:flags=lanczos,setsar=1'
    if FPS[fps]:vf+=f',fps={FPS[fps]}'
    cmd=[str(ffmpeg),'-hide_banner','-nostdin','-v','error','-progress','pipe:1','-nostats',
         '-i',str(source),'-map',f'0:{info.index}','-vf',vf,'-c:v',encoder,'-pix_fmt','yuv420p',
         '-b:v',f'{rate}k','-maxrate',f'{round(rate*1.5)}k','-bufsize',f'{rate*2}k']
    if encoder=='libx264':cmd+=['-preset','fast']
    elif encoder=='h264_nvenc':cmd+=['-preset','p4']
    if AUDIO[audio]:cmd+=['-map','0:a?','-c:a','aac','-b:a',f'{AUDIO[audio]}k']
    else:cmd+=['-an']
    cmd+=['-map_metadata','0','-metadata:s:v:0','rotate=0','-movflags','+faststart',str(temp)]
    return cmd

def run_encoder(cmd,log_path,info,stop,progress):
    if stop.is_set():raise Cancelled('Conversione interrotta.')
    with log_path.open('w+b') as err:
        proc=subprocess.Popen(cmd,stdout=subprocess.PIPE,stderr=err,text=True,encoding='utf-8',errors='replace',creationflags=NO_WINDOW)
        messages=queue.Queue()
        def read():
            try:
                for line in proc.stdout:messages.put(line.strip())
            finally:messages.put(None)
        reader=threading.Thread(target=read,daemon=True);reader.start()
        last=0.
        try:
            finished=False
            while not finished or proc.poll() is None:
                if stop.is_set():raise Cancelled('Conversione interrotta.')
                try:line=messages.get(timeout=.15)
                except queue.Empty:continue
                if line is None:finished=True;continue
                k,_,v=line.partition('=')
                if k=='out_time_us' and info.duration:
                    value=positive(v)
                    if value:
                        seconds=value/1e6
                        if seconds>=last:
                            last=seconds;progress(min(.98,seconds/info.duration))
            rc=proc.wait()
        finally:
            if proc.poll() is None:
                proc.terminate()
                try:proc.wait(timeout=3)
                except subprocess.TimeoutExpired:proc.kill();proc.wait()
            reader.join(timeout=2);proc.stdout.close()
        if rc:
            err.seek(0,os.SEEK_END);err.seek(max(0,err.tell()-3000));raise RuntimeError(err.read().decode(errors='replace').strip() or f'FFmpeg: codice {rc}')

def safe_publish(temp,out,stem,stop):
    for i in range(100000):
        if stop.is_set():raise Cancelled('Conversione interrotta.')
        dest=out/(stem+(f'_{i}' if i else '')+'.mp4')
        try:os.link(temp,dest);return dest
        except FileExistsError:continue
        except OSError:
            # FAT/exFAT or another filesystem without hard links: exclusive copy.
            try:f=dest.open('xb')
            except FileExistsError:continue
            try:
                with f,temp.open('rb') as src:
                    while True:
                        if stop.is_set():raise Cancelled('Conversione interrotta.')
                        chunk=src.read(4*1024*1024)
                        if not chunk:break
                        f.write(chunk)
            except BaseException:dest.unlink(missing_ok=True);raise
            return dest
    raise RuntimeError('Troppi nomi duplicati.')

def convert_video(source,out,resolution,quality,fps,audio,ffmpeg,ffprobe,mode='Automatica',stop=None,progress=lambda _p:None,encoders=None):
    source=Path(source);out=Path(out);stop=stop or threading.Event()
    if not source.is_file() or not out.is_dir():raise ValueError('File o cartella di destinazione non disponibile.')
    info=probe_video(source,ffprobe)
    encoders=available_encoders(ffmpeg,mode) if encoders is None else encoders
    errors=[]
    with tempfile.TemporaryDirectory(prefix='.video-converter-',dir=out) as tmp:
        tmp=Path(tmp);target=tmp/'video.mp4'
        for enc in encoders:
            if stop.is_set():raise Cancelled('Conversione interrotta.')
            target.unlink(missing_ok=True)
            progress(0.)
            try:
                run_encoder(command(ffmpeg,source,target,info,resolution,quality,fps,audio,enc),tmp/'ffmpeg.log',info,stop,progress)
                if not target.is_file() or not target.stat().st_size:raise RuntimeError('File di uscita vuoto.')
                check=probe_video(target,ffprobe)
                if (check.width,check.height)!=dimensions(info,resolution):raise RuntimeError('Risoluzione non corrispondente.')
                if AUDIO[audio] and check.audio_count!=info.audio_count:raise RuntimeError('Tracce audio incomplete.')
                if info.duration and check.duration and abs(info.duration-check.duration)>max(2,info.duration*.02):raise RuntimeError('Durata di uscita non corrispondente.')
            except Cancelled:raise
            except (RuntimeError,ValueError,OSError) as exc:errors.append(f'{enc}: {exc}');continue
            dest=safe_publish(target,out,source.stem+'_'+str(resolution.split('p')[0])+'p',stop)
            progress(1.)
            return dest,enc
    raise RuntimeError('Nessuna codifica completata. '+' | '.join(errors)[-2000:])


def mount(host,on_home,light,on_theme,*,engine_folders=(),data_dir=None,standalone=False):
    from PySide6.QtCore import Qt,QTimer,QSize,QByteArray,QPoint
    from PySide6.QtGui import QIcon,QPixmap,QPainter,QColor
    from PySide6.QtSvg import QSvgRenderer
    from PySide6.QtWidgets import (QScrollArea,QWidget,QVBoxLayout,QHBoxLayout,QGridLayout,QLabel,QPushButton,QFrame,QTableWidget,QTableWidgetItem,QHeaderView,QComboBox,QLineEdit,QCheckBox,QFileDialog,QMessageBox,QProgressBar,QMenu,QAbstractItemView)
    icons={'logo':'M3 10v4M7 6v12M11 2v20M15 5v14M19 9v6','home':'M3 10l9-7 9 7M5 9v12h14V9M9 21v-7h6v7','folder':'M3 5h7l3 3h8v12H3z','plus':'M12 4v16M4 12h16','remove':'M6 6l12 12M18 6L6 18','trash':'M4 6h16M9 6V3h6v3M6 6l1 15h10l1-15M10 10v7m4-7v7','convert':'M20 7a8 8 0 0 0-14-2L3 8m0-5v5h5M4 17a8 8 0 0 0 14 2l3-3m0 5v-5h-5','sun':'M12 2v3m0 14v3M2 12h3m14 0h3M5 5l2 2m10 10 2 2M5 19l2-2M17 7l2-2M16 12a4 4 0 1 1-8 0 4 4 0 0 1 8 0','moon':'M21 14A9 9 0 0 1 10 3a9 9 0 1 0 11 11z','settings':'M9.5 3l-.7 2.4-2 .9-2.2-1.1L2 9l2 1.6v2.8L2 15l2.6 3.8 2.2-1.1 2 .9.7 2.4h5l.7-2.4 2-.9 2.2 1.1L22 15l-2-1.6v-2.8L22 9l-2.6-3.8-2.2 1.1-2-.9-.7-2.4z M15 12a3 3 0 1 1-6 0 3 3 0 0 1 6 0','file':'M5 3h9l5 5v13H5zM14 3v6h5M8 14v3m3-5v7m3-6v4','info':'M12 2a10 10 0 1 0 0 20 10 10 0 0 0 0-20M12 11v6m0-10v.1'}
    class Page(QWidget):
        def __init__(self):
            super().__init__(host);self.setObjectName('converterPage');self.setAcceptDrops(True)
            self.light=light;self.rows={};self.info={};self.events=queue.Queue();self.probe_jobs=queue.Queue();self.stop=threading.Event()
            self.running=False;self.worker=None;self.probe_thread=None;self.first_engine=tuple(engine_folders)
            self.data=Path(data_dir or Path(__file__).parent/'DATA');self.prefs=self.data/'video-converter-settings.json'
            self.custom_engine=None
            try:
                obj=json.loads(self.prefs.read_text(encoding='utf-8')); self.custom_engine=obj.get('engine')
            except (OSError,ValueError,AttributeError):pass
            self.ffmpeg,self.ffprobe=engine_pair([self.custom_engine,*self.first_engine])
            self.output=None;self.buttons=[];self.icon_buttons=[]
            outer=QVBoxLayout(self);outer.setContentsMargins(0,0,0,0);outer.setSpacing(0)
            header=QFrame();header.setObjectName('converterHeader');h=QHBoxLayout(header);h.setContentsMargins(20,8,20,8);h.setSpacing(12)
            self.logo=QLabel();self.logo.setFixedSize(26,30);h.addWidget(self.logo)
            h.addWidget(self.separator());brand=QLabel('AudioStudio');brand.setObjectName('converterBrand');h.addWidget(brand)
            h.addWidget(self.separator());appname=QLabel('Video Converter');appname.setObjectName('converterName');h.addWidget(appname)
            if not standalone:
                h.addWidget(self.separator());h.addWidget(self.button('', 'home',on_home,tooltip='Torna alla Home'))
            h.addStretch();self.theme=self.button('','sun',on_theme,tooltip='Cambia tema');h.addWidget(self.theme);self.settings=self.button('','settings',self.settings_menu,tooltip='Impostazioni');h.addWidget(self.settings);outer.addWidget(header)
            body=QWidget();v=QVBoxLayout(body);v.setContentsMargins(20,16,20,16);v.setSpacing(12)
            title=QLabel('Conversione video');title.setObjectName('converterTitle');v.addWidget(title)
            addrow=QHBoxLayout();self.add_file=self.button('Aggiungi file','plus',self.add_files);self.add_file.setObjectName('converterOutline');addrow.addWidget(self.add_file)
            self.add_dir=self.button('Aggiungi cartella','folder',self.add_folder);addrow.addWidget(self.add_dir);addrow.addStretch();v.addLayout(addrow)
            columns=QHBoxLayout();columns.setSpacing(12)
            left=QFrame();left.setObjectName('converterPanel');l=QVBoxLayout(left);l.setContentsMargins(12,10,12,10);l.setSpacing(8)
            row=QHBoxLayout();self.count=QLabel('0 file');self.count.setObjectName('converterSection');row.addWidget(self.count);row.addStretch()
            self.remove=self.button('Rimuovi selezione','remove',self.remove_rows);self.clear=self.button('Svuota','trash',self.clear_rows);row.addWidget(self.remove);row.addWidget(self.clear);l.addLayout(row)
            self.table=QTableWidget(0,8);self.table.setObjectName('converterTable');self.table.setHorizontalHeaderLabels(['☑','File','Formato','Risoluzione','Durata','Dimensione','Stima output','Stato'])
            self.table.verticalHeader().hide();self.table.verticalHeader().setDefaultSectionSize(38);self.table.setAlternatingRowColors(True)
            self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows);self.table.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection);self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
            hdr=self.table.horizontalHeader();hdr.setSectionResizeMode(0,QHeaderView.ResizeMode.Fixed);hdr.resizeSection(0,32);hdr.setSectionResizeMode(1,QHeaderView.ResizeMode.Stretch)
            for i,width in ((2,66),(3,112),(4,72),(5,91),(6,104),(7,115)):
                hdr.setSectionResizeMode(i,QHeaderView.ResizeMode.Fixed);hdr.resizeSection(i,width)
            self.table.horizontalHeaderItem(0).setToolTip("Seleziona o deseleziona tutti");hdr.sectionClicked.connect(self.toggle_all)
            self.table.itemChanged.connect(self.refresh);self.table.itemSelectionChanged.connect(self.refresh)
            self.table.setAcceptDrops(False);self.table.viewport().setAcceptDrops(False)
            l.addWidget(self.table,1);self.hint=QLabel('Trascina file o cartelle qui');self.hint.setObjectName('converterMuted');self.hint.setAlignment(Qt.AlignmentFlag.AlignCenter);l.addWidget(self.hint)
            columns.addWidget(left,7)
            right=QFrame();right.setObjectName('converterPanel');right.setMinimumWidth(326);right.setMaximumWidth(375);r=QVBoxLayout(right);r.setContentsMargins(16,12,16,16);r.setSpacing(13)
            section=QLabel('Impostazioni output');section.setObjectName('converterSection');r.addWidget(section)
            grid=QGridLayout();grid.setVerticalSpacing(10);grid.setHorizontalSpacing(8);grid.setColumnStretch(1,1)
            self.fmt=QComboBox();self.fmt.addItem('MP4 (H.264)')
            self.resolution=QComboBox();self.resolution.addItems(list(RESOLUTIONS));self.resolution.setCurrentText('720p (HD)')
            self.quality=QComboBox();self.quality.addItems(list(QUALITY['720p (HD)']));self.quality.setCurrentText('Bilanciata')
            self.fps=QComboBox();self.fps.addItems(list(FPS))
            self.encoder=QComboBox();self.encoder.addItems(['Automatica','CPU (compatibile)'])
            self.audio=QComboBox();self.audio.addItems(list(AUDIO));self.audio.setCurrentText('AAC · 160 kbps')
            for n,(label,control) in enumerate([(QLabel('Formato'),self.fmt),(QLabel('Risoluzione'),self.resolution),(QLabel('Qualità'),self.quality),(QLabel('Frame rate'),self.fps),(QLabel('Codifica'),self.encoder),(QLabel('Audio'),self.audio)]):
                grid.addWidget(label,n,0);grid.addWidget(control,n,1)
            r.addLayout(grid);rule=QFrame();rule.setObjectName('converterRule');rule.setFixedHeight(1);r.addWidget(rule)
            dest=QHBoxLayout();dest.addWidget(QLabel('Destinazione'));self.destination=QLineEdit('Cartella originale');self.destination.setReadOnly(True);dest.addWidget(self.destination,1)
            self.choose_dest=self.button('','folder',self.choose_destination,tooltip='Scegli cartella di destinazione');dest.addWidget(self.choose_dest);r.addLayout(dest)
            self.original=QPushButton('Usa cartella originale');self.original.clicked.connect(self.reset_destination);r.addWidget(self.original)
            for label in ('Evita sovrascritture','Conserva proporzioni originali','Non aumentare la risoluzione'):
                box=QCheckBox(label);box.setChecked(True);box.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents);box.setFocusPolicy(Qt.FocusPolicy.NoFocus);box.toggled.connect(lambda checked,b=box: b.setChecked(True) if not checked else None);r.addWidget(box)
            rule=QFrame();rule.setObjectName('converterRule');rule.setFixedHeight(1);r.addWidget(rule)
            summary=QGridLayout();summary.setHorizontalSpacing(8);summary.setVerticalSpacing(9)
            self.original_size=QLabel('—');self.original_size.setAlignment(Qt.AlignRight)
            self.estimated_size=QLabel('—');self.estimated_size.setAlignment(Qt.AlignRight);self.estimated_size.setObjectName('converterEstimate')
            self.savings=QLabel('—');self.savings.setAlignment(Qt.AlignRight);self.savings.setObjectName('converterEstimate')
            summary.addWidget(QLabel('Dimensione originale'),0,0);summary.addWidget(self.original_size,0,1)
            summary.addWidget(QLabel('Stima dopo conversione'),1,0);summary.addWidget(self.estimated_size,1,1)
            self.ratio=QProgressBar();self.ratio.setRange(0,100);self.ratio.setTextVisible(False);self.ratio.setFixedHeight(5);self.ratio.setValue(0);summary.addWidget(self.ratio,2,0,1,2)
            summary.addWidget(QLabel('Spazio risparmiato'),3,0);summary.addWidget(self.savings,3,1);r.addLayout(summary)
            self.estimate_note=QLabel('La dimensione finale dipende dal contenuto.');self.estimate_note.setObjectName('converterMuted');self.estimate_note.setWordWrap(True);r.addWidget(self.estimate_note)
            r.addStretch()
            scroll=QScrollArea();scroll.setWidgetResizable(True);scroll.setFrameShape(QFrame.Shape.NoFrame);scroll.setWidget(right);scroll.setMinimumWidth(341);scroll.setMaximumWidth(390);columns.addWidget(scroll,3)
            v.addLayout(columns,1);outer.addWidget(body,1)
            footer=QFrame();footer.setObjectName('converterFooter');f=QHBoxLayout(footer);f.setContentsMargins(20,10,20,10);f.setSpacing(12)
            self.status=QLabel('Pronto per la conversione');self.status.setObjectName('converterMuted');self.status.setWordWrap(True);f.addWidget(self.status,1)
            self.progress=QProgressBar();self.progress.setFixedWidth(150);self.progress.setFormat('%p%');self.progress.hide();f.addWidget(self.progress)
            self.cancel=QPushButton('Interrompi coda');self.cancel.clicked.connect(self.request_stop);self.cancel.hide();f.addWidget(self.cancel)
            self.start=self.button('Converti 0 file','convert',self.start_conversion);self.start.setObjectName('converterPrimary');f.addWidget(self.start);outer.addWidget(footer)
            self.mutable=[self.add_file,self.add_dir,self.remove,self.clear,self.fmt,self.resolution,self.quality,self.fps,self.encoder,self.audio,self.choose_dest,self.original]
            
            for control in (self.resolution,self.quality,self.audio):control.currentTextChanged.connect(self.refresh)
            self.timer=QTimer(self);self.timer.timeout.connect(self.poll);self.timer.start(100)
            self.set_video_converter_theme(light);self.refresh()
        def separator(self):
            s=QFrame();s.setObjectName('converterRule');s.setFixedSize(1,24);return s
        def icon(self,key,color,size=19):
            svg=f'<svg xmlns="http://www.w3.org/2000/svg" width="{size}" height="{size}" viewBox="0 0 24 24"><path d="{icons[key]}" stroke="{color}" stroke-width="1.7" fill="none" stroke-linecap="round" stroke-linejoin="round"/></svg>'
            pix=QPixmap(size,size);pix.fill(Qt.GlobalColor.transparent)
            renderer=QSvgRenderer(QByteArray(svg.encode()));p=QPainter(pix);renderer.render(p);p.end();return pix
        def button(self,label,key,command,tooltip=''):
            b=QPushButton(label);b.setMinimumHeight(32);b.setIconSize(QSize(18,18));b.clicked.connect(command);b.setToolTip(tooltip or label)
            if not label:b.setFixedWidth(34)
            self.icon_buttons.append((b,key));return b
        def set_video_converter_theme(self,light):
            self.light=light
            c=dict(bg='#F1F3F4',surface='#FFFFFF',line='#CCD4D8',text='#27343B',muted='#576B72',accent='#64752F',on='#FFFFFF',selected='#E4EBCF',alt='#F7F9FA') if light else dict(bg='#15181C',surface='#202429',line='#343B44',text='#E8EBEE',muted='#A0A9B2',accent='#BECA91',on='#202719',selected='#353D2A',alt='#1B2025')
            self.setStyleSheet(f"""
            QWidget{{background:{c['bg']};color:{c['text']};font-size:13px;}}
            QFrame#converterHeader{{border-bottom:1px solid {c['line']};}}
            QFrame#converterFooter{{border-top:1px solid {c['line']};}}
            QLabel#converterBrand{{font-size:18px;font-weight:500;}} QLabel#converterName{{font-size:14px;color:{c['muted']};}}
            QLabel#converterTitle{{font-size:23px;font-weight:500;}}
            QLabel#converterSection{{font-size:16px;font-weight:500;}}
            QLabel#converterMuted{{color:{c['muted']};}}
            QLabel#converterEstimate{{color:{c['accent']};font-size:17px;font-weight:500;}}
            QFrame#converterPanel{{background:{c['surface']};border:1px solid {c['line']};border-radius:8px;}}
            QFrame#converterPanel QLabel,QFrame#converterPanel QCheckBox{{background:transparent;}}
            QFrame#converterRule{{background:{c['line']};border:0;}}
            QPushButton{{background:{c['surface']};color:{c['text']};border:1px solid {c['line']};border-radius:5px;padding:5px 10px;}}
            QPushButton:hover{{background:{c['selected']};border-color:{c['accent']};}}
            QPushButton#converterOutline{{border-color:{c['accent']};}}
            QPushButton#converterPrimary{{background:{c['accent']};color:{c['on']};font-weight:600;padding:7px 18px;}}
            QPushButton#converterPrimary:hover{{border:1px solid {c['text']};}}
            QPushButton:disabled,QPushButton#converterPrimary:disabled{{color:{c['muted']};background:{c['surface']};border-color:{c['line']};}}
            QComboBox,QLineEdit{{background:{c['bg']};padding:5px 7px;border:1px solid {c['line']};border-radius:4px;min-height:20px;}}
            QComboBox QAbstractItemView,QMenu{{background:{c['surface']};color:{c['text']};selection-background-color:{c['selected']};selection-color:{c['text']};border:1px solid {c['line']};}}
            QTableWidget#converterTable{{background:{c['surface']};alternate-background-color:{c['alt']};border:0;gridline-color:{c['line']};selection-background-color:{c['selected']};selection-color:{c['text']};}}
            QHeaderView::section{{background:{c['surface']};color:{c['muted']};border:0;border-bottom:1px solid {c['line']};padding:6px;}}
            QTableWidget::item{{padding:3px;}}
            QProgressBar{{border:1px solid {c['line']};border-radius:4px;text-align:center;}}
            QProgressBar::chunk{{background:{c['accent']};}}
            """)
            for button,key in self.icon_buttons:
                color=c['on'] if button is self.start and button.isEnabled() else c['accent'] if key in ('home','plus') else c['text']
                button.setIcon(QIcon(self.icon(key,color)))
            self.logo.setPixmap(self.icon('logo',c['accent'],25));self.theme.setIcon(QIcon(self.icon('moon' if light else 'sun',c['text'])))
        def settings_menu(self):
            menu=QMenu(self);menu.addAction('Collega motore FFmpeg…',self.select_engine)
            menu.addAction('Informazioni',lambda:QMessageBox.information(self,'Video Converter','Motore FFmpeg locale:\n'+str(self.ffmpeg or 'Non configurato')+'\n\nMP4 H.264. La modalità Automatica prova la codifica hardware disponibile e ripiega sulla CPU. I file originali non vengono mai modificati.'))
            menu.exec(self.settings.mapToGlobal(QPoint(self.settings.width()-menu.sizeHint().width(),self.settings.height())))
        def select_engine(self):
            if self.running:return
            path,_=QFileDialog.getOpenFileName(self,'Seleziona ffmpeg.exe',str(Path(self.ffmpeg).parent) if self.ffmpeg else '', 'FFmpeg (ffmpeg.exe ffmpeg);;Eseguibili (*.exe)')
            if not path:return
            path=Path(path).resolve()
            if path.name.lower() not in ('ffmpeg.exe','ffmpeg'):
                QMessageBox.warning(self,'Video Converter','Seleziona ffmpeg.exe.');return
            self.custom_engine=str(path.parent);self.ffmpeg,self.ffprobe=engine_pair([self.custom_engine])
            if not self.ffmpeg:return
            try:
                self.data.mkdir(parents=True,exist_ok=True)
                tmp=self.prefs.with_suffix('.tmp');tmp.write_text(json.dumps({'engine':stored(self.custom_engine)},ensure_ascii=False),encoding='utf-8');os.replace(tmp,self.prefs)
            except OSError as exc:QMessageBox.warning(self,'Video Converter',str(exc))
            self.status.setText('Motore FFmpeg collegato.')
            for key,p in self.rows.items():self.probe_jobs.put((key,p,self.ffprobe))
            self.start_probes()
        def add_files(self):
            files,_=QFileDialog.getOpenFileNames(self,'Aggiungi file video','','File video ('+' '.join('*'+e for e in sorted(INPUT_EXT))+');;Tutti i file (*)')
            if files:self.add_paths(files)
        def add_folder(self):
            folder=QFileDialog.getExistingDirectory(self,'Aggiungi cartella')
            if folder:self.add_paths([folder])
        def dragEnterEvent(self,e):
            if not self.running and e.mimeData().hasUrls() and any(u.isLocalFile() for u in e.mimeData().urls()):e.acceptProposedAction()
        def dropEvent(self,e):
            if not self.running and e.mimeData().hasUrls():
                self.add_paths([u.toLocalFile() for u in e.mimeData().urls() if u.isLocalFile()]);e.acceptProposedAction()
        def add_paths(self,paths):
            if self.running:return
            self.table.blockSignals(True)
            try:
                for p in expand_video_inputs(paths):
                    key=os.path.normcase(str(p))
                    if key in self.rows:continue
                    try:size=p.stat().st_size
                    except OSError:continue
                    index=self.table.rowCount();self.table.insertRow(index)
                    check=QTableWidgetItem();check.setFlags(Qt.ItemFlag.ItemIsEnabled|Qt.ItemFlag.ItemIsUserCheckable|Qt.ItemFlag.ItemIsSelectable);check.setCheckState(Qt.CheckState.Checked)
                    name=QTableWidgetItem(p.name);name.setToolTip(str(p));name.setData(Qt.ItemDataRole.UserRole,key)
                    items=[check,name,QTableWidgetItem(p.suffix[1:].upper()),QTableWidgetItem('—'),QTableWidgetItem('—'),QTableWidgetItem(size_text(size)),QTableWidgetItem('—'),QTableWidgetItem('In coda')]
                    for i,item in enumerate(items):self.table.setItem(index,i,item)
                    self.rows[key]=p
                    if self.ffprobe:self.probe_jobs.put((key,p,self.ffprobe))
            finally:self.table.blockSignals(False)
            self.start_probes();self.refresh()
        def start_probes(self):
            if self.probe_thread and self.probe_thread.is_alive():return
            def work():
                while True:
                    try:key,p,probe=self.probe_jobs.get_nowait()
                    except queue.Empty:return
                    if p:
                        try:value=probe_video(p,probe);self.events.put(('probe',key,value,None))
                        except Exception as exc:self.events.put(('probe',key,None,str(exc)))
            self.probe_thread=threading.Thread(target=work,daemon=True);self.probe_thread.start()
        def index_for(self,key):
            for i in range(self.table.rowCount()):
                if self.table.item(i,1).data(Qt.ItemDataRole.UserRole)==key:return i
            return -1
        def checked(self):
            return [self.table.item(i,1).data(Qt.ItemDataRole.UserRole) for i in range(self.table.rowCount()) if self.table.item(i,0).checkState()==Qt.CheckState.Checked]
        def toggle_all(self,col):
            if col!=0 or self.running:return
            state=Qt.CheckState.Unchecked if len(self.checked())==self.table.rowCount() else Qt.CheckState.Checked
            self.table.blockSignals(True)
            for i in range(self.table.rowCount()):self.table.item(i,0).setCheckState(state)
            self.table.blockSignals(False);self.refresh()
        def remove_rows(self):
            if self.running:return
            indices=sorted({x.row() for x in self.table.selectedItems()},reverse=True)
            self.table.blockSignals(True)
            for i in indices:
                key=self.table.item(i,1).data(Qt.ItemDataRole.UserRole);self.rows.pop(key,None);self.info.pop(key,None);self.table.removeRow(i)
            self.table.blockSignals(False);self.refresh()
        def clear_rows(self):
            if self.running:return
            self.rows.clear();self.info.clear();self.table.setRowCount(0);self.refresh()
        def refresh(self,*_):
            if not hasattr(self,'start'):return
            keys=set(self.checked());n=self.table.rowCount();m=len(keys)
            self.count.setText(f'{n} file');self.start.setText('Converti '+str(m)+' file')
            self.start.setEnabled(bool(m) and not self.running);self.remove.setEnabled(bool(self.table.selectedItems()) and not self.running);self.clear.setEnabled(bool(n) and not self.running)
            original=estimate=0;known=True
            self.table.blockSignals(True)
            try:
                for i in range(n):
                    key=self.table.item(i,1).data(Qt.ItemDataRole.UserRole)
                    info=self.info.get(key)
                    value=estimated_bytes(info,self.resolution.currentText(),self.quality.currentText(),self.audio.currentText())
                    self.table.item(i,6).setText('~'+size_text(value) if value is not None else '—')
                    if key not in keys:continue
                    try:original+=self.rows[key].stat().st_size
                    except OSError:known=False
                    if value is None:known=False
                    else:estimate+=value
            finally:self.table.blockSignals(False)
            self.original_size.setText(size_text(original) if m else '—')
            self.estimated_size.setText('~'+size_text(estimate) if m and known else '—')
            gain=round((1-estimate/original)*100) if m and known and original else None
            self.savings.setText(('~'+str(gain)+'%' if gain>=0 else 'Nessuno') if gain is not None else '—')
            self.ratio.setValue(max(0,min(100,100-gain)) if gain is not None else 0)
        def choose_destination(self):
            folder=QFileDialog.getExistingDirectory(self,'Cartella di destinazione',str(self.output or ''))
            if folder:self.output=Path(folder);self.destination.setText(str(self.output));self.destination.setToolTip(str(self.output))
        def reset_destination(self):
            self.output=None;self.destination.setText('Cartella originale');self.destination.setToolTip('')
        def start_conversion(self):
            if self.running:return
            if not self.ffmpeg or not self.ffprobe:self.select_engine()
            if not self.ffmpeg or not self.ffprobe:
                QMessageBox.warning(self,'Video Converter','FFmpeg e FFprobe sono necessari nella stessa cartella.');return
            keys=self.checked()
            if not keys:return
            resolution=self.resolution.currentText();quality=self.quality.currentText();fps=self.fps.currentText();audio=self.audio.currentText();mode=self.encoder.currentText()
            where=str(self.output) if self.output else 'Cartella originale di ciascun file'
            if QMessageBox.question(self,'Conferma conversione',f'Convertire {len(keys)} file in MP4 · {resolution} · {quality}?\nDestinazione: {where}\n\nGli originali rimarranno invariati.')!=QMessageBox.StandardButton.Yes:return
            jobs=[(key,self.rows[key],self.output or self.rows[key].parent) for key in keys];engine=self.ffmpeg;probe=self.ffprobe
            self.stop.clear();self.running=True;self.progress.setRange(0,1000);self.progress.setValue(0);self.progress.show();self.cancel.show();self.cancel.setEnabled(True);self.table.setEnabled(False)
            for control in self.mutable:control.setEnabled(False)
            self.refresh()
            for key,_,_ in jobs:self.table.item(self.index_for(key),7).setText('In coda')
            def work():
                ok=bad=0;processed=0
                encoders=available_encoders(engine,mode)
                for key,path,out in jobs:
                    if self.stop.is_set():break
                    self.events.put(('working',key));start=time.monotonic()
                    def report(fraction):
                        elapsed=time.monotonic()-start
                        eta=elapsed*(1-fraction)/fraction if fraction>.01 else None
                        self.events.put(('progress',key,processed,len(jobs),fraction,eta))
                    try:
                        dest,enc=convert_video(path,out,resolution,quality,fps,audio,engine,probe,mode,self.stop,report,encoders)
                        self.events.put(('result',key,True,str(dest)+' · '+enc));ok+=1;encoders=[enc]+[e for e in encoders if e!=enc]
                    except Cancelled:self.events.put(('cancelled',key));break
                    except Exception as exc:self.events.put(('result',key,False,str(exc)));bad+=1
                    processed+=1
                self.events.put(('finished',ok,bad,len(jobs)-processed))
            self.worker=threading.Thread(target=work,daemon=False);self.worker.start()
        def request_stop(self):
            self.stop.set();self.cancel.setEnabled(False);self.status.setText('Interruzione in corso…')
        def poll(self):
            while True:
                try:event=self.events.get_nowait()
                except queue.Empty:break
                kind=event[0]
                if kind=='probe':
                    _,key,value,error=event;i=self.index_for(key)
                    if i>=0:
                        if value:
                            self.info[key]=value
                            w,h=value.width,value.height
                            if value.rotation in (90,270):w,h=h,w
                            self.table.item(i,3).setText(f'{w} × {h}');self.table.item(i,4).setText(duration_text(value.duration))
                        if error:self.table.item(i,3).setToolTip(error);self.table.item(i,3).setText('Non leggibile')
                        self.refresh()
                elif kind=='working':
                    i=self.index_for(event[1])
                    if i>=0:self.table.item(i,7).setText('Conversione…');self.status.setText('Conversione: '+self.table.item(i,1).text())
                elif kind=='progress':
                    _,key,done,total,fraction,eta=event;i=self.index_for(key)
                    if i>=0:
                        self.table.item(i,7).setText(str(round(fraction*100))+'%')
                        self.progress.setValue(round(1000*(done+fraction)/total))
                        self.status.setText('Conversione: '+self.table.item(i,1).text()+(' · Tempo residuo file: ~'+duration_text(eta) if eta is not None and math.isfinite(eta) else ''))
                elif kind=='result':
                    _,key,ok,msg=event;i=self.index_for(key)
                    if i>=0:self.table.item(i,7).setText('Completato' if ok else 'Errore');self.table.item(i,7).setToolTip(msg)
                elif kind=='cancelled':
                    i=self.index_for(event[1])
                    if i>=0:self.table.item(i,7).setText('Interrotto')
                elif kind=='finished':
                    _,ok,bad,left=event;self.running=False;self.cancel.hide();self.table.setEnabled(True)
                    for control in self.mutable:control.setEnabled(True)
                    for i in range(self.table.rowCount()):
                        if self.table.item(i,7).text()=='In coda':self.table.item(i,7).setText('Non elaborato')
                    if not left:self.progress.setValue(1000)
                    self.status.setText(f'Convertiti: {ok}  ·  Errori: {bad}  ·  Non elaborati: {left}');self.refresh()
            if not self.probe_jobs.empty():self.start_probes()
        def close_video_converter(self):
            if self.running:self.request_stop()
    return Page()
