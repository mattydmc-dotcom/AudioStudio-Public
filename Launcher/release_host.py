"""AudioStudio Carbon — Release Organizer, based on the existing naming rules."""
from pathlib import Path
import datetime,json,os,re,queue,shutil,subprocess,threading,uuid,sqlite3,tempfile,hashlib
from converter_host import engine_pair,size_text,NO_WINDOW

AUDIO={'.mp3','.wav','.flac','.m4a','.aac','.aiff','.aif','.ogg','.opus'}
IMAGES={'.jpg','.jpeg','.png','.webp'}
YEAR=datetime.date.today().year
def validate_name(name):
    if not name or name in ('.','..') or name.endswith((' ','.')) or re.search(r'[<>:"/\\|?*\x00-\x1f]',name):
        raise ValueError(f'Nome Windows non valido: {name}')
    if re.fullmatch(r'CON|PRN|AUX|NUL|CONIN\$|CONOUT\$|COM[1-9¹²³]|LPT[1-9¹²³]',name.split('.')[0].rstrip(' ').upper()) or len(name.encode('utf-16-le'))//2>255:
        raise ValueError(f'Nome Windows riservato o troppo lungo: {name}')
    return name

def clean(s):
    s=re.sub(r'\s*&\s*',' And ',str(s).strip())
    s=re.sub(r'[<>:"/\\|?*\x00-\x1f]','_',s)
    s=re.sub(r'\s+','_',s).strip(' ._')
    if not s:raise ValueError('Campo vuoto')
    return s

def split_title(s):
    m=re.search(r'\s*[_ ]?\(([^()]*)\)$',s)
    if m:return s[:m.start()].strip(),m[1]
    m=re.search(r'\s+(original mix|extended mix|club mix|radio edit|dub mix|instrumental mix)$',s,re.I)
    return (s[:m.start()],m[1]) if m else (s,'')

def priority(m):
    m=m.lower().replace('_',' ')
    for i,k in enumerate(('original mix','extended mix','club mix','remix','dub mix','instrumental','radio edit')):
        if k in m:return i
    return 7

def read_track(p,ffprobe):
    t={}
    if ffprobe:
        r=subprocess.run([ffprobe,'-v','error','-select_streams','a:0','-show_entries','stream=codec_type:stream_tags:format_tags','-of','json',str(p)],capture_output=True,creationflags=NO_WINDOW,timeout=15)
        if r.returncode==0:
            try:
                j=json.loads(r.stdout);t={k.lower():str(v) for k,v in j.get('format',{}).get('tags',{}).items()}
                for stream in j.get('streams',[]):
                    for k,v in stream.get('tags',{}).items():t.setdefault(k.lower(),str(v))
            except (ValueError,TypeError):pass
    filename=re.sub(r'^\d+[-_. ]+','',p.stem).replace('_',' ').strip()
    file_artist='';file_title=filename
    if ' - ' in filename:
        file_artist,file_title=filename.split(' - ',1)
    # Only recognize our own numbered release filename convention if it is unambiguous.
    elif re.match(r'^\d+[-_. ]+',p.stem) and filename.count('-')==1:
        file_artist,file_title=filename.split('-',1)
    file_title,file_mix=split_title(file_title.strip())
    artist=t.get('artist','').strip() or file_artist.strip()
    title,mix=split_title(t.get('title','').strip())
    if not title:title=file_title
    if not mix and file_mix and title.casefold()==file_title.casefold():mix=file_mix
    date=re.search(r'\b(\d{4})\b',t.get('date',t.get('year','')))
    return dict(artist=artist,album=t.get('album','').strip(),title=title,mix=mix,year=date.group(1) if date else '',album_artist=t.get('album_artist','').strip())

def missing_fields(artist,album,year,rows):
    fields=[]
    if not artist.strip():fields.append('Artista release')
    if not album.strip():fields.append('Release')
    if not re.fullmatch(r'\d{4}',year.strip()):fields.append('Anno')
    tracks=[p for p,r in rows if p.suffix.lower() in AUDIO and (not (str(r.get('title','')).strip() and str(r.get('mix','')).strip()) or (str(r.get('year','')).strip() and not re.fullmatch(r'\d{4}',str(r.get('year','')).strip())))]
    return fields,tracks

def suggested_year(kind,rows):
    if kind=='Promo':return str(datetime.date.today().year)
    years={r.get('year') for p,r in rows if p.suffix.lower() in AUDIO and re.fullmatch(r'\d{4}',str(r.get('year','')))}
    return next(iter(years)) if len(years)==1 else ''

def plan(artist,album,kind,year,rows,source='WEB'):
    if not re.fullmatch(r'\d{4}',str(year)):raise ValueError('Anno non valido.')
    name=validate_name(f'{clean(artist)}-{clean(album)}-{clean(kind)}-{year}-{clean(source)}')
    audio=[(p,r) for p,r in rows if p.suffix.lower() in AUDIO]
    images=[p for p,r in rows if p.suffix.lower() in IMAGES]
    if not audio:raise ValueError('Seleziona almeno un file audio.')
    if len(images)>1:raise ValueError('Seleziona una sola copertina.')
    mapping={}
    if images:mapping[images[0]]=validate_name('00-'+name.lower()+images[0].suffix.lower())
    for i,(p,r) in enumerate(sorted(audio,key=lambda x:priority(x[1].get('mix',''))),1):
        if not r.get('mix'):raise ValueError(f'Versione mancante: {p.name}. Modifica la traccia nel pannello laterale.')
        if not r.get('title'):raise ValueError(f'Titolo mancante: {p.name}.')
        mapping[p]=validate_name(f"{i:02d}-{clean(str(r.get('artist','')).strip() or artist)}-{clean(r['title'])}_({clean(r['mix'])}){p.suffix}".lower())
    if len({s.casefold() for s in mapping.values()})!=len(mapping):raise ValueError('Collisione nomi.')
    return name,mapping

def save_journal(p,d):
    p.parent.mkdir(parents=True,exist_ok=True);tmp=p.with_suffix('.tmp');tmp.write_text(json.dumps(d,ensure_ascii=False,indent=2),encoding='utf-8');os.replace(tmp,p)

def move(a,b):
    if a==b:return
    if b.exists() or b.is_symlink():raise FileExistsError(str(b))
    a.rename(b)

def rollback(p,d=None):
    p=Path(p);d=d or json.loads(p.read_text(encoding='utf-8'))
    if d['state']=='undone':return
    if d.get('tag_state')=='pending':
        for item in d.get('tag_backups',[]):
            target=Path(item['target']);backup=Path(item['backup'])
            if not backup.is_file():continue
            if not target.is_file():raise RuntimeError('File mancante durante il ripristino tag: '+str(target))
            current=file_hash(target)
            if current==item['before']:continue
            if current!=item['after']:raise RuntimeError('File modificato successivamente: '+str(target))
            if file_hash(backup)!=item['before']:raise RuntimeError('Backup non integro: '+str(backup))
            with tempfile.TemporaryDirectory(dir=target.parent) as tmp:
                q=Path(tmp)/target.name;shutil.copy2(backup,q);os.replace(q,target)
        d['tag_state']='restored';save_journal(p,d)
    if d['pending'] is not None:
        a,b=map(Path,d['steps'][d['pending']])
        if not a.exists() and b.exists():d['done']=d['pending']+1
        elif not a.exists() or b.exists():raise RuntimeError('Stato ambiguo: '+str(p))
        d['pending']=None;save_journal(p,d)
    while d['done']:
        a,b=map(Path,d['steps'][d['done']-1]);move(b,a);d['done']-=1;save_journal(p,d)
    d['state']='undone';save_journal(p,d)

def rename_release(folder,name,mapping,root):
    f=Path(folder).resolve();dest=f.parent/validate_name(name)
    if not f.is_dir() or f==f.parent:raise ValueError('Cartella non valida.')
    if dest!=f and dest.exists() and not os.path.samefile(f,dest):raise FileExistsError(str(dest))
    children=list(f.iterdir())
    if any(p.is_symlink() for p in children):raise ValueError('Link simbolico non supportato.')
    if any(p.parent!=f or not p.is_file() for p in mapping):raise ValueError('File non valido.')
    if len({mapping.get(p,p.name).casefold() for p in children})!=len(children):raise ValueError('Collisione con file già presenti.')
    changes=[(p,validate_name(b)) for p,b in mapping.items() if p.name!=b]
    steps=[(str(p),str(f/('.audiostudio-'+uuid.uuid4().hex))) for p,b in changes]
    steps.extend([(tmp,str(f/b)) for (_,b),(_,tmp) in zip(changes,steps[:])])
    if f!=dest:
        tmp=f.parent/('.audiostudio-'+uuid.uuid4().hex);steps.extend([(str(f),str(tmp)),(str(tmp),str(dest))])
    journal=Path(root)/(uuid.uuid4().hex+'.json');d={'steps':steps,'done':0,'state':'running','pending':None};save_journal(journal,d)
    try:
        for i,(a,b) in enumerate(steps):
            d['pending']=i;save_journal(journal,d);move(Path(a),Path(b));d['done']=i+1;d['pending']=None;save_journal(journal,d)
        d['state']='complete';save_journal(journal,d)
    except Exception:rollback(journal,d);raise
    return dest,journal

def copy_release(out,name,mapping,replacements=None):
    replacements=replacements or {}
    dest=Path(out)/validate_name(name);dest.mkdir(exist_ok=False)
    try:
        for p,n in mapping.items():
            if not p.is_file() or p.is_symlink():raise ValueError('File non valido: '+str(p))
            with (dest/validate_name(n)).open('xb') as f,replacements.get(p,p).open('rb') as src:shutil.copyfileobj(src,f)
            shutil.copystat(p,dest/n)
    except Exception:shutil.rmtree(dest);raise
    return dest

def file_hash(p):
    h=hashlib.sha256()
    with Path(p).open('rb') as f:
        for chunk in iter(lambda:f.read(1024*1024),b''):h.update(chunk)
    return h.hexdigest()

def raw_tags(p,ffprobe):
    r=subprocess.run([ffprobe,'-v','error','-select_streams','a:0','-show_entries','stream_tags:format_tags','-of','json',str(p)],capture_output=True,creationflags=NO_WINDOW,timeout=30)
    if r.returncode:raise ValueError('Metadati non leggibili: '+str(p))
    j=json.loads(r.stdout);tags={k.lower():str(v) for k,v in j.get('format',{}).get('tags',{}).items()}
    for stream in j.get('streams',[]):
        for k,v in stream.get('tags',{}).items():tags.setdefault(k.lower(),str(v))
    return tags

def audio_hash(p,ffmpeg):
    r=subprocess.run([ffmpeg,'-nostdin','-v','error','-i',str(p),'-map','0:a','-c:a','copy','-f','streamhash','-hash','sha256','-'],capture_output=True,creationflags=NO_WINDOW)
    if r.returncode or not r.stdout.strip():raise RuntimeError('Impossibile verificare il flusso audio: '+str(p))
    return r.stdout.strip()

def desired_tags(row,artist,album,year,existing):
    track_year=str(row.get('year','')).strip() or year
    if not re.fullmatch(r'\d{4}',track_year):raise ValueError('Anno traccia non valido.')
    date=existing.get('date',existing.get('year',''))
    # Retain an existing full release date if its year was not changed.
    if not re.match(r'^'+re.escape(track_year)+r'(?:\b|$)',date):date=track_year
    return {'artist':str(row.get('artist','')).strip() or artist.strip(),
            'title':str(row['title']).strip()+' ('+str(row['mix']).strip()+')',
            'album':album.strip(),'date':date}

def stage_tags(p,q,fields,ffmpeg,ffprobe):
    before=raw_tags(p,ffprobe)
    def matched(tags):
        return all(tags.get(k,tags.get('year','') if k=='date' else '')==v for k,v in fields.items())
    if matched(before):return False
    cmd=[ffmpeg,'-nostdin','-v','error','-i',str(p),'-map','0','-c','copy','-map_metadata','0','-map_chapters','0']
    for k,v in fields.items():cmd+=['-metadata',k+'='+v]
    r=subprocess.run(cmd+[str(q)],capture_output=True,creationflags=NO_WINDOW)
    if r.returncode:raise RuntimeError('Tag non salvabili: '+p.name+' · '+r.stderr.decode(errors='replace')[-350:])
    actual=raw_tags(q,ffprobe)
    if not matched(actual):raise RuntimeError('Formato non compatibile con i tag richiesti: '+p.name+'. Nessun file modificato.')
    if audio_hash(p,ffmpeg)!=audio_hash(q,ffmpeg):raise RuntimeError('Verifica audio non riuscita: '+p.name+'. Nessun file modificato.')
    shutil.copystat(p,q)
    return True

def organize_with_tags(action,out,name,mapping,folder,records,artist,album,year,ffmpeg,ffprobe,journal_root):
    if not ffmpeg or not ffprobe:raise ValueError('FFmpeg e FFprobe necessari per aggiornare i tag.')
    with tempfile.TemporaryDirectory(dir=out) as tmp:
        staged={}
        # Stage and verify ALL changed tracks before touching the original folder.
        for i,p in enumerate(mapping):
            if p.suffix.lower() not in AUDIO:continue
            if p.is_symlink() or not p.is_file():raise ValueError('File non valido: '+str(p))
            fields=desired_tags(records[p],artist,album,year,raw_tags(p,ffprobe))
            q=Path(tmp)/(str(i)+p.suffix)
            if stage_tags(p,q,fields,ffmpeg,ffprobe):staged[p]=q
        if action=='copy':return copy_release(out,name,mapping,staged),None
        dest,journal=rename_release(folder,name,mapping,journal_root)
        if not staged:return dest,journal
        try:
            d=json.loads(journal.read_text(encoding='utf-8'));backup_root=journal.parent/(journal.stem+'-audio');backup_root.mkdir(exist_ok=False)
            d['tag_state']='pending';d['tag_backups']=[]
            for i,(p,q) in enumerate(staged.items()):
                target=dest/mapping[p]
                d['tag_backups'].append({'target':str(target),'backup':str(backup_root/(str(i)+p.suffix)),'before':file_hash(target),'after':file_hash(q)})
            save_journal(journal,d)
            for item,(_,q) in zip(d['tag_backups'],staged.items()):
                target=Path(item['target']);backup=Path(item['backup'])
                if file_hash(target)!=item['before']:raise RuntimeError('File modificato durante l’organizzazione: '+str(target))
                temp_backup=backup.with_suffix(backup.suffix+'.tmp')
                shutil.copy2(target,temp_backup)
                if file_hash(temp_backup)!=item['before']:raise RuntimeError('Backup non integro: '+str(target))
                os.replace(temp_backup,backup);os.replace(q,target)
            return dest,journal
        except Exception:
            rollback(journal)
            raise

def sync_catalog(journal,db):
    """Same reconciliation as legacy integration.py; only existing tracks paths."""
    db=Path(db)
    if not db.is_file():return 0
    d=json.loads(Path(journal).read_text(encoding='utf-8'))
    if d['state'] not in ('complete','undone'):raise ValueError('Registro non concluso.')
    steps=[tuple(map(Path,x)) for x in d['steps']]
    if d['state']=='undone':steps=[(b,a) for a,b in reversed(steps)]
    with sqlite3.connect(db) as c:
        if not c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='tracks'").fetchone():return 0
        if 'path' not in {x[1] for x in c.execute('PRAGMA table_info(tracks)')}:return 0
        updates=[]
        for (old,) in c.execute('SELECT path FROM tracks'):
            if not old:continue
            new=Path(old)
            for a,b in steps:
                if new==a or a in new.parents:new=b/new.relative_to(a)
            if str(new)!=old and new.is_file():updates.append((old,str(new)))
        # Stage paths to handle renaming cycles, within one SQLite transaction.
        staged=[]
        for old,new in updates:
            tmp='pending:'+uuid.uuid4().hex;c.execute('UPDATE tracks SET path=? WHERE path=?',(tmp,old));staged.append((tmp,new))
        for tmp,new in staged:c.execute('UPDATE tracks SET path=? WHERE path=?',(new,tmp))
        return len(staged)

def batch_plan(folder,kind,source,manual_year,ffprobe):
    folder=Path(folder).resolve()
    if not folder.is_dir() or folder==folder.parent:raise ValueError('Cartella non valida.')
    children=list(folder.iterdir())
    if any(p.is_symlink() for p in children):raise ValueError('Link simbolico non supportato.')
    rows=[(p,read_track(p,ffprobe) if p.suffix.lower() in AUDIO else {}) for p in sorted(children) if p.is_file() and p.suffix.lower() in AUDIO|IMAGES]
    a={r.get('album_artist') or r.get('artist') for p,r in rows if p.suffix.lower() in AUDIO}
    b={r.get('album') for p,r in rows if p.suffix.lower() in AUDIO}
    if len(a)!=1 or len(b)!=1 or not all(a|b):raise ValueError('Dati ambigui o mancanti: apri la release singola.')
    year=manual_year.strip() or suggested_year('Originale' if kind.lower() in ('original','originale') else 'Promo',rows)
    name,mapping=plan(next(iter(a)),next(iter(b)),kind,year,rows,source)
    dest=folder.parent/name
    if dest.exists() and not os.path.samefile(folder,dest):raise ValueError('Destinazione esistente.')
    if len({mapping.get(p,p.name).casefold() for p in children})!=len(children):raise ValueError('Collisione nomi.')
    return name,mapping

def write_mp3_tags(source,dest,fields,ffmpeg):
    source=Path(source);dest=Path(dest)
    if dest.exists():raise FileExistsError(str(dest))
    if source.suffix.lower()!='.mp3' or dest.suffix.lower()!='.mp3':raise ValueError('Seleziona file MP3.')
    with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
        q=Path(tmp)/'tags.mp3'
        cmd=[ffmpeg,'-nostdin','-v','error','-i',str(source),'-map','0','-c','copy','-map_metadata','0']
        for k,v in fields.items():cmd+=['-metadata',k+'='+v]
        r=subprocess.run(cmd+[str(q)],capture_output=True,creationflags=NO_WINDOW)
        if r.returncode:raise RuntimeError(r.stderr.decode(errors='replace')[-700:])
        try:
            with dest.open('xb') as f:
                try:
                    with q.open('rb') as src:shutil.copyfileobj(src,f)
                except Exception:f.close();dest.unlink();raise
        except FileExistsError:raise

def mount(host,on_home,light,on_theme,*,engine_folders=(),data_dir=None):
    from PySide6.QtCore import Qt,QTimer,QSize,QByteArray,QPoint
    from PySide6.QtGui import QIcon,QPixmap,QPainter,QColor
    from PySide6.QtSvg import QSvgRenderer
    from PySide6.QtWidgets import (QWidget,QVBoxLayout,QHBoxLayout,QGridLayout,QLabel,QPushButton,QFrame,QTableWidget,QTableWidgetItem,QHeaderView,QComboBox,QLineEdit,QFileDialog,QMessageBox,QMenu,QAbstractItemView,QTreeWidget,QTreeWidgetItem,QDialog,QDialogButtonBox,QPlainTextEdit,QListWidget,QInputDialog,QScrollArea)
    icons={'logo':'M3 10v4M7 6v12M11 2v20M15 5v14M19 9v6','home':'M3 10l9-7 9 7M5 9v12h14V9M9 21v-7h6v7','folder':'M3 5h7l3 3h8v12H3z','plus':'M12 4v16M4 12h16','remove':'M6 6l12 12M18 6L6 18','trash':'M4 6h16M9 6V3h6v3M6 6l1 15h10l1-15M10 10v7m4-7v7','convert':'M20 7a8 8 0 0 0-14-2L3 8m0-5v5h5M4 17a8 8 0 0 0 14 2l3-3m0 5v-5h-5','settings':'M12 2v3m0 14v3M2 12h3m14 0h3M5 5l2 2m10 10 2 2M5 19l2-2M17 7l2-2M16 12a4 4 0 1 1-8 0 4 4 0 0 1 8 0','file':'M5 3h9l5 5v13H5zM14 3v6h5M8 14v3m3-5v7m3-6v4','info':'M12 2a10 10 0 1 0 0 20 10 10 0 0 0 0-20M12 11v6m0-10v.1','play':'M8 5l12 7-12 7z','pause':'M9 5v14m6-14v14'}
    class Page(QWidget):
        def __init__(self):
            super().__init__(host);self.setAcceptDrops(True);self.light=light;self.rows={};self.events=queue.Queue();self.running=False;self.icon_buttons=[];self.output=None;self.folder=None;self.current_plan=None;self.year_manual=False;self.active_track=None
            self.data=Path(data_dir or Path(__file__).parent/'DATA');self.journals=self.data/'rename_history'
            self.ffmpeg,self.ffprobe=engine_pair(engine_folders)
            if not self.ffprobe:
                try:self.ffmpeg,self.ffprobe=engine_pair([json.loads((self.data/'converter-settings.json').read_text()).get('engine')])
                except (OSError,ValueError,AttributeError):pass
            outer=QVBoxLayout(self);outer.setContentsMargins(0,0,0,0);outer.setSpacing(0)
            header=QFrame();header.setObjectName('releaseHeader');h=QHBoxLayout(header);h.setContentsMargins(20,8,20,8);h.setSpacing(12)
            self.logo=QLabel();self.logo.setFixedSize(26,30);h.addWidget(self.logo);h.addWidget(self.separator())
            brand=QLabel('AudioStudio');brand.setObjectName('releaseBrand');h.addWidget(brand);h.addWidget(self.separator())
            name=QLabel('Release Organizer');name.setObjectName('releaseName');h.addWidget(name);h.addWidget(self.separator())
            h.addWidget(self.button('','home',on_home,tooltip='Torna alla Home'));h.addStretch();self.settings=self.button('','settings',self.settings_menu,tooltip='Impostazioni');h.addWidget(self.settings);outer.addWidget(header)
            body=QWidget();v=QVBoxLayout(body);v.setContentsMargins(20,16,20,16);v.setSpacing(12)
            title=QLabel('Organizza release');title.setObjectName('releaseTitle');v.addWidget(title)
            a=QHBoxLayout();self.add_file=self.button('Aggiungi file','plus',self.add_files);self.add_file.setObjectName('releaseOutline');a.addWidget(self.add_file);self.add_dir=self.button('Aggiungi cartella','folder',self.add_folder);a.addWidget(self.add_dir);a.addStretch();v.addLayout(a)
            columns=QHBoxLayout();columns.setSpacing(12);left=QVBoxLayout();left.setSpacing(12)
            panel=QFrame();panel.setObjectName('releasePanel');l=QVBoxLayout(panel);l.setContentsMargins(12,10,12,10)
            bar=QHBoxLayout();self.count=QLabel('0 file');self.count.setObjectName('releaseSection');bar.addWidget(self.count);bar.addStretch();self.remove=self.button('Rimuovi selezione','remove',self.remove_rows);self.clear=self.button('Svuota','trash',self.clear_rows);bar.addWidget(self.remove);bar.addWidget(self.clear);l.addLayout(bar)
            self.table=QTableWidget(0,7);self.table.setObjectName('releaseTable');self.table.setHorizontalHeaderLabels(['☑','File','Artista','Titolo','Versione / mix','Anno','Stato'])
            self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows);self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers);self.table.setAlternatingRowColors(True);self.table.verticalHeader().hide();self.table.verticalHeader().setDefaultSectionSize(34)
            hh=self.table.horizontalHeader();hh.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents);hh.setSectionResizeMode(1,QHeaderView.ResizeMode.Stretch);hh.setSectionResizeMode(2,QHeaderView.ResizeMode.Stretch);hh.setSectionResizeMode(3,QHeaderView.ResizeMode.Stretch);hh.setSectionResizeMode(4,QHeaderView.ResizeMode.Stretch);hh.sectionClicked.connect(self.toggle_all)
            self.table.itemChanged.connect(self.refresh);self.table.itemSelectionChanged.connect(self.refresh);self.table.currentCellChanged.connect(self.track_selected);self.table.cellDoubleClicked.connect(self.focus_track);l.addWidget(self.table,1);left.addWidget(panel,3)
            preview=QFrame();preview.setObjectName('releasePanel');cl=QVBoxLayout(preview);cl.setContentsMargins(12,10,12,10);lab=QLabel('Anteprima struttura');lab.setObjectName('releaseSection');cl.addWidget(lab)
            self.tree=QTreeWidget();self.tree.setHeaderHidden(True);self.tree.setRootIsDecorated(True);self.tree.setHorizontalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel);cl.addWidget(self.tree,1);left.addWidget(preview,3);columns.addLayout(left,7)
            right_column=QWidget();right_column.setObjectName('releaseRight');right_stack=QVBoxLayout(right_column);right_stack.setContentsMargins(0,0,0,0);right_stack.setSpacing(12)
            right=QFrame();right.setObjectName('releasePanel');r=QVBoxLayout(right);r.setContentsMargins(13,10,13,10);r.setSpacing(8)
            lab=QLabel('Dati release');lab.setObjectName('releaseAccentSection');r.addWidget(lab)
            grid=QGridLayout();self.artist=QLineEdit();self.album=QLineEdit();self.kind=QComboBox();self.kind.addItems(['Promo','Originale']);self.year=QLineEdit(str(YEAR));self.year.setMaxLength(4);self.year.setToolTip('Anno suggerito automaticamente, sempre modificabile');self.year.textEdited.connect(self.mark_year_manual)
            for i,(label,control) in enumerate([('Artista release',self.artist),('Release',self.album),('Tipo',self.kind),('Anno release',self.year)]):grid.addWidget(QLabel(label),i,0);grid.addWidget(control,i,1)
            r.addLayout(grid);rule=QFrame();rule.setObjectName('releaseRule');rule.setFixedHeight(1);r.addWidget(rule)
            row=QHBoxLayout();row.addWidget(QLabel('Destinazione'));self.destination=QLineEdit('Cartella originale');self.destination.setReadOnly(True);row.addWidget(self.destination,1);self.choose_dest=self.button('','folder',self.choose_destination,tooltip='Scegli destinazione');row.addWidget(self.choose_dest);r.addLayout(row)
            self.original=QPushButton('Usa cartella originale');self.original.clicked.connect(self.reset_destination);r.addWidget(self.original);self.original.hide()
            self.mode=QLabel();self.mode.setWordWrap(True);self.mode.setObjectName('releaseMuted');r.addWidget(self.mode);right_stack.addWidget(right)
            track=QFrame();track.setObjectName('releasePanel');tr=QVBoxLayout(track);tr.setContentsMargins(13,10,13,10);tr.setSpacing(8)
            lab=QLabel('Traccia selezionata');lab.setObjectName('releaseAccentSection');tr.addWidget(lab)
            self.track_name=QLabel('Seleziona una traccia');self.track_name.setObjectName('releaseMuted');self.track_name.setWordWrap(True);tr.addWidget(self.track_name)
            tg=QGridLayout();tg.setHorizontalSpacing(8);tg.setVerticalSpacing(8);self.track_fields={}
            for n,(key,label) in enumerate([('artist','Artista'),('title','Titolo'),('mix','Versione / mix'),('year','Anno')]):
                edit=QLineEdit();edit.setEnabled(False);edit.setObjectName('releaseTrackEdit');edit.setPlaceholderText('Da completare')
                if key=='year':edit.setMaxLength(4)
                edit.textEdited.connect(lambda value,key=key:self.track_changed(key,value))
                tg.addWidget(QLabel(label),n,0);tg.addWidget(edit,n,1);self.track_fields[key]=edit
            tr.addLayout(tg);tr.addStretch();right_stack.addWidget(track,1)
            scroll=QScrollArea();scroll.setWidgetResizable(True);scroll.setFrameShape(QFrame.Shape.NoFrame);scroll.setMinimumWidth(335);scroll.setMaximumWidth(402);scroll.setWidget(right_column);columns.addWidget(scroll,3);v.addLayout(columns,1);outer.addWidget(body,1)
            footer=QFrame();footer.setObjectName('releaseFooter');f=QHBoxLayout(footer);f.setContentsMargins(20,10,20,10);self.status=QLabel('Aggiungi file o una cartella');self.status.setWordWrap(True);f.addWidget(self.status,1)
            self.start=self.button('Organizza release','convert',self.organize);self.start.setObjectName('releasePrimary');f.addWidget(self.start);outer.addWidget(footer)
            self.mutable=[self.add_file,self.add_dir,self.artist,self.album,self.kind,self.year,self.choose_dest,self.original,self.settings]
            for control in (self.artist,self.album,self.year):control.textChanged.connect(self.refresh)
            self.kind.currentTextChanged.connect(self.kind_changed)
            self.timer=QTimer(self);self.timer.timeout.connect(self.poll);self.timer.start(100);self.set_release_theme(light);self.refresh()
        def separator(self):
            s=QFrame();s.setObjectName('releaseRule');s.setFixedSize(1,24);return s
        def icon(self,key,color,size=19):
            svg=f'<svg xmlns="http://www.w3.org/2000/svg" width="{size}" height="{size}" viewBox="0 0 24 24"><path d="{icons[key]}" stroke="{color}" stroke-width="1.7" fill="none" stroke-linecap="round" stroke-linejoin="round"/></svg>'
            pix=QPixmap(size,size);pix.fill(Qt.GlobalColor.transparent)
            renderer=QSvgRenderer(QByteArray(svg.encode()));p=QPainter(pix);renderer.render(p);p.end();return pix
        def button(self,label,key,command,tooltip=''):
            b=QPushButton(label);b.setMinimumHeight(32);b.setIconSize(QSize(18,18));b.clicked.connect(command);b.setToolTip(tooltip or label)
            if not label:b.setFixedWidth(34)
            self.icon_buttons.append((b,key));return b
        def set_release_theme(self,light):
            self.light=light
            c=dict(bg='#F1F3F4',surface='#FFFFFF',line='#CCD4D8',text='#27343B',muted='#576B72',accent='#A12B50',on='#FFFFFF',selected='#F7DCE5',alt='#F7F9FA') if light else dict(bg='#15181C',surface='#202429',line='#343B44',text='#E8EBEE',muted='#A0A9B2',accent='#D990A0',on='#26171C',selected='#53313C',alt='#1B2025')
            self.setStyleSheet(f"""
            QWidget{{background:{c['bg']};color:{c['text']};font-size:13px;}}
            QFrame#releaseHeader{{border-bottom:1px solid {c['line']};}}
            QFrame#releaseFooter{{border-top:1px solid {c['line']};}}
            QLabel#releaseBrand{{font-size:18px;font-weight:500;}} QLabel#releaseName{{font-size:14px;color:{c['muted']};}}
            QLabel#releaseTitle{{font-size:23px;font-weight:500;}}
            QLabel#releaseSection{{font-size:16px;font-weight:500;}}
            QLabel#releaseAccentSection{{font-size:16px;font-weight:600;color:{c['accent']};}}
            QLabel#releaseMuted{{color:{c['muted']};}}
            QFrame#releasePanel{{background:{c['surface']};border:1px solid {c['line']};border-radius:8px;}}
            QFrame#releasePanel QLabel,QFrame#releasePanel QCheckBox{{background:transparent;}}
            QFrame#releasePanel QLabel#releaseAccentSection{{color:{c['accent']};font-weight:600;}}
            QFrame#releaseRule{{background:{c['line']};border:0;}}
            QPushButton{{background:{c['surface']};color:{c['text']};border:1px solid {c['line']};border-radius:5px;padding:5px 10px;}}
            QPushButton:hover{{background:{c['selected']};border-color:{c['accent']};}}
            QPushButton#releaseOutline{{border-color:{c['accent']};}}
            QPushButton#releasePrimary{{background:{c['accent']};color:{c['on']};font-weight:600;padding:7px 18px;}}
            QPushButton#releasePrimary:hover{{border:1px solid {c['text']};}}
            QPushButton:disabled,QPushButton#releasePrimary:disabled{{color:{c['muted']};background:{c['surface']};border-color:{c['line']};}}
            QComboBox,QLineEdit{{background:{c['bg']};padding:5px 7px;border:1px solid {c['line']};border-radius:4px;min-height:20px;}}
            QLineEdit:focus,QComboBox:focus{{border:1px solid {c['accent']};}}
            QLineEdit:disabled{{color:{c['muted']};}}
            QComboBox QAbstractItemView,QMenu{{background:{c['surface']};color:{c['text']};selection-background-color:{c['selected']};selection-color:{c['text']};border:1px solid {c['line']};}}
            QTableWidget#releaseTable{{background:{c['surface']};alternate-background-color:{c['alt']};border:0;gridline-color:{c['line']};selection-background-color:{c['selected']};selection-color:{c['text']};}}
            QHeaderView::section{{background:{c['surface']};color:{c['muted']};border:0;border-bottom:1px solid {c['line']};padding:6px;}}
            QTableWidget::item{{padding:3px;}}
            QTreeWidget{{background:{c['surface']};border:0;outline:0;selection-background-color:{c['selected']};}} QTreeWidget::item{{padding:5px;}}
            QProgressBar{{border:1px solid {c['line']};border-radius:4px;text-align:center;}}
            QProgressBar::chunk{{background:{c['accent']};}}
            """)
            for button,key in self.icon_buttons:
                color=c['on'] if button is self.start else c['accent'] if key in ('home','plus') else c['text']
                button.setIcon(QIcon(self.icon(key,color)))
            self.accent=c['accent'];self.fg=c['text']
            from PySide6.QtGui import QPalette
            palette=self.table.palette();palette.setColor(QPalette.ColorRole.Highlight,QColor(c['accent']));self.table.setPalette(palette)
            self.logo.setPixmap(self.icon('logo',c['accent'],25));self.refresh()
        def settings_menu(self):
            menu=QMenu(self);menu.addAction('Tema scuro' if self.light else 'Tema chiaro',on_theme);menu.addAction('Ripristina da registro…',self.undo);menu.addAction('Batch release…',self.batch_dialog);menu.addAction('Editor tag MP3…',self.tag_editor)
            menu.addAction('Informazioni',lambda:QMessageBox.information(self,'Release Organizer','Seleziona una traccia per modificare artista, titolo, versione e anno nel pannello laterale. I tag vengono aggiornati solo alla conferma, senza ricodifica. La rinomina in loco conserva un backup dei file modificati. La copia non modifica gli originali.'))
            menu.exec(self.settings.mapToGlobal(QPoint(self.settings.width()-menu.sizeHint().width(),self.settings.height())))
        def mark_year_manual(self,*_):
            self.year_manual=True
        def kind_changed(self,*_):
            if not self.year_manual:self.year.setText(suggested_year(self.kind.currentText(),self.rows.items()))
            self.refresh()
        def track_selected(self,*_):
            if hasattr(self,'track_fields'):self.sync_track_panel()
        def focus_track(self,*_):
            self.sync_track_panel()
            if self.active_track:self.track_fields['artist'].setFocus()
        def sync_track_panel(self):
            if not hasattr(self,'track_fields'):return
            i=self.table.currentRow()
            p=self.path_at(i) if i>=0 and self.table.item(i,1) is not None else None
            if p not in self.rows or p.suffix.lower() not in AUDIO or self.running:p=None
            self.active_track=p
            self.track_name.setText(p.name if p else 'Seleziona una traccia')
            self.track_name.setToolTip(str(p) if p else '')
            row=self.rows.get(p,{})
            for k,edit in self.track_fields.items():
                edit.setEnabled(p is not None)
                value=row.get(k,'')
                if edit.text()!=value:edit.setText(value)
                if k=='artist':edit.setPlaceholderText(self.artist.text() or 'Da completare')
                if k=='year':edit.setPlaceholderText(self.year.text() or 'Da completare')
        def track_changed(self,key,value):
            p=self.active_track
            if self.running or p not in self.rows:return
            self.rows[p][key]=value
            if key=='year' and self.kind.currentText()!='Promo' and not self.year_manual:
                self.year.setText(suggested_year(self.kind.currentText(),self.rows.items()))
            self.refresh()
        def add_files(self):
            paths,_=QFileDialog.getOpenFileNames(self,'Aggiungi file','','Audio e immagini ('+' '.join('*'+e for e in sorted(AUDIO|IMAGES))+')')
            if paths:self.add_paths(paths)
        def add_folder(self):
            p=QFileDialog.getExistingDirectory(self,'Aggiungi cartella release')
            if p:self.add_paths([p])
        def dragEnterEvent(self,e):
            if not self.running and e.mimeData().hasUrls():e.acceptProposedAction()
        def dropEvent(self,e):
            if not self.running:self.add_paths([u.toLocalFile() for u in e.mimeData().urls() if u.isLocalFile()]);e.acceptProposedAction()
        def add_paths(self,paths):
            if self.running:return
            paths=[Path(p) for p in paths]
            directories=[p for p in paths if p.is_dir() and not p.is_symlink()]
            if len(directories)>1 or (directories and len(paths)>1):
                QMessageBox.information(self,'Release Organizer','Organizza una release per volta. Seleziona una sola cartella.');return
            if directories:
                if self.rows and QMessageBox.question(self,'Nuova release','Sostituire la selezione corrente?')!=QMessageBox.StandardButton.Yes:return
                if self.rows:self.clear_rows()
                self.folder=directories[0].resolve();paths=sorted(self.folder.iterdir())
            self.table.blockSignals(True);jobs=[]
            for p in paths:
                if p.is_symlink() or not p.is_file() or p.suffix.lower() not in AUDIO|IMAGES:continue
                p=p.resolve()
                if p in self.rows:continue
                if self.folder and p.parent!=self.folder:self.folder=None
                i=self.table.rowCount();self.table.insertRow(i);check=QTableWidgetItem();check.setFlags(Qt.ItemFlag.ItemIsEnabled|Qt.ItemFlag.ItemIsUserCheckable|Qt.ItemFlag.ItemIsSelectable);check.setCheckState(Qt.CheckState.Checked)
                name=QTableWidgetItem(p.name);name.setData(Qt.ItemDataRole.UserRole,str(p));name.setToolTip(str(p));is_audio=p.suffix.lower() in AUDIO
                for j,item in enumerate([check,name,QTableWidgetItem(''),QTableWidgetItem(''),QTableWidgetItem(''),QTableWidgetItem(''),QTableWidgetItem('Analisi…' if is_audio else 'Copertina')]):self.table.setItem(i,j,item)
                self.rows[p]={}
                if is_audio:jobs.append(p)
            self.table.blockSignals(False)
            if jobs:
                self.set_busy(True);self.status.setText('Lettura metadati…')
                def work():
                    for p in jobs:
                        try:r=read_track(p,self.ffprobe);self.events.put(('track',p,r,None))
                        except Exception as exc:self.events.put(('track',p,{},str(exc)))
                    self.events.put(('loaded',))
                threading.Thread(target=work,daemon=False).start()
            else:self.refresh()
        def set_busy(self,yes):
            self.running=yes;self.table.setEnabled(not yes)
            for c in self.mutable:c.setEnabled(not yes)
            self.refresh()
        def path_at(self,i):return Path(self.table.item(i,1).data(Qt.ItemDataRole.UserRole))
        def index_for(self,p):return next((i for i in range(self.table.rowCount()) if self.table.item(i,1) and self.path_at(i)==p),-1)
        def checked(self):return [self.path_at(i) for i in range(self.table.rowCount()) if self.table.item(i,0) and self.table.item(i,0).checkState()==Qt.CheckState.Checked]
        def toggle_all(self,col):
            if col!=0 or self.running:return
            state=Qt.CheckState.Unchecked if len(self.checked())==self.table.rowCount() else Qt.CheckState.Checked
            self.table.blockSignals(True)
            for i in range(self.table.rowCount()):self.table.item(i,0).setCheckState(state)
            self.table.blockSignals(False);self.refresh()
        def remove_rows(self):
            if self.running:return
            self.table.blockSignals(True)
            for i in sorted({x.row() for x in self.table.selectedItems()},reverse=True):self.rows.pop(self.path_at(i),None);self.table.removeRow(i)
            self.table.blockSignals(False);self.refresh()
        def clear_rows(self):
            if self.running:return
            self.table.blockSignals(True);self.rows.clear();self.table.setRowCount(0);self.table.blockSignals(False);self.folder=None;self.year_manual=False;self.artist.clear();self.album.clear();self.kind.setCurrentText('Promo');self.year.setText(str(datetime.date.today().year));self.refresh()
        def choose_destination(self):
            p=QFileDialog.getExistingDirectory(self,'Destinazione',str(self.output or ''))
            if p:self.output=Path(p);self.destination.setText(str(p));self.original.show();self.refresh()
        def reset_destination(self):
            self.output=None;self.destination.setText('Cartella originale');self.original.hide();self.refresh()
        def output_mode(self,paths):
            # In-place only for explicitly imported whole release directories.
            if self.folder and not self.output and paths and all(p.parent==self.folder for p in paths):
                all_supported={p.resolve() for p in self.folder.iterdir() if p.is_file() and not p.is_symlink() and p.suffix.lower() in AUDIO|IMAGES}
                if set(paths)==all_supported:return 'rename',self.folder.parent
            if self.output:return 'copy',self.output
            parents={p.parent for p in paths}
            if len(parents)!=1:raise ValueError('File da cartelle diverse: scegli una destinazione.')
            return 'copy',next(iter(parents))
        def refresh(self,*_):
            if not hasattr(self,'start'):return
            self.count.setText(f'{len(self.rows)} file');self.remove.setEnabled(bool(self.table.selectedItems()) and not self.running);self.clear.setEnabled(bool(self.rows) and not self.running)
            self.current_plan=None;self.start.setEnabled(False);self.sync_track_panel();self.tree.clear()
            if self.running:return
            paths=self.checked()
            self.table.blockSignals(True)
            for i in range(self.table.rowCount()):
                p=self.path_at(i);r=self.rows[p];item=self.table.item(i,6)
                for j,k in enumerate(('artist','title','mix','year'),2):
                    value=r.get(k,'').strip() or (self.artist.text().strip() if k=='artist' and p.suffix.lower() in AUDIO else self.year.text().strip() if k=='year' and p.suffix.lower() in AUDIO else '');self.table.item(i,j).setText(value or '—');self.table.item(i,j).setToolTip(value)
                item.setText('Da completare' if p.suffix.lower() in AUDIO and (not r.get('mix') or not r.get('title') or not (r.get('artist') or self.artist.text().strip()) or (r.get('year','').strip() and not re.fullmatch(r'\d{4}',r['year'].strip()))) else 'Pronto' if p.suffix.lower() in AUDIO else 'Copertina')
                item.setToolTip('Seleziona la traccia per modificare i dati a destra' if p.suffix.lower() in AUDIO else '')
            self.table.blockSignals(False)
            if not paths:self.status.setText('Aggiungi file o una cartella');self.mode.clear();return
            fields,tracks=missing_fields(self.artist.text(),self.album.text(),self.year.text(),[(p,self.rows[p]) for p in paths])
            if fields or tracks:
                self.status.setText('Dati da completare: '+', '.join(fields+([str(len(tracks))+' tracce'] if tracks else [])));return
            try:
                action,out=self.output_mode(paths);self.mode.setText('Rinomina e tag · registro ripristino' if action=='rename' else 'Copia organizzata con tag aggiornati')
                name,mapping=plan(self.artist.text(),self.album.text(),'Promo' if self.kind.currentText()=='Promo' else 'Original',self.year.text().strip(),[(p,self.rows[p]) for p in paths])
                dest=out/name
                if dest.exists() and not (action=='rename' and self.folder and os.path.samefile(dest,self.folder)):raise ValueError('La cartella di destinazione esiste già.')
                if action=='rename' and any(p.is_symlink() for p in self.folder.iterdir()):raise ValueError('Link simbolico: rinomina non consentita.')
                if action=='rename' and len({mapping.get(p,p.name).casefold() for p in self.folder.iterdir()})!=len(list(self.folder.iterdir())):raise ValueError('Collisione con file non selezionato.')
                root=QTreeWidgetItem([name]);root.setIcon(0,QIcon(self.icon('folder',self.accent)));self.tree.addTopLevelItem(root)
                for p,n in mapping.items():
                    child=QTreeWidgetItem([n]);child.setIcon(0,QIcon(self.icon('file',self.fg)));child.setToolTip(0,str(p));root.addChild(child)
                root.setExpanded(True);self.current_plan=(action,out,name,mapping,self.folder);self.start.setEnabled(True);self.status.setText('Anteprima pronta')
            except (ValueError,OSError) as exc:self.status.setText(str(exc))
        def organize(self):
            self.refresh()
            if not self.current_plan:return
            action,out,name,mapping,folder=self.current_plan
            text=('Rinominare la cartella e aggiornare i tag dei file senza ricodifica? Verrà salvato un backup dei file modificati, ripristinabile dal registro.' if action=='rename' else 'Creare una copia organizzata con i tag aggiornati? Gli originali rimarranno invariati.')
            if QMessageBox.question(self,'Conferma organizzazione',text+'\n\n'+str(out/name))!=QMessageBox.StandardButton.Yes:return
            records={p:dict(self.rows[p]) for p in mapping};artist=self.artist.text();album=self.album.text();year=self.year.text().strip()
            self.set_busy(True);self.status.setText('Verifica e aggiornamento tag…')
            def work():
                try:
                    warning=None
                    dest,journal=organize_with_tags(action,out,name,mapping,folder,records,artist,album,year,self.ffmpeg,self.ffprobe,self.journals)
                    if journal:
                        try:sync_catalog(journal,self.data/'Database'/'music.sqlite')
                        except Exception as exc:warning=str(exc)
                    self.events.put(('done',dest,None,warning))
                except Exception as exc:self.events.put(('done',None,str(exc),None))
            threading.Thread(target=work,daemon=False).start()
        def undo(self):
            if self.running:return
            p,_=QFileDialog.getOpenFileName(self,'Registro di rinomina',str(self.journals),'Registro (*.json)')
            if not p:return
            try:
                journal=Path(p).resolve()
                if journal.parent!=self.journals.resolve():raise ValueError('Seleziona un registro creato da questa versione.')
                if QMessageBox.question(self,'Ripristina','Ripristinare i nomi originali e i tag salvati nel registro?')!=QMessageBox.StandardButton.Yes:return
                rollback(journal)
                try:sync_catalog(journal,self.data/'Database'/'music.sqlite')
                except Exception as exc:QMessageBox.warning(self,'Catalogo da sincronizzare',str(exc))
                self.clear_rows();self.status.setText('Rinomina ripristinata.')
            except Exception as exc:QMessageBox.warning(self,'Ripristina',str(exc))
        def tag_editor(self):
            if not self.ffmpeg or not self.ffprobe:
                QMessageBox.warning(self,'Editor tag MP3','Motore FFmpeg non disponibile.');return
            p,_=QFileDialog.getOpenFileName(self,'Scegli MP3','','MP3 (*.mp3)')
            if not p:return
            try:
                result=subprocess.run([self.ffprobe,'-v','error','-show_entries','format_tags','-of','json',p],capture_output=True,creationflags=NO_WINDOW,timeout=15)
                if result.returncode:raise ValueError('File non leggibile.')
                tags={k.lower():str(v) for k,v in json.loads(result.stdout).get('format',{}).get('tags',{}).items()}
            except Exception as exc:QMessageBox.warning(self,'Editor tag MP3',str(exc));return
            dlg=QDialog(self);dlg.setWindowTitle('Editor tag MP3 — salva copia');dlg.resize(490,320);v=QVBoxLayout(dlg);g=QGridLayout();edits={}
            for i,(key,label) in enumerate([('artist','Artista'),('album','Release'),('title','Titolo'),('date','Anno'),('genre','Genere'),('track','Traccia'),('TBPM','BPM')]):
                field=QLineEdit(tags.get(key.lower(),tags.get('bpm','') if key=='TBPM' else ''));edits[key]=field;g.addWidget(QLabel(label),i,0);g.addWidget(field,i,1)
            v.addLayout(g);buttons=QDialogButtonBox(QDialogButtonBox.StandardButton.Save|QDialogButtonBox.StandardButton.Cancel)
            def save():
                q,_=QFileDialog.getSaveFileName(dlg,'Salva nuova copia',str(Path(p).with_name(Path(p).stem+'_tag.mp3')),'MP3 (*.mp3)')
                if not q:return
                if Path(q).suffix.lower()!='.mp3':q+='.mp3'
                try:write_mp3_tags(p,q,{k:f.text().strip() for k,f in edits.items()},self.ffmpeg);dlg.accept()
                except Exception as exc:QMessageBox.warning(dlg,'Editor tag MP3',str(exc))
            buttons.accepted.connect(save);buttons.rejected.connect(dlg.reject);v.addWidget(buttons);dlg.exec()
        def batch_dialog(self):
            if self.running:return
            dlg=QDialog(self);dlg.setWindowTitle('Release Organizer — Batch');dlg.resize(820,570);v=QVBoxLayout(dlg)
            presets_path=self.data/'rename_presets.json';presets={'Promo WEB':{'kind':'Promo','source':'WEB'},'Original WEB':{'kind':'Original','source':'WEB'}}
            try:presets.update(json.loads(presets_path.read_text(encoding='utf-8')))
            except (OSError,ValueError,TypeError):pass
            row=QHBoxLayout();choice=QComboBox();choice.addItems(list(presets));row.addWidget(QLabel('Preset'));row.addWidget(choice,1);year=QLineEdit();year.setMaxLength(4);year.setPlaceholderText('Automatico');row.addWidget(QLabel('Anno'));row.addWidget(year)
            new=QPushButton('Nuovo preset');row.addWidget(new);v.addLayout(row)
            folders=QListWidget();v.addWidget(folders,1);out=QPlainTextEdit();out.setReadOnly(True);v.addWidget(out,2);plans=[]
            def reset(*_):plans.clear();apply.setEnabled(False);out.clear()
            def add(children=False):
                p=QFileDialog.getExistingDirectory(dlg,'Scegli cartella')
                if not p:return
                x=Path(p);existing={folders.item(i).text() for i in range(folders.count())}
                for f in (sorted(x.iterdir()) if children else [x]):
                    if f.is_dir() and not f.is_symlink() and str(f.resolve()) not in existing:folders.addItem(str(f.resolve()))
                reset()
            def preset():
                name,ok=QInputDialog.getText(dlg,'Preset','Nome')
                if not ok or not name.strip() or name in presets:return
                kind,ok=QInputDialog.getText(dlg,'Preset','Tipo release')
                if not ok or not kind.strip():return
                source,ok=QInputDialog.getText(dlg,'Preset','Sorgente')
                if not ok or not source.strip():return
                try:
                    presets[name]={'kind':clean(kind),'source':clean(source)};save_journal(presets_path,presets);choice.addItem(name);choice.setCurrentText(name)
                except Exception as exc:QMessageBox.warning(dlg,'Preset',str(exc))
            def preview():
                reset();preset=presets[choice.currentText()];targets=set()
                for i in range(folders.count()):
                    f=Path(folders.item(i).text())
                    try:
                        name,m=batch_plan(f,preset['kind'],preset['source'],year.text(),self.ffprobe)
                        target=str(f.parent/name).casefold()
                        if target in targets:raise ValueError('Collisione tra release.')
                        targets.add(target);plans.append((f,name,m));out.appendPlainText(str(f)+' → '+name+'\n'+'\n'.join('  '+p.name+' → '+n for p,n in m.items()))
                    except Exception as exc:out.appendPlainText('SALTATA '+str(f)+': '+str(exc))
                apply.setEnabled(bool(plans))
            def execute():
                if not plans:return
                if QMessageBox.question(dlg,'Conferma',f'Rinominare in loco {len(plans)} release con registro di ripristino?')!=QMessageBox.StandardButton.Yes:return
                for f,name,m in plans:
                    try:
                        dest,j=rename_release(f,name,m,self.journals);out.appendPlainText('OK '+str(dest))
                        try:sync_catalog(j,self.data/'Database'/'music.sqlite')
                        except Exception as exc:out.appendPlainText('Catalogo da sincronizzare: '+str(exc))
                    except Exception as exc:out.appendPlainText('ERRORE '+str(f)+': '+str(exc))
                plans.clear();apply.setEnabled(False)
            bar=QHBoxLayout()
            for title,fn in [('Aggiungi cartella',lambda:add()),('Importa sottocartelle',lambda:add(True)),('Svuota',lambda:(folders.clear(),reset())),('Anteprima',preview)]:
                btn=QPushButton(title);btn.clicked.connect(fn);bar.addWidget(btn)
            apply=QPushButton('Rinomina in loco');apply.setEnabled(False);apply.clicked.connect(execute);bar.addWidget(apply);v.addLayout(bar)
            choice.currentTextChanged.connect(reset);year.textChanged.connect(reset);new.clicked.connect(preset);dlg.exec()
        def poll(self):
            while True:
                try:e=self.events.get_nowait()
                except queue.Empty:break
                if e[0]=='track':
                    _,p,obj,error=e;self.rows[p]=obj
                    i=self.index_for(p)
                    if i>=0:self.table.item(i,6).setText('Errore' if error else 'Pronto')
                elif e[0]=='loaded':
                    records=[r for p,r in self.rows.items() if p.suffix.lower() in AUDIO]
                    artists={r.get('album_artist') or r.get('artist') for r in records if r.get('album_artist') or r.get('artist')}
                    albums={r.get('album') for r in records if r.get('album')}
                    if not self.artist.text() and len(artists)==1:self.artist.setText(next(iter(artists)))
                    if not self.album.text() and len(albums)==1:self.album.setText(next(iter(albums)))
                    if not self.album.text() and not albums and records:
                        titles={r.get('title') for r in records if r.get('title')}
                        if len(titles)==1:self.album.setText(next(iter(titles)))
                    if not self.year_manual:self.kind_changed()
                    self.set_busy(False)
                    if self.table.rowCount() and self.table.currentRow()<0:self.table.selectRow(0);self.sync_track_panel()
                elif e[0]=='done':
                    _,dest,error,warning=e;self.set_busy(False)
                    if error:QMessageBox.warning(self,'Release Organizer',error);self.status.setText('Operazione non completata.')
                    else:
                        self.clear_rows();self.status.setText('Release organizzata · '+str(dest));QMessageBox.information(self,'Release Organizer','Release organizzata:\n'+str(dest))
                        if warning:QMessageBox.warning(self,'Catalogo da sincronizzare',warning)
    return Page()

