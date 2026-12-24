"""AudioStudio Carbon — Audio Converter.
Conversion core based on the verified converter.py (blob 3ea4a9e9).
Default presets and exclusive output creation remain unchanged.
"""
from pathlib import Path
from portable_paths import absolute,stored
import json
import math
import os
import queue
import shutil
import sqlite3
import subprocess
import tempfile
import threading

FORMATS = {
    'MP3': ('.mp3', 'Bitrate', {'320 kbps':['-c:a','libmp3lame','-b:a','320k'], '256 kbps':['-c:a','libmp3lame','-b:a','256k'], '192 kbps':['-c:a','libmp3lame','-b:a','192k'], '128 kbps':['-c:a','libmp3lame','-b:a','128k']}),
    'WAV': ('.wav', 'Risoluzione', {'24 bit':['-c:a','pcm_s24le'], '16 bit':['-c:a','pcm_s16le'], '32 bit float':['-c:a','pcm_f32le']}),
    'FLAC': ('.flac', 'Qualità', {'Lossless':['-c:a','flac']}),
    'AAC': ('.m4a','Bitrate', {'256 kbps':['-c:a','aac','-b:a','256k'], '192 kbps':['-c:a','aac','-b:a','192k'], '128 kbps':['-c:a','aac','-b:a','128k']}),
    'OPUS': ('.opus','Bitrate', {'192 kbps':['-c:a','libopus','-b:a','192k'], '128 kbps':['-c:a','libopus','-b:a','128k'], '96 kbps':['-c:a','libopus','-b:a','96k']}),
    'OGG Vorbis': ('.ogg','Qualità', {'Q6':['-c:a','libvorbis','-q:a','6']}),
    'AIFF': ('.aiff','Risoluzione', {'24 bit':['-c:a','pcm_s24be']}),
}
FREQUENCIES={'Originale':None,'32 kHz':32000,'44,1 kHz':44100,'48 kHz':48000,'96 kHz':96000}
CHANNELS={'Originali':None,'Mono':1,'Stereo':2}
INPUT_EXT={'.mp3','.wav','.flac','.m4a','.aac','.ogg','.opus','.aiff','.aif','.mp4','.mkv','.mov','.webm','.avi','.wma','.m4v','.alac','.ac3','.aifc'}
NO_WINDOW=getattr(subprocess,'CREATE_NO_WINDOW',0)

def codec_options(fmt,quality,frequency,channels):
    ext,_,choices=FORMATS[fmt]
    args=list(choices[quality])
    if frequency not in frequency_choices(fmt):raise ValueError('Frequenza incompatibile con il formato.')
    rate=FREQUENCIES[frequency]
    ch=CHANNELS[channels]
    if rate:args+=['-ar',str(rate)]
    if ch:args+=['-ac',str(ch)]
    return ext,args

def frequency_choices(fmt):
    if fmt=='OPUS':return ['Originale','48 kHz']
    if fmt in ('MP3','AAC','OGG Vorbis'):return ['Originale','32 kHz','44,1 kHz','48 kHz']
    return list(FREQUENCIES)

def convert(source, output, fmt, quality, frequency, channels, ffmpeg, metadata=True):
    p=Path(source);out=Path(output)
    ext,codec=codec_options(fmt,quality,frequency,channels)
    if not p.is_file() or not out.is_dir():raise ValueError('File o cartella di destinazione non disponibile.')
    # Same transaction and naming policy as the original converter: never overwrite.
    with tempfile.TemporaryDirectory(dir=out) as tmp:
        q=Path(tmp)/('audio'+ext)
        r=subprocess.run([str(ffmpeg),'-nostdin','-v','error','-i',str(p),'-map','0:a:0','-map_metadata','0' if metadata else '-1',*codec,str(q)],capture_output=True,creationflags=NO_WINDOW)
        if r.returncode:raise RuntimeError(r.stderr.decode(errors='replace')[-1000:])
        if not q.is_file() or q.stat().st_size==0:raise RuntimeError('FFmpeg non ha prodotto un file valido.')
        for i in range(100000):
            dest=out/(p.stem+'_converted'+(f'_{i}' if i else '')+ext)
            try:f=dest.open('xb')
            except FileExistsError:continue
            try:
                with f,q.open('rb') as src:shutil.copyfileobj(src,f)
            except Exception:
                dest.unlink(missing_ok=True);raise
            return dest
    raise RuntimeError('Troppi nomi duplicati')

def register(db,source,dest,fmt):
    db=Path(db);db.parent.mkdir(parents=True,exist_ok=True)
    with sqlite3.connect(db) as c:
        c.execute('CREATE TABLE IF NOT EXISTS conversions (id INTEGER PRIMARY KEY, source TEXT, destination TEXT UNIQUE, format TEXT, created TEXT DEFAULT CURRENT_TIMESTAMP)')
        c.execute('INSERT OR IGNORE INTO conversions(source,destination,format) VALUES(?,?,?)',(str(source),str(dest),fmt))

def engine_pair(folders):
    exe='.exe' if os.name=='nt' else ''
    for folder in folders:
        if not folder:continue
        folder=Path(absolute(folder))
        f=folder/('ffmpeg'+exe)
        if f.is_file():
            p=folder/('ffprobe'+exe)
            return str(f.resolve()),str(p.resolve()) if p.is_file() else None
    f=shutil.which('ffmpeg')
    if f:
        p=Path(f).parent/('ffprobe'+exe)
        return f,str(p) if p.is_file() else shutil.which('ffprobe')
    return None,None

def probe_duration(path,ffprobe):
    if not ffprobe:return None
    r=subprocess.run([str(ffprobe),'-v','error','-select_streams','a:0','-show_entries','stream=duration:format=duration','-of','json',str(path)],capture_output=True,creationflags=NO_WINDOW,timeout=15)
    if r.returncode:raise ValueError('File non leggibile.')
    j=json.loads(r.stdout)
    if not j.get('streams'):raise ValueError('Nessuna traccia audio.')
    for raw in (j['streams'][0].get('duration'),j.get('format',{}).get('duration')):
        try:
            n=float(raw)
            if math.isfinite(n) and n>=0:return n
        except (ValueError,TypeError):pass
    return None

def expand_inputs(items):
    seen=set()
    for item in items:
        p=Path(item)
        if p.is_symlink():continue
        paths=p.rglob('*') if p.is_dir() else [p]
        for x in paths:
            try:
                if x.is_symlink() or not x.is_file() or x.suffix.lower() not in INPUT_EXT:continue
                x=x.resolve()
                key=os.path.normcase(str(x))
                if key not in seen:seen.add(key);yield x
            except OSError:continue

def duration_text(value):
    if value is None:return '—'
    n=int(value)
    return f'{n//3600:d}:{n//60%60:02d}:{n%60:02d}' if n>=3600 else f'{n//60:02d}:{n%60:02d}'

def size_text(n):
    if n>=1024**3:return f'{n/1024**3:.1f} GB'.replace('.',',')
    return f'{n/1024**2:.1f} MB'.replace('.',',')

def mount(host,on_home,light,on_theme,*,engine_folders=(),data_dir=None,standalone=False):
    from PySide6.QtCore import Qt,QTimer,QSize,QByteArray,QPoint
    from PySide6.QtGui import QIcon,QPixmap,QPainter,QColor
    from PySide6.QtSvg import QSvgRenderer
    from PySide6.QtWidgets import (QWidget,QVBoxLayout,QHBoxLayout,QGridLayout,QLabel,QPushButton,QFrame,QTableWidget,QTableWidgetItem,QHeaderView,QComboBox,QLineEdit,QCheckBox,QFileDialog,QMessageBox,QProgressBar,QMenu,QAbstractItemView)
    icons={'logo':'M3 10v4M7 6v12M11 2v20M15 5v14M19 9v6','home':'M3 10l9-7 9 7M5 9v12h14V9M9 21v-7h6v7','folder':'M3 5h7l3 3h8v12H3z','plus':'M12 4v16M4 12h16','remove':'M6 6l12 12M18 6L6 18','trash':'M4 6h16M9 6V3h6v3M6 6l1 15h10l1-15M10 10v7m4-7v7','convert':'M20 7a8 8 0 0 0-14-2L3 8m0-5v5h5M4 17a8 8 0 0 0 14 2l3-3m0 5v-5h-5','settings':'M12 2v3m0 14v3M2 12h3m14 0h3M5 5l2 2m10 10 2 2M5 19l2-2M17 7l2-2M16 12a4 4 0 1 1-8 0 4 4 0 0 1 8 0','file':'M5 3h9l5 5v13H5zM14 3v6h5M8 14v3m3-5v7m3-6v4','info':'M12 2a10 10 0 1 0 0 20 10 10 0 0 0 0-20M12 11v6m0-10v.1'}
    class Page(QWidget):
        def __init__(self):
            super().__init__(host);self.setObjectName('converterPage');self.setAcceptDrops(True)
            self.light=light;self.rows={};self.events=queue.Queue();self.probe_jobs=queue.Queue();self.stop=threading.Event()
            self.running=False;self.worker=None;self.probe_thread=None;self.first_engine=tuple(engine_folders)
            self.data=Path(data_dir or Path(__file__).parent/'DATA');self.prefs=self.data/'converter-settings.json'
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
            h.addWidget(self.separator());appname=QLabel('Audio Converter');appname.setObjectName('converterName');h.addWidget(appname)
            if not standalone:
                h.addWidget(self.separator());h.addWidget(self.button('', 'home',on_home,tooltip='Torna alla Home'))
            h.addStretch();self.settings=self.button('','settings',self.settings_menu,tooltip='Impostazioni');h.addWidget(self.settings);outer.addWidget(header)
            body=QWidget();v=QVBoxLayout(body);v.setContentsMargins(20,16,20,16);v.setSpacing(12)
            title=QLabel('Conversione audio');title.setObjectName('converterTitle');v.addWidget(title)
            addrow=QHBoxLayout();self.add_file=self.button('Aggiungi file','plus',self.add_files);self.add_file.setObjectName('converterOutline');addrow.addWidget(self.add_file)
            self.add_dir=self.button('Aggiungi cartella','folder',self.add_folder);addrow.addWidget(self.add_dir);addrow.addStretch();v.addLayout(addrow)
            columns=QHBoxLayout();columns.setSpacing(12)
            left=QFrame();left.setObjectName('converterPanel');l=QVBoxLayout(left);l.setContentsMargins(12,10,12,10);l.setSpacing(8)
            row=QHBoxLayout();self.count=QLabel('0 file');self.count.setObjectName('converterSection');row.addWidget(self.count);row.addStretch()
            self.remove=self.button('Rimuovi selezione','remove',self.remove_rows);self.clear=self.button('Svuota','trash',self.clear_rows);row.addWidget(self.remove);row.addWidget(self.clear);l.addLayout(row)
            self.table=QTableWidget(0,6);self.table.setObjectName('converterTable');self.table.setHorizontalHeaderLabels(['☑','File','Formato','Durata','Dimensione','Stato'])
            self.table.verticalHeader().hide();self.table.verticalHeader().setDefaultSectionSize(38);self.table.setAlternatingRowColors(True)
            self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows);self.table.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection);self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
            hdr=self.table.horizontalHeader();hdr.setSectionResizeMode(0,QHeaderView.ResizeMode.Fixed);hdr.resizeSection(0,32);hdr.setSectionResizeMode(1,QHeaderView.ResizeMode.Stretch)
            for i,width in ((2,70),(3,72),(4,88),(5,112)):
                hdr.setSectionResizeMode(i,QHeaderView.ResizeMode.Fixed);hdr.resizeSection(i,width)
            self.table.horizontalHeaderItem(0).setToolTip("Seleziona o deseleziona tutti");hdr.sectionClicked.connect(self.toggle_all)
            self.table.itemChanged.connect(self.refresh);self.table.itemSelectionChanged.connect(self.refresh)
            self.table.setAcceptDrops(False);self.table.viewport().setAcceptDrops(False)
            l.addWidget(self.table,1);self.hint=QLabel('Trascina file o cartelle qui');self.hint.setObjectName('converterMuted');self.hint.setAlignment(Qt.AlignmentFlag.AlignCenter);l.addWidget(self.hint)
            columns.addWidget(left,7)
            right=QFrame();right.setObjectName('converterPanel');right.setMinimumWidth(290);right.setMaximumWidth(375);r=QVBoxLayout(right);r.setContentsMargins(16,12,16,16);r.setSpacing(13)
            section=QLabel('Impostazioni output');section.setObjectName('converterSection');r.addWidget(section)
            grid=QGridLayout();grid.setVerticalSpacing(10);grid.setHorizontalSpacing(8);grid.setColumnStretch(1,1)
            self.fmt=QComboBox();self.fmt.addItems(list(FORMATS));self.quality=QComboBox();self.quality_label=QLabel('Bitrate');self.freq=QComboBox();self.channels=QComboBox();self.channels.addItems(list(CHANNELS))
            for n,(label,control) in enumerate([(QLabel('Formato'),self.fmt),(self.quality_label,self.quality),(QLabel('Frequenza'),self.freq),(QLabel('Canali'),self.channels)]):
                grid.addWidget(label,n,0);grid.addWidget(control,n,1)
            r.addLayout(grid);rule=QFrame();rule.setObjectName('converterRule');rule.setFixedHeight(1);r.addWidget(rule)
            dest=QHBoxLayout();dest.addWidget(QLabel('Destinazione'));self.destination=QLineEdit('Cartella originale');self.destination.setReadOnly(True);dest.addWidget(self.destination,1)
            self.choose_dest=self.button('','folder',self.choose_destination,tooltip='Scegli cartella di destinazione');dest.addWidget(self.choose_dest);r.addLayout(dest)
            self.original=QPushButton('Usa cartella originale');self.original.clicked.connect(self.reset_destination);r.addWidget(self.original)
            self.no_overwrite=QCheckBox('Evita sovrascritture (suffisso numerico)');self.no_overwrite.setChecked(True);self.no_overwrite.setEnabled(False);self.no_overwrite.setToolTip('Protezione sempre attiva: nessun file originale o già esistente sarà sostituito.');r.addWidget(self.no_overwrite)
            self.metadata=QCheckBox('Conserva metadati compatibili');self.metadata.setChecked(True);r.addWidget(self.metadata)
            r.addStretch();columns.addWidget(right,3);v.addLayout(columns,1);outer.addWidget(body,1)
            footer=QFrame();footer.setObjectName('converterFooter');f=QHBoxLayout(footer);f.setContentsMargins(20,10,20,10);f.setSpacing(12)
            self.status=QLabel('Pronto per la conversione');self.status.setObjectName('converterMuted');self.status.setWordWrap(True);f.addWidget(self.status,1)
            self.progress=QProgressBar();self.progress.setFixedWidth(150);self.progress.hide();f.addWidget(self.progress)
            self.cancel=QPushButton('Interrompi coda');self.cancel.clicked.connect(self.request_stop);self.cancel.hide();f.addWidget(self.cancel)
            self.start=self.button('Converti 0 file','convert',self.start_conversion);self.start.setObjectName('converterPrimary');f.addWidget(self.start);outer.addWidget(footer)
            self.mutable=[self.add_file,self.add_dir,self.remove,self.clear,self.fmt,self.quality,self.freq,self.channels,self.choose_dest,self.original,self.metadata]
            self.fmt.currentTextChanged.connect(self.format_changed);self.format_changed()
            self.timer=QTimer(self);self.timer.timeout.connect(self.poll);self.timer.start(100)
            self.set_converter_theme(light);self.refresh()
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
        def set_converter_theme(self,light):
            self.light=light
            c=dict(bg='#F1F3F4',surface='#FFFFFF',line='#CCD4D8',text='#27343B',muted='#576B72',accent='#246AA9',on='#FFFFFF',selected='#DDEBF5',alt='#F7F9FA') if light else dict(bg='#15181C',surface='#202429',line='#343B44',text='#E8EBEE',muted='#A0A9B2',accent='#8EAFCB',on='#14232E',selected='#293C4B',alt='#1B2025')
            self.setStyleSheet(f"""
            QWidget{{background:{c['bg']};color:{c['text']};font-size:13px;}}
            QFrame#converterHeader{{border-bottom:1px solid {c['line']};}}
            QFrame#converterFooter{{border-top:1px solid {c['line']};}}
            QLabel#converterBrand{{font-size:18px;font-weight:500;}} QLabel#converterName{{font-size:14px;color:{c['muted']};}}
            QLabel#converterTitle{{font-size:23px;font-weight:500;}}
            QLabel#converterSection{{font-size:16px;font-weight:500;}}
            QLabel#converterMuted{{color:{c['muted']};}}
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
            self.logo.setPixmap(self.icon('logo',c['accent'],25))
        def format_changed(self,*_):
            fmt=self.fmt.currentText();self.quality_label.setText(FORMATS[fmt][1])
            self.quality.clear();self.quality.addItems(list(FORMATS[fmt][2]))
            previous=self.freq.currentText();self.freq.clear();self.freq.addItems(frequency_choices(fmt))
            if previous in frequency_choices(fmt):self.freq.setCurrentText(previous)
        def settings_menu(self):
            menu=QMenu(self);menu.addAction('Tema scuro' if self.light else 'Tema chiaro',on_theme);menu.addAction('Collega motore FFmpeg…',self.select_engine)
            menu.addAction('Informazioni',lambda:QMessageBox.information(self,'Audio Converter','Motore FFmpeg locale:\n'+str(self.ffmpeg or 'Non configurato')+'\n\nGli originali non vengono mai modificati.'))
            menu.exec(self.settings.mapToGlobal(QPoint(self.settings.width()-menu.sizeHint().width(),self.settings.height())))
        def select_engine(self):
            if self.running:return
            path,_=QFileDialog.getOpenFileName(self,'Seleziona ffmpeg.exe',str(Path(self.ffmpeg).parent) if self.ffmpeg else '', 'FFmpeg (ffmpeg.exe ffmpeg);;Eseguibili (*.exe)')
            if not path:return
            path=Path(path).resolve()
            if path.name.lower() not in ('ffmpeg.exe','ffmpeg'):
                QMessageBox.warning(self,'Audio Converter','Seleziona ffmpeg.exe.');return
            self.custom_engine=str(path.parent);self.ffmpeg,self.ffprobe=engine_pair([self.custom_engine])
            if not self.ffmpeg:return
            try:
                self.data.mkdir(parents=True,exist_ok=True)
                tmp=self.prefs.with_suffix('.tmp');tmp.write_text(json.dumps({'engine':stored(self.custom_engine)},ensure_ascii=False),encoding='utf-8');os.replace(tmp,self.prefs)
            except OSError as exc:QMessageBox.warning(self,'Audio Converter',str(exc))
            self.status.setText('Motore FFmpeg collegato.')
            for key,p in self.rows.items():self.probe_jobs.put((key,p,self.ffprobe))
            self.start_probes()
        def add_files(self):
            files,_=QFileDialog.getOpenFileNames(self,'Aggiungi file audio o video','','File audio/video ('+' '.join('*'+e for e in sorted(INPUT_EXT))+');;Tutti i file (*)')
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
                for p in expand_inputs(paths):
                    key=os.path.normcase(str(p))
                    if key in self.rows:continue
                    try:size=p.stat().st_size
                    except OSError:continue
                    index=self.table.rowCount();self.table.insertRow(index)
                    check=QTableWidgetItem();check.setFlags(Qt.ItemFlag.ItemIsEnabled|Qt.ItemFlag.ItemIsUserCheckable|Qt.ItemFlag.ItemIsSelectable);check.setCheckState(Qt.CheckState.Checked)
                    name=QTableWidgetItem(p.name);name.setToolTip(str(p));name.setData(Qt.ItemDataRole.UserRole,key)
                    items=[check,name,QTableWidgetItem(p.suffix[1:].upper()),QTableWidgetItem('—'),QTableWidgetItem(size_text(size)),QTableWidgetItem('Pronto')]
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
                        try:value=probe_duration(p,probe);self.events.put(('probe',key,value,None))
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
                self.rows.pop(self.table.item(i,1).data(Qt.ItemDataRole.UserRole),None);self.table.removeRow(i)
            self.table.blockSignals(False);self.refresh()
        def clear_rows(self):
            if self.running:return
            self.rows.clear();self.table.setRowCount(0);self.refresh()
        def refresh(self,*_):
            if not hasattr(self,'start'):return
            n=self.table.rowCount();m=len(self.checked())
            self.count.setText(f'{n} file');self.start.setText('Converti '+str(m)+' file')
            self.start.setEnabled(bool(m) and not self.running);self.remove.setEnabled(bool(self.table.selectedItems()) and not self.running);self.clear.setEnabled(bool(n) and not self.running)
        def choose_destination(self):
            folder=QFileDialog.getExistingDirectory(self,'Cartella di destinazione',str(self.output or ''))
            if folder:self.output=Path(folder);self.destination.setText(str(self.output));self.destination.setToolTip(str(self.output))
        def reset_destination(self):
            self.output=None;self.destination.setText('Cartella originale');self.destination.setToolTip('')
        def start_conversion(self):
            if self.running:return
            if not self.ffmpeg:self.select_engine()
            if not self.ffmpeg: return
            keys=self.checked()
            if not keys:return
            fmt=self.fmt.currentText();quality=self.quality.currentText();freq=self.freq.currentText();channels=self.channels.currentText();metadata=self.metadata.isChecked()
            try:codec_options(fmt,quality,freq,channels)
            except (ValueError,KeyError) as exc:QMessageBox.warning(self,'Audio Converter',str(exc));return
            where=str(self.output) if self.output else 'Cartella originale di ciascun file'
            if QMessageBox.question(self,'Conferma conversione',f'Convertire {len(keys)} file in {fmt} · {quality}?\nDestinazione: {where}\n\nGli originali rimarranno invariati.')!=QMessageBox.StandardButton.Yes:return
            jobs=[(key,self.rows[key],self.output or self.rows[key].parent) for key in keys];engine=self.ffmpeg;db=self.data/'Database'/'music.sqlite'
            self.stop.clear();self.running=True;self.progress.setRange(0,len(jobs));self.progress.setValue(0);self.progress.show();self.cancel.show();self.cancel.setEnabled(True);self.table.setEnabled(False)
            for control in self.mutable:control.setEnabled(False)
            self.refresh()
            for key,_,_ in jobs:
                i=self.index_for(key);self.table.item(i,5).setText('In coda')
            def work():
                ok=bad=0;processed=0
                for key,path,out in jobs:
                    if self.stop.is_set():break
                    self.events.put(('working',key))
                    try:
                        dest=convert(path,out,fmt,quality,freq,channels,engine,metadata)
                        warning=''
                        try:register(db,path,dest,fmt+' '+quality)
                        except Exception as exc:warning=' | Registro: '+str(exc)
                        self.events.put(('result',key,True,str(dest)+warning));ok+=1
                    except Exception as exc:self.events.put(('result',key,False,str(exc)));bad+=1
                    processed+=1
                self.events.put(('finished',ok,bad,len(jobs)-processed))
            self.worker=threading.Thread(target=work,daemon=False);self.worker.start()
        def request_stop(self):
            self.stop.set();self.cancel.setEnabled(False);self.status.setText('Interruzione dopo il file in corso…')
        def poll(self):
            while True:
                try:event=self.events.get_nowait()
                except queue.Empty:break
                kind=event[0]
                if kind=='probe':
                    _,key,value,error=event;i=self.index_for(key)
                    if i>=0:
                        self.table.item(i,3).setText(duration_text(value))
                        if error:self.table.item(i,3).setToolTip(error)
                elif kind=='working':
                    i=self.index_for(event[1])
                    if i>=0:self.table.item(i,5).setText('Conversione…');self.status.setText('Conversione: '+self.table.item(i,1).text())
                elif kind=='result':
                    _,key,ok,msg=event;i=self.index_for(key)
                    if i>=0:
                        self.table.item(i,5).setText('Completato' if ok else 'Errore');self.table.item(i,5).setToolTip(msg)
                    self.progress.setValue(self.progress.value()+1)
                elif kind=='finished':
                    _,ok,bad,left=event;self.running=False;self.cancel.hide();self.table.setEnabled(True)
                    for control in self.mutable:control.setEnabled(True)
                    for i in range(self.table.rowCount()):
                        if self.table.item(i,5).text()=='In coda':self.table.item(i,5).setText('Non elaborato')
                    self.status.setText(f'Convertiti: {ok}  ·  Errori: {bad}  ·  Non elaborati: {left}');self.refresh()
            # Covers the race between the probe worker draining the queue and a new enqueue.
            if not self.probe_jobs.empty():self.start_probes()
        def close_converter(self):
            if self.running:self.request_stop()
    return Page()

if __name__=='__main__' and '--self-test' in __import__('sys').argv:
    import unittest,wave,struct
    class Test(unittest.TestCase):
        def test_engine(self):
            ff,fp=engine_pair([])
            if not ff or not fp:self.skipTest('No FFmpeg')
            with tempfile.TemporaryDirectory() as tmp:
                p=Path(tmp)/'tone.wav'
                with wave.open(str(p),'wb') as w:
                    w.setnchannels(1);w.setsampwidth(2);w.setframerate(44100);w.writeframes(struct.pack('<h',1234)*44100)
                original=p.read_bytes()
                a=convert(p,p.parent,'WAV','24 bit','48 kHz','Stereo',ff)
                b=convert(p,p.parent,'WAV','24 bit','48 kHz','Stereo',ff)
                assert a.name=='tone_converted.wav' and b.name=='tone_converted_1.wav'
                assert p.read_bytes()==original
                data=json.loads(subprocess.check_output([fp,'-v','error','-show_streams','-of','json',str(a)]))['streams'][0]
                self.assertEqual((data['sample_rate'],data['channels'],data['codec_name']),('48000',2,'pcm_s24le'))
                self.assertAlmostEqual(probe_duration(a,fp),1,places=2)
                self.assertEqual(list(expand_inputs([p,p])),[p.resolve()])
                register(p.parent/'db.sqlite',p,a,'WAV 24 bit')
        def test_formats(self):
            self.assertEqual(codec_options('MP3','320 kbps','Originale','Originali'),('.mp3',['-c:a','libmp3lame','-b:a','320k']))
            with self.assertRaises(ValueError):codec_options('MP3','320 kbps','96 kHz','Originali')
    unittest.main(argv=[__file__],verbosity=2)
