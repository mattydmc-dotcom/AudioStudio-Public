"""AudioStudio Carbon / Terracotta — local ReplayGain normalization."""
from pathlib import Path
from portable_paths import absolute,stored
import math, os, queue, re, shutil, subprocess, tempfile, threading, array, sys
from converter_host import engine_pair, expand_inputs, NO_WINDOW

AUDIO_EXT={'.mp3','.wav','.flac','.m4a','.aac','.ogg','.opus','.aiff','.aif','.wma','.alac','.ac3','.aifc'}
FORMATS={'MP3':('.mp3',['-c:a','libmp3lame','-b:a','320k']), 'WAV':('.wav',['-c:a','pcm_s24le'])}
PEAK_LIMIT=-1.0

def run(ffmpeg,path,args):
    r=subprocess.run([str(ffmpeg),'-nostdin','-hide_banner','-nostats','-i',str(path),'-map','0:a:0','-vn',*args],capture_output=True,creationflags=NO_WINDOW)
    if r.returncode:raise RuntimeError(r.stderr.decode(errors='replace')[-700:])
    return r

def measure(path,ffmpeg):
    s=run(ffmpeg,path,['-af','replaygain','-f','null','-']).stderr.decode(errors='replace')
    m=re.findall(r'track_gain\s*=\s*([+-]?[\d.]+)\s*dB',s)
    if not m:raise ValueError('ReplayGain non misurabile.')
    level=89-float(m[-1])
    s=run(ffmpeg,path,['-af','ebur128=peak=true:framelog=verbose','-f','null','-']).stderr.decode(errors='replace')
    m=re.findall(r'True peak:\s*Peak:\s*([+-]?[\d.]+)\s*dBFS',s)
    if not m:raise ValueError('Segnale silenzioso o picco non misurabile.')
    peak=float(m[-1])
    if not math.isfinite(level) or not math.isfinite(peak) or peak < -70:raise ValueError('Segnale troppo debole o silenzioso.')
    return level,peak

def waveform(path,ffmpeg,bins=240):
    r=run(ffmpeg,path,['-ac','1','-ar','3000','-f','s16le','-'])
    samples=array.array('h');samples.frombytes(r.stdout)
    if sys.byteorder!='little':samples.byteswap()
    n=len(samples)
    if not n:return []
    out=[]
    for i in range(min(n,bins)):
        a=i*n//min(n,bins);b=(i+1)*n//min(n,bins)
        low=min(samples[a:b]);high=max(samples[a:b]);out.append(max(abs(low),abs(high))/32768)
    return out

def normalize(path,out,fmt,target,ffmpeg,initial=None,suffix='_normalized'):
    p=Path(path);out=Path(out)
    if not suffix or any(c in suffix for c in '<>:"/\\|?*') or suffix.endswith((' ','.')):raise ValueError('Suffisso non valido.')
    if not 75<=target<=105:raise ValueError('Target fuori intervallo.')
    level,peak=initial or measure(p,ffmpeg)
    gain=min(target-level,PEAK_LIMIT-peak-0.2)
    ext,codec=FORMATS[fmt]
    with tempfile.TemporaryDirectory(dir=out) as tmp:
        q=Path(tmp)/('audio'+ext)
        for _ in range(4):
            run(ffmpeg,p,['-y','-map_metadata','0','-metadata','REPLAYGAIN_TRACK_GAIN=','-metadata','REPLAYGAIN_TRACK_PEAK=','-metadata','REPLAYGAIN_ALBUM_GAIN=','-metadata','REPLAYGAIN_ALBUM_PEAK=','-af',f'volume={gain:.4f}dB',*codec,str(q)])
            after,after_peak=measure(q,ffmpeg)
            if after_peak<=PEAK_LIMIT:break
            gain-=after_peak-PEAK_LIMIT+0.2
        if after_peak>PEAK_LIMIT:raise RuntimeError('Limite di picco non rispettato: nessuna copia salvata.')
        for i in range(100000):
            dest=out/(p.stem+suffix+(f'_{i}' if i else '')+ext)
            try:f=dest.open('xb')
            except FileExistsError:continue
            try:
                with f,q.open('rb') as src:shutil.copyfileobj(src,f)
            except Exception:
                dest.unlink(missing_ok=True);raise
            return dest,after,after_peak
    raise RuntimeError('Troppi duplicati.')

def mount(host,on_home,light,on_theme,*,engine_folders=(),data_dir=None):
    from PySide6.QtCore import Qt,QTimer,QSize,QByteArray,QPoint,QUrl
    from PySide6.QtGui import QIcon,QPixmap,QPainter,QColor,QPen
    from PySide6.QtSvg import QSvgRenderer
    from PySide6.QtMultimedia import QMediaPlayer,QAudioOutput
    from PySide6.QtWidgets import (QWidget,QVBoxLayout,QHBoxLayout,QGridLayout,QLabel,QPushButton,QFrame,QTableWidget,QTableWidgetItem,QHeaderView,QComboBox,QLineEdit,QCheckBox,QFileDialog,QMessageBox,QProgressBar,QMenu,QAbstractItemView)
    icons={'logo':'M3 10v4M7 6v12M11 2v20M15 5v14M19 9v6','home':'M3 10l9-7 9 7M5 9v12h14V9M9 21v-7h6v7','folder':'M3 5h7l3 3h8v12H3z','plus':'M12 4v16M4 12h16','remove':'M6 6l12 12M18 6L6 18','trash':'M4 6h16M9 6V3h6v3M6 6l1 15h10l1-15M10 10v7m4-7v7','convert':'M20 7a8 8 0 0 0-14-2L3 8m0-5v5h5M4 17a8 8 0 0 0 14 2l3-3m0 5v-5h-5','settings':'M12 2v3m0 14v3M2 12h3m14 0h3M5 5l2 2m10 10 2 2M5 19l2-2M17 7l2-2M16 12a4 4 0 1 1-8 0 4 4 0 0 1 8 0','file':'M5 3h9l5 5v13H5zM14 3v6h5M8 14v3m3-5v7m3-6v4','info':'M12 2a10 10 0 1 0 0 20 10 10 0 0 0 0-20M12 11v6m0-10v.1','play':'M8 5l12 7-12 7z','pause':'M9 5v14m6-14v14'}
    class Wave(QWidget):
        def __init__(self):
            super().__init__();self.values=[];self.accent='#C9978B';self.setMinimumHeight(40)
        def paintEvent(self,event):
            p=QPainter(self);p.setRenderHint(QPainter.RenderHint.Antialiasing);p.setPen(QPen(QColor(self.accent),1))
            w=self.width();h=self.height();mid=h/2
            if not self.values:p.drawLine(0,int(mid),w,int(mid));return
            for i,v in enumerate(self.values):
                x=int((i+.5)*w/len(self.values));a=max(1,int(v*(h-5)/2));p.drawLine(x,int(mid-a),x,int(mid+a))
    class Page(QWidget):
        def __init__(self):
            super().__init__(host);self.setAcceptDrops(True);self.light=light;self.rows={};self.events=queue.Queue();self.running=False;self.stop=threading.Event();self.icon_buttons=[];self.output=None;self.playing=None
            self.data=Path(data_dir or Path(__file__).parent/'DATA');self.prefs=self.data/'normalizer-engine.txt'
            try:custom=self.prefs.read_text(encoding='utf-8').strip()
            except OSError:custom=None
            self.ffmpeg,self.ffprobe=engine_pair([custom,*engine_folders])
            # Reuse the already configured converter engine if applicable.
            if not self.ffmpeg and data_dir:
                try:
                    import json
                    self.ffmpeg,self.ffprobe=engine_pair([json.loads((Path(data_dir)/'converter-settings.json').read_text()).get('engine')])
                except (OSError,ValueError,AttributeError):pass
            self.player=QMediaPlayer(self);self.audio=QAudioOutput(self);self.player.setAudioOutput(self.audio);self.audio.setVolume(.75)
            self.player.playbackStateChanged.connect(self.playback_state)
            outer=QVBoxLayout(self);outer.setContentsMargins(0,0,0,0);outer.setSpacing(0)
            header=QFrame();header.setObjectName('normalizerHeader');h=QHBoxLayout(header);h.setContentsMargins(20,8,20,8);h.setSpacing(12)
            self.logo=QLabel();self.logo.setFixedSize(26,30);h.addWidget(self.logo);h.addWidget(self.separator())
            brand=QLabel('AudioStudio');brand.setObjectName('normalizerBrand');h.addWidget(brand);h.addWidget(self.separator())
            name=QLabel('Audio Normalizer');name.setObjectName('normalizerName');h.addWidget(name);h.addWidget(self.separator())
            h.addWidget(self.button('','home',self.back,tooltip='Torna alla Home'));h.addStretch();self.settings=self.button('','settings',self.settings_menu,tooltip='Impostazioni');h.addWidget(self.settings);outer.addWidget(header)
            body=QWidget();v=QVBoxLayout(body);v.setContentsMargins(20,16,20,16);v.setSpacing(12)
            title=QLabel('Normalizzazione audio');title.setObjectName('normalizerTitle');v.addWidget(title)
            a=QHBoxLayout();self.add_file=self.button('Aggiungi file','plus',self.add_files);self.add_file.setObjectName('normalizerOutline');a.addWidget(self.add_file);self.add_dir=self.button('Aggiungi cartella','folder',self.add_folder);a.addWidget(self.add_dir);a.addStretch();v.addLayout(a)
            columns=QHBoxLayout();columns.setSpacing(12);left=QVBoxLayout();left.setSpacing(12)
            panel=QFrame();panel.setObjectName('normalizerPanel');l=QVBoxLayout(panel);l.setContentsMargins(12,10,12,10)
            bar=QHBoxLayout();self.count=QLabel('0 file');self.count.setObjectName('normalizerSection');bar.addWidget(self.count);bar.addStretch();self.remove=self.button('Rimuovi selezione','remove',self.remove_rows);self.clear=self.button('Svuota','trash',self.clear_rows);bar.addWidget(self.remove);bar.addWidget(self.clear);l.addLayout(bar)
            self.table=QTableWidget(0,6);self.table.setObjectName('normalizerTable');self.table.setHorizontalHeaderLabels(['☑','File','Livello iniziale','Target','Variazione','Stato'])
            self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows);self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers);self.table.setAlternatingRowColors(True);self.table.verticalHeader().hide();self.table.verticalHeader().setDefaultSectionSize(34)
            hh=self.table.horizontalHeader();hh.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents);hh.setSectionResizeMode(1,QHeaderView.ResizeMode.Stretch);hh.setSectionResizeMode(5,QHeaderView.ResizeMode.Stretch);hh.sectionClicked.connect(self.toggle_all)
            self.table.itemChanged.connect(self.refresh);self.table.itemSelectionChanged.connect(self.selection);l.addWidget(self.table,1);left.addWidget(panel,3)
            compare=QFrame();compare.setObjectName('normalizerPanel');cl=QVBoxLayout(compare);cl.setContentsMargins(12,10,12,10);lab=QLabel('Confronto prima / dopo');lab.setObjectName('normalizerSection');cl.addWidget(lab)
            self.waves=[];self.preview_labels=[];self.preview_buttons=[]
            for n,txt in enumerate(('Originale','Normalizzato')):
                row=QHBoxLayout();b=self.button('','play',lambda _,n=n:self.preview(n),tooltip='Riproduci '+txt);row.addWidget(b);self.preview_buttons.append(b)
                lab=QLabel(txt+' · —');lab.setMinimumWidth(150);row.addWidget(lab);self.preview_labels.append(lab)
                wave=Wave();row.addWidget(wave,1);self.waves.append(wave);cl.addLayout(row)
            left.addWidget(compare,2);columns.addLayout(left,7)
            right=QFrame();right.setObjectName('normalizerPanel');right.setMinimumWidth(295);right.setMaximumWidth(375);r=QVBoxLayout(right);r.setContentsMargins(16,12,16,16);r.setSpacing(12)
            lab=QLabel('Impostazioni');lab.setObjectName('normalizerSection');r.addWidget(lab)
            grid=QGridLayout();self.target=QComboBox();self.target.addItems([str(i)+' dB' for i in range(80,101)]);self.target.setCurrentText('94 dB');self.target.setToolTip('Scala ReplayGain: riferimento 89 dB')
            self.fmt=QComboBox();self.fmt.addItems(['MP3','WAV']);self.quality=QLabel('320 kbps');self.suffix=QLineEdit('_normalized')
            for i,(label,control) in enumerate([('Target (dB)',self.target),('Formato output',self.fmt),('Qualità',self.quality),('Suffisso nome',self.suffix)]):grid.addWidget(QLabel(label),i,0);grid.addWidget(control,i,1)
            r.addLayout(grid);rule=QFrame();rule.setObjectName('normalizerRule');rule.setFixedHeight(1);r.addWidget(rule)
            row=QHBoxLayout();row.addWidget(QLabel('Destinazione'));self.destination=QLineEdit('Cartella originale');self.destination.setReadOnly(True);row.addWidget(self.destination,1);self.choose_dest=self.button('','folder',self.choose_destination,tooltip='Scegli destinazione');row.addWidget(self.choose_dest);r.addLayout(row)
            self.original=QPushButton('Usa cartella originale');self.original.clicked.connect(self.reset_destination);r.addWidget(self.original)
            self.safe=QCheckBox('Mantieni gli originali (non sovrascrivere)');self.safe.setChecked(True);self.safe.setEnabled(False);r.addWidget(self.safe);r.addStretch();columns.addWidget(right,3);v.addLayout(columns,1);outer.addWidget(body,1)
            footer=QFrame();footer.setObjectName('normalizerFooter');f=QHBoxLayout(footer);f.setContentsMargins(20,10,20,10);self.status=QLabel('Aggiungi file audio');self.status.setWordWrap(True);f.addWidget(self.status,1)
            self.progress=QProgressBar();self.progress.setFixedWidth(150);self.progress.hide();f.addWidget(self.progress);self.cancel=QPushButton('Interrompi');self.cancel.clicked.connect(self.request_stop);self.cancel.hide();f.addWidget(self.cancel)
            self.start=self.button('Normalizza 0 file','convert',self.start_normalization);self.start.setObjectName('normalizerPrimary');f.addWidget(self.start);outer.addWidget(footer)
            self.mutable=[self.add_file,self.add_dir,self.target,self.fmt,self.suffix,self.choose_dest,self.original,self.settings]
            self.target.currentTextChanged.connect(self.refresh);self.fmt.currentTextChanged.connect(lambda t:self.quality.setText('320 kbps' if t=='MP3' else '24 bit'))
            self.timer=QTimer(self);self.timer.timeout.connect(self.poll);self.timer.start(100);self.set_normalizer_theme(light);self.refresh();self.selection()
        def separator(self):
            s=QFrame();s.setObjectName('normalizerRule');s.setFixedSize(1,24);return s
        def icon(self,key,color,size=19):
            svg=f'<svg xmlns="http://www.w3.org/2000/svg" width="{size}" height="{size}" viewBox="0 0 24 24"><path d="{icons[key]}" stroke="{color}" stroke-width="1.7" fill="none" stroke-linecap="round" stroke-linejoin="round"/></svg>'
            pix=QPixmap(size,size);pix.fill(Qt.GlobalColor.transparent)
            renderer=QSvgRenderer(QByteArray(svg.encode()));p=QPainter(pix);renderer.render(p);p.end();return pix
        def button(self,label,key,command,tooltip=''):
            b=QPushButton(label);b.setMinimumHeight(32);b.setIconSize(QSize(18,18));b.clicked.connect(command);b.setToolTip(tooltip or label)
            if not label:b.setFixedWidth(34)
            self.icon_buttons.append((b,key));return b
        def set_normalizer_theme(self,light):
            self.light=light
            c=dict(bg='#F1F3F4',surface='#FFFFFF',line='#CCD4D8',text='#27343B',muted='#576B72',accent='#B65138',on='#FFFFFF',selected='#F5E3DE',alt='#F7F9FA') if light else dict(bg='#15181C',surface='#202429',line='#343B44',text='#E8EBEE',muted='#A0A9B2',accent='#C9978B',on='#261A17',selected='#473733',alt='#1B2025')
            self.setStyleSheet(f"""
            QWidget{{background:{c['bg']};color:{c['text']};font-size:13px;}}
            QFrame#normalizerHeader{{border-bottom:1px solid {c['line']};}}
            QFrame#normalizerFooter{{border-top:1px solid {c['line']};}}
            QLabel#normalizerBrand{{font-size:18px;font-weight:500;}} QLabel#normalizerName{{font-size:14px;color:{c['muted']};}}
            QLabel#normalizerTitle{{font-size:23px;font-weight:500;}}
            QLabel#normalizerSection{{font-size:16px;font-weight:500;}}
            QLabel#normalizerMuted{{color:{c['muted']};}}
            QFrame#normalizerPanel{{background:{c['surface']};border:1px solid {c['line']};border-radius:8px;}}
            QFrame#normalizerPanel QLabel,QFrame#normalizerPanel QCheckBox{{background:transparent;}}
            QFrame#normalizerRule{{background:{c['line']};border:0;}}
            QPushButton{{background:{c['surface']};color:{c['text']};border:1px solid {c['line']};border-radius:5px;padding:5px 10px;}}
            QPushButton:hover{{background:{c['selected']};border-color:{c['accent']};}}
            QPushButton#normalizerOutline{{border-color:{c['accent']};}}
            QPushButton#normalizerPrimary{{background:{c['accent']};color:{c['on']};font-weight:600;padding:7px 18px;}}
            QPushButton#normalizerPrimary:hover{{border:1px solid {c['text']};}}
            QPushButton:disabled,QPushButton#normalizerPrimary:disabled{{color:{c['muted']};background:{c['surface']};border-color:{c['line']};}}
            QComboBox,QLineEdit{{background:{c['bg']};padding:5px 7px;border:1px solid {c['line']};border-radius:4px;min-height:20px;}}
            QComboBox QAbstractItemView,QMenu{{background:{c['surface']};color:{c['text']};selection-background-color:{c['selected']};selection-color:{c['text']};border:1px solid {c['line']};}}
            QTableWidget#normalizerTable{{background:{c['surface']};alternate-background-color:{c['alt']};border:0;gridline-color:{c['line']};selection-background-color:{c['selected']};selection-color:{c['text']};}}
            QHeaderView::section{{background:{c['surface']};color:{c['muted']};border:0;border-bottom:1px solid {c['line']};padding:6px;}}
            QTableWidget::item{{padding:3px;}}
            QProgressBar{{border:1px solid {c['line']};border-radius:4px;text-align:center;}}
            QProgressBar::chunk{{background:{c['accent']};}}
            """)
            for button,key in self.icon_buttons:
                color=c['on'] if button is self.start and button.isEnabled() else c['accent'] if key in ('home','plus') else c['text']
                button.setIcon(QIcon(self.icon(key,color)))
            self.accent=c['accent'];self.fg=c['text']
            for wave in self.waves:wave.accent=self.accent;wave.update()
            self.logo.setPixmap(self.icon('logo',c['accent'],25));self.playback_state()
        def back(self):
            self.player.stop();on_home()
        def settings_menu(self):
            menu=QMenu(self);menu.addAction('Tema scuro' if self.light else 'Tema chiaro',on_theme);menu.addAction('Collega motore FFmpeg…',self.select_engine)
            menu.addAction('Informazioni',lambda:QMessageBox.information(self,'Audio Normalizer','Target ReplayGain (riferimento 89 dB), limite di picco -1 dBTP. Il guadagno viene ridotto se necessario per evitare clipping. Gli originali restano invariati.'))
            menu.exec(self.settings.mapToGlobal(QPoint(self.settings.width()-menu.sizeHint().width(),self.settings.height())))
        def select_engine(self):
            if self.running:return
            path,_=QFileDialog.getOpenFileName(self,'Seleziona ffmpeg.exe','','FFmpeg (ffmpeg.exe ffmpeg)')
            if path:
                self.ffmpeg,self.ffprobe=engine_pair([Path(path).parent])
                if self.ffmpeg:
                    try:self.data.mkdir(parents=True,exist_ok=True);self.prefs.write_text(stored(Path(path).parent),encoding='utf-8')
                    except OSError:pass
        def add_files(self):
            paths,_=QFileDialog.getOpenFileNames(self,'Aggiungi file audio','','Audio ('+' '.join('*'+e for e in sorted(AUDIO_EXT))+')')
            self.add_paths(paths)
        def add_folder(self):
            p=QFileDialog.getExistingDirectory(self,'Aggiungi cartella')
            if p:self.add_paths([p])
        def dragEnterEvent(self,e):
            if not self.running and e.mimeData().hasUrls():e.acceptProposedAction()
        def dropEvent(self,e):
            if not self.running:self.add_paths([u.toLocalFile() for u in e.mimeData().urls() if u.isLocalFile()]);e.acceptProposedAction()
        def add_paths(self,paths):
            if self.running:return
            if not self.ffmpeg:self.select_engine()
            if not self.ffmpeg:return
            jobs=[];self.table.blockSignals(True)
            for p in expand_inputs(paths):
                if p.suffix.lower() not in AUDIO_EXT or p in self.rows:continue
                i=self.table.rowCount();self.table.insertRow(i);check=QTableWidgetItem();check.setFlags(Qt.ItemFlag.ItemIsEnabled|Qt.ItemFlag.ItemIsUserCheckable|Qt.ItemFlag.ItemIsSelectable);check.setCheckState(Qt.CheckState.Checked)
                name=QTableWidgetItem(p.name);name.setData(Qt.ItemDataRole.UserRole,str(p));name.setToolTip(str(p))
                for j,item in enumerate([check,name,*[QTableWidgetItem(t) for t in ('—','—','—','In coda')]]):self.table.setItem(i,j,item)
                self.rows[p]={};jobs.append(p)
            self.table.blockSignals(False)
            if jobs:self.begin(jobs,False)
        def path_at(self,i):
            return Path(self.table.item(i,1).data(Qt.ItemDataRole.UserRole))
        def index_for(self,p):
            return next((i for i in range(self.table.rowCount()) if self.path_at(i)==p),-1)
        def selected(self):
            i=self.table.currentRow();return self.path_at(i) if i>=0 and self.table.item(i,1) is not None else None
        def checked(self):
            return [self.path_at(i) for i in range(self.table.rowCount()) if self.table.item(i,0).checkState()==Qt.CheckState.Checked]
        def toggle_all(self,col):
            if col!=0 or self.running:return
            state=Qt.CheckState.Unchecked if len(self.checked())==self.table.rowCount() else Qt.CheckState.Checked
            self.table.blockSignals(True)
            for i in range(self.table.rowCount()):self.table.item(i,0).setCheckState(state)
            self.table.blockSignals(False);self.refresh()
        def remove_rows(self):
            if self.running:return
            self.player.stop()
            for i in sorted({x.row() for x in self.table.selectedItems()},reverse=True):self.rows.pop(self.path_at(i),None);self.table.removeRow(i)
            self.refresh();self.selection()
        def clear_rows(self):
            if self.running:return
            self.player.stop();self.rows.clear();self.table.setRowCount(0);self.refresh();self.selection()
        def target_value(self):return int(self.target.currentText().split()[0])
        def refresh(self,*_):
            if not hasattr(self,'start'):return
            target=self.target_value();self.table.blockSignals(True)
            for i in range(self.table.rowCount()):
                obj=self.rows.get(self.path_at(i),{});self.table.item(i,3).setText(f'{target} dB')
                if 'level' in obj:self.table.item(i,2).setText(f"{obj['level']:.1f} dB");self.table.item(i,4).setText(f"{(obj['after'] if 'after' in obj else target)-obj['level']:+.1f} dB")
            self.table.blockSignals(False);n=len(self.rows);m=len(self.checked());self.count.setText(f'{n} file');self.start.setText(f'Normalizza {m} file');self.start.setEnabled(bool(m) and not self.running);self.remove.setEnabled(bool(self.table.selectedItems()) and not self.running);self.clear.setEnabled(bool(n) and not self.running)
        def selection(self):
            if not hasattr(self,'waves'):return
            self.player.stop();self.playing=None;obj=self.rows.get(self.selected(),{})
            for n,(level,wav) in enumerate([('level','wave'),('after','after_wave')]):
                self.preview_labels[n].setText(('Originale' if n==0 else 'Normalizzato')+ (f" · {obj[level]:.1f} dB" if level in obj else ' · —'))
                self.waves[n].values=obj.get(wav,[]);self.waves[n].update()
                self.preview_buttons[n].setEnabled(bool(self.selected() if n==0 else obj.get('dest')))
            self.playback_state()
            self.refresh()
        def preview(self,n):
            p=self.selected()
            if not p:return
            source=p if n==0 else self.rows.get(p,{}).get('dest')
            if not source:return
            if self.playing==n and self.player.playbackState()==QMediaPlayer.PlaybackState.PlayingState:self.player.pause();return
            if self.playing!=n:self.player.setSource(QUrl.fromLocalFile(str(source)))
            self.playing=n;self.player.play()
        def playback_state(self,*_):
            for n,b in enumerate(self.preview_buttons if hasattr(self,'preview_buttons') else []):
                b.setIcon(QIcon(self.icon('pause' if self.playing==n and self.player.playbackState()==QMediaPlayer.PlaybackState.PlayingState else 'play',getattr(self,'fg','#E8EBEE'))))
        def choose_destination(self):
            p=QFileDialog.getExistingDirectory(self,'Destinazione',str(self.output or ''))
            if p:self.output=Path(p);self.destination.setText(str(p))
        def reset_destination(self):
            self.output=None;self.destination.setText('Cartella originale')
        def start_normalization(self):
            if self.running:return
            if QMessageBox.question(self,'Conferma normalizzazione',f'Normalizzare {len(self.checked())} file a {self.target_value()} dB? Gli originali rimarranno invariati.')!=QMessageBox.StandardButton.Yes:return
            self.begin(self.checked(),True)
        def begin(self,jobs,normalize_now):
            self.stop.clear();self.running=True;self.progress.setRange(0,len(jobs));self.progress.setValue(0);self.progress.show();self.cancel.show();self.cancel.setEnabled(True);self.table.setEnabled(False)
            for control in self.mutable:control.setEnabled(False)
            self.refresh();engine=self.ffmpeg;target=self.target_value();fmt=self.fmt.currentText();suffix=self.suffix.text();out=self.output
            # Snapshot existing measurements; GUI state is never mutated by the worker.
            old={p:dict(self.rows[p]) for p in jobs}
            def work():
                ok=bad=0
                for p in jobs:
                    if self.stop.is_set():break
                    self.events.put(('working',p,'Normalizzazione…' if normalize_now else 'Analisi…'))
                    obj=old[p]
                    try:
                        if 'level' not in obj:obj['level'],obj['peak']=measure(p,engine)
                        if 'wave' not in obj:obj['wave']=waveform(p,engine)
                        if normalize_now:
                            dest,after,peak=normalize(p,out or p.parent,fmt,target,engine,(obj['level'],obj['peak']),suffix)
                            obj.update(dest=dest,after=after,after_peak=peak,limited=after<target-.5,after_wave=[])
                            try:obj['after_wave']=waveform(dest,engine)
                            except Exception:pass
                        self.events.put(('result',p,obj,None));ok+=1
                    except Exception as exc:self.events.put(('result',p,obj,str(exc)));bad+=1
                self.events.put(('finished',ok,bad,len(jobs)-ok-bad,normalize_now))
            threading.Thread(target=work,daemon=False).start()
        def request_stop(self):
            self.stop.set();self.cancel.setEnabled(False);self.status.setText('Interruzione dopo il file in corso…')
        def poll(self):
            while True:
                try:e=self.events.get_nowait()
                except queue.Empty:break
                if e[0]=='working':
                    _,p,msg=e;i=self.index_for(p);self.table.item(i,5).setText(msg);self.status.setText(msg+' '+p.name)
                elif e[0]=='result':
                    _,p,obj,error=e;self.rows[p]=obj;i=self.index_for(p);item=self.table.item(i,5)
                    item.setText('Errore' if error else 'Limite picco' if obj.get('limited') else 'Completato' if obj.get('dest') else 'Pronto')
                    item.setToolTip(error or (f"{obj['after']:.1f} dB · {obj['dest']}" if obj.get('dest') else ''))
                    self.progress.setValue(self.progress.value()+1);self.refresh()
                elif e[0]=='finished':
                    _,ok,bad,left,processed=e;self.running=False;self.cancel.hide();self.table.setEnabled(True)
                    for control in self.mutable:control.setEnabled(True)
                    for i in range(self.table.rowCount()):
                        if self.table.item(i,5).text()=='In coda':self.table.item(i,5).setText('Non elaborato')
                    self.status.setText(f"{'Normalizzati' if processed else 'Analizzati'}: {ok} · Errori: {bad} · Non elaborati: {left}")
                    if self.table.currentRow()<0 and self.table.rowCount():self.table.selectRow(0)
                    self.refresh();self.selection()
        def close_normalizer(self):
            self.player.stop();self.request_stop() if self.running else None
    return Page()
