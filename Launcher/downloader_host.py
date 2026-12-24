"""AudioStudio Downloader — local yt-dlp and FFmpeg for authorized audio."""
from pathlib import Path
from portable_paths import absolute,stored
from urllib.parse import urlparse
import json,os,queue,shutil,sqlite3,subprocess,tempfile,threading
from converter_host import engine_pair,NO_WINDOW

AUDIO_EXT={'.mp3','.m4a','.aac','.wav','.flac','.ogg','.opus','.webm','.mp4'}
BITRATES=('320 kbps','256 kbps','192 kbps')
def source_kind(url):
    u=urlparse(url.strip());h=(u.hostname or '').lower().rstrip('.')
    if u.scheme not in ('http','https') or not h or u.username or u.password:raise ValueError('Inserisci un link HTTP/HTTPS valido.')
    def domain(base):return h==base or h.endswith('.'+base)
    if domain('youtube.com') or domain('youtu.be'):
        if 'playlist' in u.path or 'watch' in u.path or u.path.startswith(('/shorts/','/live/')) or domain('youtu.be'):return 'YouTube','youtube'
        raise ValueError('Inserisci il link di un video o playlist YouTube.')
    raise ValueError('Sono supportati esclusivamente i link YouTube.')

def locate_downloader(folders):
    exe='yt-dlp.exe' if os.name=='nt' else 'yt-dlp'
    for folder in folders:
        if not folder:continue
        p=Path(absolute(folder))
        if p.is_file() and p.name.lower() in ('yt-dlp','yt-dlp.exe'):return str(p.resolve())
        p=p/exe
        if p.is_file():return str(p.resolve())
    return shutil.which('yt-dlp')

def command_base(url,downloader,ffmpeg,playlist=False):
    source_kind(url)
    args=[str(downloader),'--ignore-config','--no-cache-dir','--socket-timeout','20','--retries','2','--fragment-retries','2','--ffmpeg-location',str(Path(ffmpeg).parent)]
    args+=['--yes-playlist' if playlist else '--no-playlist']
    if not playlist and '/playlist' in urlparse(url).path:args+=['--playlist-items','1']
    return args

def display_name(info):
    def value(key):
        v=info.get(key)
        return v.strip() if isinstance(v,str) and v.strip().lower() not in ('na','unknown','none') else ''
    artist,track,title=value('artist'),value('track'),value('title')
    if artist and track:return artist+' — '+track
    if artist and title and artist.casefold() not in title.casefold():return artist+' — '+title
    return track or title

def embedded_name(path,ffprobe):
    try:
        r=subprocess.run([ffprobe,'-v','error','-show_entries','format_tags=artist,title','-of','json',str(path)],capture_output=True,creationflags=NO_WINDOW,timeout=10)
        if r.returncode:return ''
        return display_name({k.lower():v for k,v in json.loads(r.stdout).get('format',{}).get('tags',{}).items()})
    except (OSError,ValueError,TypeError,subprocess.TimeoutExpired):return ''

def identify(url,downloader,ffmpeg,playlist=False):
    args=command_base(url,downloader,ffmpeg,playlist)+['--skip-download','--dump-single-json','--flat-playlist','--',url]
    r=subprocess.run(args,capture_output=True,encoding='utf-8',errors='replace',creationflags=NO_WINDOW,timeout=45)
    if r.returncode:
        raise RuntimeError('Titolo non disponibile; verifica il link o riprova al download.')
    obj=json.loads(r.stdout)
    if obj.get('_type')=='playlist' and not playlist:
        entry=next((x for x in obj.get('entries',[]) if x),None)
        if entry:return display_name(entry) or display_name(obj)
    return display_name(obj)

def probe_audio(p,ffprobe):
    if not ffprobe:raise ValueError('FFprobe necessario per verificare il file audio.')
    r=subprocess.run([ffprobe,'-v','error','-show_entries','stream=codec_type,codec_name,bit_rate:stream_disposition=attached_pic','-of','json',str(p)],capture_output=True,creationflags=NO_WINDOW,timeout=30)
    if r.returncode:raise ValueError('Il file ricevuto non è audio leggibile.')
    streams=json.loads(r.stdout).get('streams',[])
    audio=[s for s in streams if s.get('codec_type')=='audio']
    if not audio or any(s.get('codec_type')=='video' and not s.get('disposition',{}).get('attached_pic') for s in streams):raise ValueError('La sorgente non contiene un file solo audio.')
    a=audio[0]
    try:abr=float(a.get('bit_rate'))/1000
    except (ValueError,TypeError):abr=None
    return a.get('codec_name'),abr

def copy_unique(p,out,stem=None):
    for i in range(100000):
        dest=Path(out)/((stem or p.stem)+(f'_{i}' if i else '')+p.suffix)
        try:f=dest.open('xb')
        except FileExistsError:continue
        try:
            with f,p.open('rb') as src:shutil.copyfileobj(src,f)
        except Exception:dest.unlink(missing_ok=True);raise
        return dest
    raise RuntimeError('Troppi duplicati.')

def register_import(db,item):
    db=Path(db);db.parent.mkdir(parents=True,exist_ok=True)
    with sqlite3.connect(db) as c:
        c.execute('CREATE TABLE IF NOT EXISTS online_imports (destination TEXT PRIMARY KEY, source_url TEXT, source_codec TEXT, source_abr REAL, created TEXT DEFAULT CURRENT_TIMESTAMP)')
        c.execute('INSERT OR REPLACE INTO online_imports(destination,source_url,source_codec,source_abr) VALUES(?,?,?,?)',(str(item[0]),*item[1:]))

def import_audio(url,out,fmt,bitrate,downloader,ffmpeg,ffprobe,*,keep=False,playlist=False,metadata=True,cover=False,progress=lambda _:None,on_title=lambda _:None):
    source_kind(url)
    if fmt not in ('MP3','Originale') or bitrate not in BITRATES:raise ValueError('Formato non valido.')
    out=Path(out)
    if not out.is_dir():raise ValueError('Cartella di destinazione non disponibile.')
    created=[];results=[]
    with tempfile.TemporaryDirectory(dir=out) as tmp:
        temp=Path(tmp).resolve()
        args=command_base(url,downloader,ffmpeg,playlist)+['--no-simulate','--newline','--progress','--progress-template','download:AS_PROGRESS:%(progress._percent_str)s','--windows-filenames','--no-overwrites','-f','bestaudio/best[ext=mp3][vcodec=none]/best[ext=m4a][vcodec=none]/best[ext=wav][vcodec=none]/best[ext=flac][vcodec=none]/best[ext=ogg][vcodec=none]','--print','before_dl:AS_TITLE:%(artist)j\t%(track)j\t%(title)j','--print','after_move:AS_FILE:%(filepath)j','-o',str(temp/'%(title).120B [%(id)s].%(ext)s')]
        if metadata:args+=['--embed-metadata']
        if cover:args+=['--write-thumbnail']
        args+=['--',url]
        p=subprocess.Popen(args,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,encoding='utf-8',errors='replace',creationflags=NO_WINDOW)
        files=[];last=[];current_name='';names={}
        for line in p.stdout:
            line=line.strip()
            if line.startswith('AS_TITLE:'):
                values=[]
                for part in line[len('AS_TITLE:'):].split('\t'):
                    try:values.append(json.loads(part))
                    except ValueError:values.append('')
                current_name=display_name(dict(zip(('artist','track','title'),values)))
                if current_name:on_title(current_name)
            elif line.startswith('AS_FILE:'):
                try:
                    path=Path(json.loads(line[len('AS_FILE:'):])).resolve()
                    if path.is_file() and path.parent==temp and path.suffix.lower() in AUDIO_EXT and path not in files:
                        files.append(path);names[path]=current_name;current_name=''
                except (ValueError,TypeError,OSError):pass
            elif line.startswith('AS_PROGRESS:'):
                progress(line[len('AS_PROGRESS:'):].strip())
            elif line:last=(last+[line])[-6:]
        code=p.wait()
        if not files:raise RuntimeError('Nessun audio scaricato. '+'\n'.join(last)[-900:])
        if code:raise RuntimeError('Download non completato. '+'\n'.join(last)[-900:])
        # Verify every staged file before any final output is created.
        probes={f:probe_audio(f,ffprobe) for f in files}
        try:
            for i,f in enumerate(files):
                name=embedded_name(f,ffprobe) or names.get(f) or f.stem
                on_title(name)
                codec,abr=probes[f];progress('Conversione…' if fmt=='MP3' else 'Salvataggio…')
                if fmt=='Originale':
                    dest=copy_unique(f,out);created.append(dest);results.append((dest,url,codec,abr))
                else:
                    converted=temp/f'.converted-{i}.mp3'
                    args=[ffmpeg,'-nostdin','-v','error','-i',str(f),'-map','0:a:0','-map_metadata','0' if metadata else '-1','-c:a','libmp3lame','-b:a',bitrate.split()[0]+'k',str(converted)]
                    r=subprocess.run(args,capture_output=True,creationflags=NO_WINDOW)
                    if r.returncode:raise RuntimeError(r.stderr.decode(errors='replace')[-700:])
                    if probe_audio(converted,ffprobe)[0]!='mp3':raise ValueError('Conversione MP3 non verificata.')
                    dest=copy_unique(converted,out,f.stem);created.append(dest);results.append((dest,url,codec,abr))
                    if keep and f.suffix.lower()!='.mp3':
                        original=copy_unique(f,out,dest.stem);created.append(original);results.append((original,url,codec,abr))
                    elif keep:
                        original=copy_unique(f,out,dest.stem+'_originale');created.append(original);results.append((original,url,codec,abr))
                if cover:
                    for thumb in temp.glob(f.stem+'.*'):
                        if thumb.suffix.lower() in ('.jpg','.jpeg','.png','.webp'):created.append(copy_unique(thumb,out,dest.stem))
        except Exception:
            for f in created:f.unlink(missing_ok=True)
            raise
    return results

def mount(host,on_home,light,on_theme,*,engine_folders=(),data_dir=None):
    from PySide6.QtCore import Qt,QTimer,QSize,QByteArray,QPoint
    from PySide6.QtGui import QIcon,QPixmap,QPainter,QColor
    from PySide6.QtSvg import QSvgRenderer
    from PySide6.QtWidgets import (QWidget,QVBoxLayout,QHBoxLayout,QGridLayout,QLabel,QPushButton,QFrame,QTableWidget,QTableWidgetItem,QHeaderView,QComboBox,QLineEdit,QCheckBox,QFileDialog,QMessageBox,QProgressBar,QMenu,QAbstractItemView)
    icons={'logo':'M3 10v4M7 6v12M11 2v20M15 5v14M19 9v6','home':'M3 10l9-7 9 7M5 9v12h14V9M9 21v-7h6v7','folder':'M3 5h7l3 3h8v12H3z','plus':'M12 4v16M4 12h16','remove':'M6 6l12 12M18 6L6 18','trash':'M4 6h16M9 6V3h6v3M6 6l1 15h10l1-15M10 10v7m4-7v7','convert':'M20 7a8 8 0 0 0-14-2L3 8m0-5v5h5M4 17a8 8 0 0 0 14 2l3-3m0 5v-5h-5','settings':'M12.22 2h-.44a2 2 0 0 0-2 2v.18a2 2 0 0 1-1 1.73l-.43.25a2 2 0 0 1-2 0l-.15-.08a2 2 0 0 0-2.73.73l-.22.38a2 2 0 0 0 .73 2.73l.15.09a2 2 0 0 1 1 1.73v.51a2 2 0 0 1-1 1.73l-.15.09a2 2 0 0 0-.73 2.73l.22.38a2 2 0 0 0 2.73.73l.15-.08a2 2 0 0 1 2 0l.43.25a2 2 0 0 1 1 1.73V20a2 2 0 0 0 2 2h.44a2 2 0 0 0 2-2v-.18a2 2 0 0 1 1-1.73l.43-.25a2 2 0 0 1 2 0l.15.08a2 2 0 0 0 2.73-.73l.22-.38a2 2 0 0 0-.73-2.73l-.15-.09a2 2 0 0 1-1-1.73v-.51a2 2 0 0 1 1-1.73l.15-.09a2 2 0 0 0 .73-2.73l-.22-.38a2 2 0 0 0-2.73-.73l-.15.08a2 2 0 0 1-2 0l-.43-.25a2 2 0 0 1-1-1.73V4a2 2 0 0 0-2-2z M15 12a3 3 0 1 1-6 0 3 3 0 0 1 6 0','sun':'M12 2v3m0 14v3M2 12h3m14 0h3M5 5l2 2m10 10 2 2M5 19l2-2M17 7l2-2M16 12a4 4 0 1 1-8 0 4 4 0 0 1 8 0','moon':'M21 14A9 9 0 0 1 10 3a9 9 0 1 0 11 11z','file':'M5 3h9l5 5v13H5zM14 3v6h5M8 14v3m3-5v7m3-6v4','info':'M12 2a10 10 0 1 0 0 20 10 10 0 0 0 0-20M12 11v6m0-10v.1','download':'M12 3v12M6 9l6 6 6-6M3 16v5h18v-5','link':'M10 13l4-4M7 15l-1 1a4 4 0 0 1-6-6l4-4a4 4 0 0 1 6 0m4 8a4 4 0 0 0 6 0l4-4a4 4 0 0 0-6-6l-1 1'}
    class Page(QWidget):
        def __init__(self):
            super().__init__(host);self.light=light;self.rows={};self.events=queue.Queue();self.running=False;self.stop=threading.Event();self.icon_buttons=[];self.first_engine=list(engine_folders);self.selected_key=None;self.probes=queue.Queue();self.probe_thread=None
            self.data=Path(data_dir or Path(__file__).parent/'DATA');self.prefs=self.data/'downloader-settings.json';self.config={}
            try:self.config=json.loads(self.prefs.read_text(encoding='utf-8'))
            except (OSError,ValueError,TypeError):pass
            try:converter_config=json.loads((self.data/'converter-settings.json').read_text(encoding='utf-8'))
            except (OSError,ValueError,TypeError):converter_config={}
            self.ffmpeg,self.ffprobe=engine_pair([self.config.get('ffmpeg'),converter_config.get('engine'),*self.first_engine])
            self.downloader=locate_downloader([self.config.get('downloader'),converter_config.get('engine'),*self.first_engine])
            output=absolute(self.config.get('output'))
            self.output=Path(output) if output and Path(output).is_dir() else None
            outer=QVBoxLayout(self);outer.setContentsMargins(0,0,0,0);outer.setSpacing(0)
            header=QFrame();header.setObjectName('downloaderHeader');h=QHBoxLayout(header);h.setContentsMargins(20,8,20,8);h.setSpacing(12)
            self.logo=QLabel();self.logo.setFixedSize(26,30);h.addWidget(self.logo);h.addWidget(self.separator())
            brand=QLabel('AudioStudio');brand.setObjectName('downloaderBrand');h.addWidget(brand);h.addWidget(self.separator())
            name=QLabel('Downloader');name.setObjectName('downloaderName');h.addWidget(name);h.addWidget(self.separator())
            h.addWidget(self.button('','home',on_home,tooltip='Torna alla Home'));h.addStretch();self.theme_button=self.button('','sun',on_theme,tooltip='Tema chiaro');h.addWidget(self.theme_button);self.settings=self.button('','settings',self.settings_menu,tooltip='Impostazioni');self.settings.setAccessibleName('Impostazioni');h.addWidget(self.settings);outer.addWidget(header)
            body=QWidget();v=QVBoxLayout(body);v.setContentsMargins(20,16,20,16);v.setSpacing(12)
            title=QLabel('Downloader');title.setObjectName('downloaderTitle');v.addWidget(title)
            a=QHBoxLayout();self.url=QLineEdit();self.url.setPlaceholderText('Incolla il link YouTube');self.url.returnPressed.connect(self.add_url);a.addWidget(self.url,1)
            self.add=self.button('Aggiungi alla coda','plus',self.add_url);self.add.setObjectName('downloaderPrimary');a.addWidget(self.add);v.addLayout(a)
            sources=QLabel('Fonte: YouTube');sources.setObjectName('downloaderMuted');v.addWidget(sources)
            columns=QHBoxLayout();columns.setSpacing(12)
            panel=QFrame();panel.setObjectName('downloaderPanel');l=QVBoxLayout(panel);l.setContentsMargins(12,10,12,10)
            bar=QHBoxLayout();self.count=QLabel('Coda');self.count.setObjectName('downloaderSection');bar.addWidget(self.count);bar.addStretch();self.remove=self.button('Rimuovi selezione','remove',self.remove_rows);self.clear=self.button('Svuota','trash',self.clear_rows);bar.addWidget(self.remove);bar.addWidget(self.clear);l.addLayout(bar)
            self.table=QTableWidget(0,5);self.table.setObjectName('downloaderTable');self.table.setHorizontalHeaderLabels(['☑','Titolo','Fonte','Formato','Stato'])
            self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows);self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers);self.table.setAlternatingRowColors(True);self.table.verticalHeader().hide();self.table.verticalHeader().setDefaultSectionSize(35)
            hh=self.table.horizontalHeader();hh.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents);hh.setSectionResizeMode(1,QHeaderView.ResizeMode.Stretch);hh.setSectionResizeMode(4,QHeaderView.ResizeMode.Stretch);hh.sectionClicked.connect(self.toggle_all)
            self.table.itemChanged.connect(self.refresh);self.table.currentCellChanged.connect(self.selection_changed);self.table.itemSelectionChanged.connect(self.refresh);l.addWidget(self.table,1);columns.addWidget(panel,7)
            right=QFrame();right.setObjectName('downloaderPanel');right.setMinimumWidth(295);right.setMaximumWidth(375);r=QVBoxLayout(right);r.setContentsMargins(16,12,16,16);r.setSpacing(12)
            lab=QLabel('Impostazioni output');lab.setObjectName('downloaderSection');r.addWidget(lab);grid=QGridLayout()
            self.fmt=QComboBox();self.fmt.addItems(['MP3','Originale']);self.bitrate=QComboBox();self.bitrate.addItems(list(BITRATES))
            for i,(label,control) in enumerate([('Formato',self.fmt),('Bitrate',self.bitrate)]):grid.addWidget(QLabel(label),i,0);grid.addWidget(control,i,1)
            r.addLayout(grid);dest=QHBoxLayout();dest.addWidget(QLabel('Destinazione'));self.destination=QLineEdit(str(self.output) if self.output else 'Scegli cartella');self.destination.setReadOnly(True);dest.addWidget(self.destination,1);self.choose_dest=self.button('','folder',self.choose_destination,tooltip='Scegli destinazione');dest.addWidget(self.choose_dest);r.addLayout(dest)
            rule=QFrame();rule.setObjectName('downloaderRule');rule.setFixedHeight(1);r.addWidget(rule)
            self.keep=QCheckBox('Conserva audio originale');self.keep.setChecked(False);r.addWidget(self.keep);hint=QLabel('Solo per i file audio scaricabili.');hint.setObjectName('downloaderMuted');r.addWidget(hint);r.addStretch();columns.addWidget(right,3);v.addLayout(columns,1);outer.addWidget(body,1)
            footer=QFrame();footer.setObjectName('downloaderFooter');f=QHBoxLayout(footer);f.setContentsMargins(20,10,20,10);self.status=QLabel('Solo contenuti scaricabili con autorizzazione.');self.status.setWordWrap(True);f.addWidget(self.status,1)
            self.progress=QProgressBar();self.progress.setFixedWidth(145);self.progress.hide();f.addWidget(self.progress);self.cancel=QPushButton('Interrompi');self.cancel.clicked.connect(self.request_stop);self.cancel.hide();f.addWidget(self.cancel)
            self.start=self.button('Avvia','download',self.start_download);self.start.setObjectName('downloaderPrimary');f.addWidget(self.start);outer.addWidget(footer)
            self.mutable=[self.url,self.add,self.fmt,self.bitrate,self.keep,self.choose_dest,self.settings];self.fmt.currentTextChanged.connect(self.options_changed);self.bitrate.currentTextChanged.connect(self.options_changed);self.keep.toggled.connect(self.options_changed)
            self.timer=QTimer(self);self.timer.timeout.connect(self.poll);self.timer.start(100);self.set_downloader_theme(light);self.refresh()
        def separator(self):
            s=QFrame();s.setObjectName('downloaderRule');s.setFixedSize(1,24);return s
        def icon(self,key,color,size=19):
            svg=f'<svg xmlns="http://www.w3.org/2000/svg" width="{size}" height="{size}" viewBox="0 0 24 24"><path d="{icons[key]}" stroke="{color}" stroke-width="1.7" fill="none" stroke-linecap="round" stroke-linejoin="round"/></svg>'
            pix=QPixmap(size,size);pix.fill(Qt.GlobalColor.transparent)
            renderer=QSvgRenderer(QByteArray(svg.encode()));p=QPainter(pix);renderer.render(p);p.end();return pix
        def button(self,label,key,command,tooltip=''):
            b=QPushButton(label);b.setMinimumHeight(32);b.setIconSize(QSize(18,18));b.clicked.connect(command);b.setToolTip(tooltip or label)
            if not label:b.setFixedWidth(34)
            self.icon_buttons.append((b,key));return b
        def set_downloader_theme(self,light):
            self.light=light
            c=dict(bg='#F1F3F4',surface='#FFFFFF',line='#CCD4D8',text='#27343B',muted='#576B72',accent='#7445AC',on='#FFFFFF',selected='#E9DDF7',alt='#F7F9FA') if light else dict(bg='#15181C',surface='#202429',line='#343B44',text='#E8EBEE',muted='#A0A9B2',accent='#C3AFE5',on='#261C36',selected='#473D59',alt='#1B2025')
            self.setStyleSheet(f"""
            QWidget{{background:{c['bg']};color:{c['text']};font-size:13px;}}
            QFrame#downloaderHeader{{border-bottom:1px solid {c['line']};}}
            QFrame#downloaderFooter{{border-top:1px solid {c['line']};}}
            QLabel#downloaderBrand{{font-size:18px;font-weight:500;}} QLabel#downloaderName{{font-size:14px;color:{c['muted']};}}
            QLabel#downloaderTitle{{font-size:23px;font-weight:500;}}
            QLabel#downloaderSection{{font-size:16px;font-weight:500;}}
            QLabel#downloaderMuted{{color:{c['muted']};}}
            QFrame#downloaderPanel{{background:{c['surface']};border:1px solid {c['line']};border-radius:8px;}}
            QFrame#downloaderPanel QLabel,QFrame#downloaderPanel QCheckBox{{background:transparent;}}
            QFrame#downloaderRule{{background:{c['line']};border:0;}}
            QPushButton{{background:{c['surface']};color:{c['text']};border:1px solid {c['line']};border-radius:5px;padding:5px 10px;}}
            QPushButton:hover{{background:{c['selected']};border-color:{c['accent']};}}
            QPushButton#downloaderOutline{{border-color:{c['accent']};}}
            QPushButton#downloaderPrimary{{background:{c['accent']};color:{c['on']};font-weight:600;padding:7px 18px;}}
            QPushButton#downloaderPrimary:hover{{border:1px solid {c['text']};}}
            QPushButton:disabled,QPushButton#downloaderPrimary:disabled{{color:{c['muted']};background:{c['surface']};border-color:{c['line']};}}
            QComboBox,QLineEdit{{background:{c['bg']};padding:5px 7px;border:1px solid {c['line']};border-radius:4px;min-height:20px;}}
            QLineEdit:focus,QComboBox:focus{{border:1px solid {c['accent']};}}
            QComboBox QAbstractItemView,QMenu{{background:{c['surface']};color:{c['text']};selection-background-color:{c['selected']};selection-color:{c['text']};border:1px solid {c['line']};}}
            QTableWidget#downloaderTable{{background:{c['surface']};alternate-background-color:{c['alt']};border:0;gridline-color:{c['line']};selection-background-color:{c['selected']};selection-color:{c['text']};}}
            QHeaderView::section{{background:{c['surface']};color:{c['muted']};border:0;border-bottom:1px solid {c['line']};padding:6px;}}
            QTableWidget::item{{padding:3px;}}
            QProgressBar{{border:1px solid {c['line']};border-radius:4px;text-align:center;}}
            QProgressBar::chunk{{background:{c['accent']};}}
            """)
            for button,key in self.icon_buttons:
                if button is self.theme_button:
                    key='moon' if light else 'sun'
                    label='Passa al tema scuro' if light else 'Passa al tema chiaro'
                    button.setToolTip(label);button.setAccessibleName(label)
                color=c['on'] if button in (self.start,self.add) else c['accent'] if key in ('home','plus') else c['text']
                button.setIcon(QIcon(self.icon(key,color)))
            self.logo.setPixmap(self.icon('logo',c['accent'],25))
        def persist(self):
            try:
                self.data.mkdir(parents=True,exist_ok=True);tmp=self.prefs.with_suffix('.tmp');tmp.write_text(json.dumps(self.config,ensure_ascii=False),encoding='utf-8');os.replace(tmp,self.prefs)
            except OSError as exc:QMessageBox.warning(self,'Downloader',str(exc))
        def settings_menu(self):
            menu=QMenu(self);menu.addAction('Collega yt-dlp.exe…',self.select_downloader);menu.addAction('Collega FFmpeg…',self.select_ffmpeg)
            for key,txt,default in [('playlist','Scarica anche playlist',False),('metadata','Conserva metadati compatibili',True),('cover','Salva copertina separata',False)]:
                action=menu.addAction(txt);action.setCheckable(True);action.setChecked(bool(self.config.get(key,default)));action.toggled.connect(lambda checked,k=key:self.set_pref(k,checked))
            menu.addAction('Informazioni',lambda:QMessageBox.information(self,'Downloader','yt-dlp: '+str(self.downloader or 'Non configurato')+'\nFFmpeg: '+str(self.ffmpeg or 'Non configurato')+'\n\nSolo audio YouTube scaricabile con autorizzazione.'))
            menu.exec(self.settings.mapToGlobal(QPoint(self.settings.width()-menu.sizeHint().width(),self.settings.height())))
        def set_pref(self,k,v):
            self.config[k]=v;self.persist()
        def select_downloader(self):
            path,_=QFileDialog.getOpenFileName(self,'Seleziona yt-dlp.exe','','yt-dlp (yt-dlp.exe yt-dlp)')
            if path and Path(path).name.lower() in ('yt-dlp','yt-dlp.exe'):
                self.downloader=path;self.config['downloader']=stored(path);self.persist()
        def select_ffmpeg(self):
            path,_=QFileDialog.getOpenFileName(self,'Seleziona ffmpeg.exe','','FFmpeg (ffmpeg.exe ffmpeg)')
            if path and Path(path).name.lower() in ('ffmpeg','ffmpeg.exe'):
                self.ffmpeg,self.ffprobe=engine_pair([Path(path).parent]);self.config['ffmpeg']=stored(Path(path).parent);self.persist()
        def choose_destination(self):
            path=QFileDialog.getExistingDirectory(self,'Cartella di destinazione',str(self.output or ''))
            if path:self.output=Path(path);self.destination.setText(path);self.destination.setToolTip(path);self.config['output']=stored(path);self.persist()
        def key_at(self,i):return self.table.item(i,1).data(Qt.ItemDataRole.UserRole)
        def index_for(self,key):return next((i for i in range(self.table.rowCount()) if self.table.item(i,1) and self.key_at(i)==key),-1)
        def checked(self):return [self.key_at(i) for i in range(self.table.rowCount()) if self.table.item(i,0) and self.table.item(i,0).checkState()==Qt.CheckState.Checked]
        def add_url(self):
            if self.running:return
            url=self.url.text().strip()
            if not url:return
            try:source,kind=source_kind(url)
            except ValueError as exc:QMessageBox.warning(self,'Downloader',str(exc));return
            if url in self.rows:self.table.selectRow(self.index_for(url));self.url.clear();return
            row={'url':url,'source':source,'format':'MP3','bitrate':'320 kbps','keep':False,'state':'Pronto','title':url}
            self.rows[url]=row;self.table.blockSignals(True);i=self.table.rowCount();self.table.insertRow(i)
            check=QTableWidgetItem();check.setFlags(Qt.ItemFlag.ItemIsEnabled|Qt.ItemFlag.ItemIsUserCheckable|Qt.ItemFlag.ItemIsSelectable);check.setCheckState(Qt.CheckState.Checked)
            name=QTableWidgetItem(row['title']);name.setData(Qt.ItemDataRole.UserRole,url);name.setToolTip(url)
            for j,item in enumerate([check,name,QTableWidgetItem(source),QTableWidgetItem(row['format']),QTableWidgetItem(row['state'])]):self.table.setItem(i,j,item)
            self.table.blockSignals(False);self.table.selectRow(i);self.url.clear();self.selection_changed();self.refresh()
            if self.downloader and self.ffmpeg:
                self.probes.put((url,self.downloader,self.ffmpeg,bool(self.config.get('playlist'))));self.start_probes()
        def start_probes(self):
            if self.probe_thread and self.probe_thread.is_alive():return
            def work():
                while True:
                    try:key,dl,ff,playlist=self.probes.get_nowait()
                    except queue.Empty:return
                    try:self.events.put(('title',key,identify(key,dl,ff,playlist),None))
                    except Exception as exc:self.events.put(('title',key,None,str(exc)))
            self.probe_thread=threading.Thread(target=work,daemon=True);self.probe_thread.start()
        def selection_changed(self,*_):
            if not hasattr(self,'fmt'):return
            i=self.table.currentRow();self.selected_key=self.key_at(i) if i>=0 and self.table.item(i,1) else None
            row=self.rows.get(self.selected_key,{})
            for control in (self.fmt,self.bitrate,self.keep):control.blockSignals(True)
            self.fmt.setCurrentText(row.get('format','MP3'));self.bitrate.setCurrentText(row.get('bitrate','320 kbps'));self.keep.setChecked(row.get('keep',False))
            for control in (self.fmt,self.bitrate,self.keep):control.blockSignals(False)
            self.refresh()
        def options_changed(self,*_):
            row=self.rows.get(self.selected_key)
            if row:
                row.update(format=self.fmt.currentText(),bitrate=self.bitrate.currentText(),keep=self.keep.isChecked())
                i=self.index_for(self.selected_key)
                if i>=0:self.table.blockSignals(True);self.table.item(i,3).setText(row['format']);self.table.blockSignals(False)
            self.refresh()
        def toggle_all(self,col):
            if col!=0 or self.running:return
            state=Qt.CheckState.Unchecked if len(self.checked())==self.table.rowCount() else Qt.CheckState.Checked
            self.table.blockSignals(True)
            for i in range(self.table.rowCount()):self.table.item(i,0).setCheckState(state)
            self.table.blockSignals(False);self.refresh()
        def remove_rows(self):
            if self.running:return
            self.table.blockSignals(True)
            for i in sorted({x.row() for x in self.table.selectedItems()},reverse=True):self.rows.pop(self.key_at(i),None);self.table.removeRow(i)
            self.table.blockSignals(False);self.selection_changed()
        def clear_rows(self):
            if self.running:return
            self.table.blockSignals(True);self.rows.clear();self.table.setRowCount(0);self.table.blockSignals(False);self.selection_changed()
        def refresh(self,*_):
            if not hasattr(self,'start'):return
            n=len(self.checked());self.count.setText('Coda · '+str(len(self.rows))+' file');self.start.setEnabled(bool(n) and not self.running);self.remove.setEnabled(bool(self.table.selectedItems()) and not self.running);self.clear.setEnabled(bool(self.rows) and not self.running)
            valid=self.selected_key in self.rows and not self.running;self.fmt.setEnabled(valid);self.bitrate.setEnabled(valid and self.fmt.currentText()=='MP3');self.keep.setEnabled(valid and self.fmt.currentText()=='MP3')
        def start_download(self):
            if self.running:return
            if not self.downloader:self.select_downloader()
            if not self.ffmpeg or not self.ffprobe:self.select_ffmpeg()
            if not self.downloader or not self.ffmpeg or not self.ffprobe:
                QMessageBox.warning(self,'Downloader','Collega yt-dlp.exe, ffmpeg.exe e ffprobe.exe (insieme nella cartella Engine).');return
            if not self.output:self.choose_destination()
            if not self.output:return
            jobs=[(k,dict(self.rows[k])) for k in self.checked()]
            if not jobs:return
            if QMessageBox.question(self,'Conferma download',f'Scaricare {len(jobs)} elementi autorizzati?\nDestinazione: {self.output}')!=QMessageBox.StandardButton.Yes:return
            self.running=True;self.stop.clear();self.progress.setRange(0,len(jobs));self.progress.setValue(0);self.progress.show();self.cancel.show();self.cancel.setEnabled(True);self.table.setEnabled(False)
            for control in self.mutable:control.setEnabled(False)
            self.refresh();engine=self.downloader;ff=self.ffmpeg;fp=self.ffprobe;out=self.output;cfg=dict(self.config);db=self.data/'Database'/'music.sqlite'
            def work():
                ok=bad=0
                for key,row in jobs:
                    if self.stop.is_set():break
                    self.events.put(('working',key,'Download…'))
                    try:
                        results=import_audio(key,out,row['format'],row['bitrate'],engine,ff,fp,keep=row['keep'],playlist=cfg.get('playlist',False),metadata=cfg.get('metadata',True),cover=cfg.get('cover',False),progress=lambda p,k=key:self.events.put(('working',k,p)),on_title=lambda title,k=key:self.events.put(('download_title',k,title)))
                        warnings=[]
                        for item in results:
                            try:register_import(db,item)
                            except Exception as exc:warnings.append(str(exc))
                        self.events.put(('result',key,True,'\n'.join(str(item[0]) for item in results+[]) + ('\nRegistro: '+ '; '.join(warnings) if warnings else '')));ok+=1
                    except Exception as exc:self.events.put(('result',key,False,str(exc)));bad+=1
                self.events.put(('finished',ok,bad,len(jobs)-ok-bad))
            self.worker=threading.Thread(target=work,daemon=False);self.worker.start()
        def request_stop(self):
            self.stop.set();self.cancel.setEnabled(False);self.status.setText('Interruzione dopo il download in corso…')
        def poll(self):
            while True:
                try:e=self.events.get_nowait()
                except queue.Empty:break
                if e[0]=='title':
                    _,key,title,error=e;i=self.index_for(key)
                    if i>=0 and title and not self.rows[key].get('download_title'):self.rows[key]['title']=title;self.table.item(i,1).setText(title)
                    elif i>=0 and error and not self.rows[key].get('download_title'):
                        self.table.item(i,1).setToolTip(key+'\n'+error)
                elif e[0]=='download_title':
                    _,key,title=e;i=self.index_for(key)
                    if i>=0 and title:
                        self.rows[key].update(title=title,download_title=True)
                        self.table.item(i,1).setText(title)
                        self.table.item(i,1).setToolTip(title+'\n'+key)
                        self.status.setText('Download · '+title)
                elif e[0]=='working':
                    _,key,msg=e;i=self.index_for(key)
                    if i>=0:self.table.item(i,4).setText(msg);self.status.setText(msg+' · '+self.rows[key]['title'])
                elif e[0]=='result':
                    _,key,ok,msg=e;i=self.index_for(key)
                    if i>=0:
                        self.table.item(i,4).setText('Completato' if ok else 'Errore');self.table.item(i,4).setToolTip(msg)
                        if ok:self.table.item(i,1).setToolTip(self.rows[key]['title']+'\nFile salvati:\n'+msg)
                    self.progress.setValue(self.progress.value()+1)
                    if not ok:self.status.setText(msg[:240]);self.status.setToolTip(msg)
                elif e[0]=='finished':
                    _,ok,bad,left=e;self.running=False;self.cancel.hide();self.table.setEnabled(True)
                    for control in self.mutable:control.setEnabled(True)
                    self.status.setText(f'Completati: {ok} · Errori: {bad} · Non elaborati: {left}'+(' · Passa il mouse su Errore per i dettagli.' if bad else ''));self.refresh()
            if not self.probes.empty():self.start_probes()
        def close_downloader(self):
            if self.running:self.request_stop()
    return Page()
