"""Carbon view over the verified standalone Player source; no audio engine fork."""
from pathlib import Path
import hashlib
import importlib
import sys
import json

BASELINE = '11f6e7d5d9c9709afbf5383f2168b84c394db300'
SOURCES = {
    'player': 'a97d1417627c0d4c9a78a69e15bdbcf7df0c9b6d',
    'audio_engine': 'e9f9d7d5f979d7e21f78f57498a48fc69e9b1989',
    'waveform': 'b104a510e488fb44ce02a9406eabe7adacb8319f',
    'audio_tags': '83a16dcc38e2aa1fb2727a19c45f0b4a84261861',
    'preferences': 'e249f0f23e09e13260b9c4407a7d62a380b78550',
    'single_instance': '7983abf3c6dc2b6e5f8dcb71d3cb6eadf22967d4',
    'media_keys': 'a719c1030ca54def86abb3c2b31073f15033e010',
}
HERE = Path(__file__).resolve().parent

def _tag_text(value):
    """Decode text, including ID3 frames, MP4 bytes and ASF attributes."""
    if hasattr(value,'text'):value=value.text
    if isinstance(value,(tuple,list)):
        return next((v for item in value if (v:=_tag_text(item))), '')
    if hasattr(value,'value'):value=value.value
    if isinstance(value,bytes):value=value.decode('utf-8',errors='replace')
    return ' '.join(str(value).replace('\x00','').split()) if value is not None else ''

def label_from_tags(tags):
    if tags is None:return ''
    values={str(k).casefold():v for k,v in tags.items()}
    # Prefer the standard fields written by Music Library, then common aliases.
    for key in ('tpub','label','----:com.apple.itunes:label','txxx:label',
                'publisher','organization','organisation','©pub','wm/publisher',
                '----:com.apple.itunes:publisher','----:com.apple.itunes:organization',
                '----:com.apple.itunes:organisation','txxx:publisher','txxx:organization',
                'txxx:organisation','wm/label'):
        label=_tag_text(values.get(key))
        if label:return label
    return ''

def _riff_label(path):
    """Read legacy WAV INFO/IPUB without reading the audio samples."""
    with open(path,'rb') as f:
        h=f.read(12)
        if h[:4]!=b'RIFF' or h[8:12]!=b'WAVE':return ''
        end=min(8+int.from_bytes(h[4:8],'little'),Path(path).stat().st_size)
        while f.tell()+8<=end:
            h=f.read(8);size=int.from_bytes(h[4:8],'little');stop=f.tell()+size+size%2
            if stop>end:break
            if h[:4]==b'LIST' and size>=4 and f.read(4)==b'INFO':
                limit=f.tell()+size-4
                while f.tell()+8<=limit:
                    h=f.read(8);n=int.from_bytes(h[4:8],'little');next_chunk=f.tell()+n+n%2
                    if next_chunk>limit:break
                    if h[:4]==b'IPUB' and n<=65536:
                        raw=f.read(n).rstrip(b'\x00')
                        try:label=_tag_text(raw.decode('utf-8'))
                        except UnicodeDecodeError:label=_tag_text(raw.decode('cp1252',errors='replace'))
                        if label:return label
                    f.seek(next_chunk)
            f.seek(stop)
    return ''

def read_player_label(path):
    """Read the actual label/publisher, not the album or album artist."""
    from mutagen import File
    from mutagen.id3 import ID3
    try:
        audio=File(path)
        label=label_from_tags(getattr(audio,'tags',None))
        if label:return label
    except Exception:
        pass
    # Some raw AAC files carry an ID3 header even without native tags.
    if Path(path).suffix.lower()=='.aac':
        try:return label_from_tags(ID3(path))
        except Exception:return ''
    if Path(path).suffix.lower()=='.wav':
        try:return _riff_label(path)
        except (OSError,ValueError):pass
    return ''

def read_tags_with_label(path,reader):
    result=reader(path)
    result['label']=read_player_label(path)
    return result

def track_metadata_rows(mode,artist,title,label,details='',album=''):
    """Logical positions shared across both themes; optional rows collapse."""
    if mode=='mini':
        rows=[(38,15,artist,12,True),(53,18,title,15,False)]
        if label:rows.append((71,15,label,11,True))
    elif mode=='compact':
        rows=[(79,22,artist,16,True),(102,34,title,22,False)]
        y=137
        if label:rows.append((y,20,label,14,True));y+=22
        if details:rows.append((y,20,details,12,True))
    else:
        rows=[(125,38,artist,24,False),(165,48,title,33,False)]
        y=218
        if label:rows.append((y,31,label,20,True));y+=34
        if album:rows.append((y,28,album,17,True));y+=30
        if details:rows.append((y,29,details,18,True))
    return rows

def verify_source(source):
    source=Path(source).resolve()
    for name,expected in SOURCES.items():
        path=source/(name+'.py')
        if not path.is_file(): raise ValueError('Sorgente Player incompleto: '+path.name)
        raw=path.read_bytes().replace(b'\r\n',b'\n')
        if hashlib.sha1(f'blob {len(raw)}\0'.encode()+raw).hexdigest()!=expected:
            raise ValueError('Versione Player non compatibile: '+path.name+' (usa il commit '+BASELINE[:8]+').')
    return source

def allow_running_player_foreground(lock):
    # A user-initiated second launch can hand its Windows foreground permission
    # to the already-running instance. Windows remains the final arbiter.
    if sys.platform!='win32':return
    try:
        ok,pid,_host,_app=lock.getLockInfo()
        if ok and pid>0:
            import ctypes
            from ctypes import wintypes
            allow=ctypes.windll.user32.AllowSetForegroundWindow
            allow.argtypes=[wintypes.DWORD];allow.restype=wintypes.BOOL
            allow(int(pid))
    except (AttributeError,OSError,TypeError,ValueError):
        pass

def bring_player_forward(host):
    """Raise the existing player for an explicit open request, without pinning it."""
    from PySide6.QtCore import Qt
    if host.isMinimized():host.setWindowState(host.windowState() & ~Qt.WindowState.WindowMinimized)
    if not host.isVisible():host.show()
    host.raise_();host.activateWindow()
    if sys.platform!='win32':return
    try:
        import ctypes
        from ctypes import wintypes
        user=ctypes.windll.user32
        hwnd=int(host.winId())
        user.SetForegroundWindow.argtypes=[wintypes.HWND]
        user.SetForegroundWindow.restype=wintypes.BOOL
        user.GetForegroundWindow.restype=wintypes.HWND
        if user.SetForegroundWindow(hwnd) or user.GetForegroundWindow()==hwnd:return
        # Explorer may retain foreground rights despite the IPC hand-off.
        # Briefly lift the window in the z-order, then immediately restore
        # the user's original pin setting. No persistent always-on-top flag.
        pos=user.SetWindowPos
        pos.argtypes=[wintypes.HWND,wintypes.HWND,ctypes.c_int,ctypes.c_int,ctypes.c_int,ctypes.c_int,wintypes.UINT]
        pos.restype=wintypes.BOOL
        flags=0x0001|0x0002|0x0010|0x0040  # NOSIZE, NOMOVE, NOACTIVATE, SHOWWINDOW
        pinned=bool(host.windowFlags()&Qt.WindowStaysOnTopHint)
        lifted=pos(hwnd,-1,0,0,0,0,flags)
        try:
            user.SetForegroundWindow(hwnd)
        finally:
            if lifted and not pinned:pos(hwnd,-2,0,0,0,0,flags)
    except (AttributeError,OSError,TypeError,ValueError):
        pass

class ForwardedPlayer(RuntimeError):
    """The currently running player has accepted the request."""

def mount(source, host, on_home, light, on_theme, on_activate, *, on_layout=None, standalone=False, paths=(), on_register=None):
    source=verify_source(source)
    deps=HERE/'PlayerDeps'
    if deps.is_dir():sys.path.insert(0,str(deps))
    try:
        import mutagen, imageio_ffmpeg
    except ImportError as exc:
        raise ValueError('Mancano le dipendenze portable del Player. Chiudi la Home e avvia Prepara-Player.cmd una sola volta.') from exc
    from PySide6.QtCore import Qt, QRectF, QPointF, QTimer, QSize
    from PySide6.QtGui import QPainter,QColor,QPen,QFont,QPainterPath
    from PySide6.QtSvg import QSvgRenderer
    from PySide6.QtMultimedia import QMediaPlayer,QMediaMetaData
    from PySide6.QtWidgets import QApplication,QWidget,QMessageBox,QDialog,QVBoxLayout,QCheckBox,QDialogButtonBox,QMenu,QComboBox,QLabel,QPushButton
    for name in SOURCES:
        prev=sys.modules.get(name)
        if prev is not None and Path(getattr(prev,'__file__','')).resolve()!=source/(name+'.py'):
            raise ValueError('Modulo Player già caricato da un altro percorso: '+name)
    sys.path.insert(0,str(source))
    try:
        original=importlib.import_module('player')
        source_tags=importlib.import_module('audio_tags')
        # Reuse the existing background TagJob and its serial validation.
        # The verified source itself remains unchanged.
        original.read_tags=lambda path:read_tags_with_label(path,source_tags.read_tags)
        SingleInstance=importlib.import_module('single_instance').SingleInstance
        MediaKeys=importlib.import_module('media_keys').MediaKeys
    finally:sys.path.remove(str(source))
    app=QApplication.instance()
    instance=SingleInstance(app)
    try:
        allow_running_player_foreground(instance.lock)
        if not instance.start(list(paths)): raise ForwardedPlayer()
    except Exception:
        instance.deleteLater();raise
    icons={
        'home':'M3 10l9-7 9 7M5 9v12h14V9M9 21v-7h6v7',
        'folder':'M3 5h7l3 3h8v12H3z',
        'list':'M3 6h12M3 12h12M3 18h8M18 10l4 3-4 3z',
        'settings':'M12.22 2h-.44a2 2 0 0 0-2 2v.18a2 2 0 0 1-1 1.73l-.43.25a2 2 0 0 1-2 0l-.15-.08a2 2 0 0 0-2.73.73l-.22.38a2 2 0 0 0 .73 2.73l.15.09a2 2 0 0 1 1 1.73v.51a2 2 0 0 1-1 1.73l-.15.09a2 2 0 0 0-.73 2.73l.22.38a2 2 0 0 0 2.73.73l.15-.08a2 2 0 0 1 2 0l.43.25a2 2 0 0 1 1 1.73V20a2 2 0 0 0 2 2h.44a2 2 0 0 0 2-2v-.18a2 2 0 0 1 1-1.73l.43-.25a2 2 0 0 1 2 0l.15.08a2 2 0 0 0 2.73-.73l.22-.38a2 2 0 0 0-.73-2.73l-.15-.09a2 2 0 0 1-1-1.73v-.51a2 2 0 0 1 1-1.73l.15-.09a2 2 0 0 0 .73-2.73l-.22-.38a2 2 0 0 0-2.73-.73l-.15.08a2 2 0 0 1-2 0l-.43-.25a2 2 0 0 1-1-1.73V4a2 2 0 0 0-2-2z M15 12a3 3 0 1 1-6 0 3 3 0 0 1 6 0',
        'mode-full':'M8 3H3v5M16 3h5v5M3 16v5h5m8 0h5v-5 M7 7h10v10H7z',
        'mode-compact':'M4 3h16v18H4z M7 7h4v4H7z M13 7h4m-4 4h4M7 16h10',
        'mode-mini':'M2 8h20v8H2z M5 12h3m3-2 3 2-3 2z M17 12h2',
        'pin':'M16 3l5 5-4 1-3 4v3l-2 2-6-6 2-2h3l4-3 1-4M9 15l-6 6',
        'sun':'M12 2v3m0 14v3M2 12h3m14 0h3M5 5l2 2m10 10 2 2M5 19l2-2M17 7l2-2M16 12a4 4 0 1 1-8 0 4 4 0 0 1 8 0',
        'moon':'M21 14A9 9 0 0 1 10 3a9 9 0 1 0 11 11z',
        'shuffle':'M3 6h2c4 0 6 12 10 12h6m-4-4 4 4-4 4M3 18h2c4 0 6-12 10-12h6m-4-4 4 4-4 4',
        'prev':'M4 5v14M19 5 7 12l12 7z','next':'M20 5v14M5 5l12 7-12 7z',
        'play':'M8 5l12 7-12 7z','pause':'M9 5v14M15 5v14',
        'back':'M4 10V4m0 6h6M4 10a9 9 0 1 1 13 10', 'forward':'M20 10V4m0 6h-6M20 10a9 9 0 1 0-13 10',
        'repeat':'M20 7H7a4 4 0 0 0-4 4m13-8 4 4-4 4M4 17h13a4 4 0 0 0 4-4m-13 8-4-4 4-4',
        'volume':'M3 9h4l5-4v14l-5-4H3zM15 8a6 6 0 0 1 0 8m3-11a10 10 0 0 1 0 14',
        'note':'M10 19V5l10-2v14M10 19a3 2 0 1 1-6 0 3 2 0 0 1 6 0M20 17a3 2 0 1 1-6 0 3 2 0 0 1 6 0',
        'logo':'M3 10v4M7 6v12M11 2v20M15 5v14M19 9v6',
        'plus':'M12 4v16M4 12h16',
    }
    class CarbonPlayer(original.Player):
        def __init__(self):
            settings=HERE/'DATA'/'player-settings.json';settings.parent.mkdir(parents=True,exist_ok=True)
            super().__init__(settings_path=settings)
            self.light=light;self.hits={};self.row_hits={};self.ready=False
            self.mode='mini' if standalone and self.preferences.get('mini_on_start') else 'compact'
            self.playlist_region=None
            self.setParent(host);self.setWindowFlags(Qt.WindowType.Widget)
            self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground,False)
            self.mini=False;self.setMinimumSize(0,0);self.setMaximumSize(16777215,16777215)
            self.setMouseTracking(True);self.renderers={};self.pointer_action=None;self.ready=True
        def toggle_mini(self):
            if getattr(self,'ready',False):self.set_mode('compact' if self.mode=='mini' else 'mini')
        def logical_size(self):
            if self.mode=='mini':return 420,150
            if self.mode=='compact':return 520,650 if self.playlist_visible else 440
            return 1260,740
        def set_mode(self,mode):
            if mode not in ('full','compact','mini'):return
            self.mode=mode;self.hits={};self.row_hits={};self.pointer_action=None;self.drag_row=None
            if on_layout:on_layout(self)
            self.update()
        def set_player_theme(self,light):self.light=light;self.update()
        def colors(self):
            return dict(bg='#F1F3F4',surface='#FFFFFF',line='#CCD4D8',text='#27343B',muted='#576B72',accent='#26784E',wave='#B5BEC5',selected='#DFEBE4') if self.light else dict(bg='#15181C',surface='#202429',line='#343B44',text='#E8EBEE',muted='#A0A9B2',accent='#A4C5B0',wave='#59636F',selected='#283D35')
        def toggle_playlist(self):
            if self.mode=='mini':
                self.playlist_visible=True;self.set_mode('compact');return
            self.playlist_visible=not self.playlist_visible
            if on_layout and self.mode=='compact':on_layout(self)
            self.update()
        def toggle_pin(self):
            self.pinned=not self.pinned
            if on_layout:on_layout(self)
            self.persist_preferences();self.update()
        def show_settings(self):
            d=QDialog(self);d.setWindowTitle('AudioStudio Player · Impostazioni');v=QVBoxLayout(d);checks={}
            c=self.colors()
            d.setStyleSheet(f"QDialog{{background:{c['bg']};color:{c['text']};}} QLabel,QCheckBox{{color:{c['text']};}} QPushButton{{color:{c['text']};background:{c['surface']};border:1px solid {c['line']};border-radius:5px;padding:8px;}}")
            for k,label in [('autoplay','Riproduci automaticamente i file aperti'),('remember_volume','Ricorda il volume'),('mini_on_start','Avvia il Player autonomo in modalità mini'),('always_on_top','Sempre in primo piano')]:
                b=QCheckBox(label);b.setChecked(self.pinned if k=='always_on_top' else self.preferences[k]);v.addWidget(b);checks[k]=b
            if on_register:
                b=QPushButton('Registra AudioStudio Player in Windows');b.clicked.connect(on_register);v.addWidget(b)
            else:
                b=QPushButton('App predefinite Windows');b.clicked.connect(lambda:self.open_default_settings());v.addWidget(b)
            buttons=QDialogButtonBox(QDialogButtonBox.StandardButton.Save|QDialogButtonBox.StandardButton.Cancel)
            buttons.button(QDialogButtonBox.StandardButton.Save).setText('Salva');buttons.button(QDialogButtonBox.StandardButton.Cancel).setText('Annulla');buttons.accepted.connect(d.accept);buttons.rejected.connect(d.reject);v.addWidget(buttons)
            if d.exec():
                self.preferences.update({k:b.isChecked() for k,b in checks.items()})
                self.pinned=self.preferences['always_on_top']
                if on_layout:on_layout(self)
                self.persist_preferences()
        def open_default_settings(self):
            from PySide6.QtGui import QDesktopServices
            from PySide6.QtCore import QUrl
            QDesktopServices.openUrl(QUrl('ms-settings:defaultapps'))
        def paintEvent(self,event):
            if not getattr(self,"ready",False):return
            p=QPainter(self);p.setRenderHint(QPainter.RenderHint.Antialiasing);c=self.colors();p.fillRect(self.rect(),QColor(c['bg']))
            cw,ch=self.logical_size();self.scale=min(self.width()/cw,self.height()/ch);s=self.scale
            if s<=0:return
            self.origin=QPointF((self.width()-cw*s)/2,(self.height()-ch*s)/2);p.translate(self.origin);p.scale(s,s)
            self.hits={};self.row_hits={};self.playlist_region=None
            def rect(x,y,w,h,fill=None,border=None,r=5):
                p.setPen(QPen(QColor(border),1) if border else Qt.PenStyle.NoPen);p.setBrush(QColor(fill) if fill else Qt.BrushStyle.NoBrush);p.drawRoundedRect(QRectF(x,y,w,h),r,r)
            def line(x,y,x2,y2,color=None,width=1):
                pen=QPen(QColor(color or c['line']),width);pen.setCapStyle(Qt.PenCapStyle.RoundCap);p.setPen(pen);p.drawLine(QPointF(x,y),QPointF(x2,y2))
            def txt(x,y,w,h,label,size=16,color=None,align=Qt.AlignmentFlag.AlignLeft,weight=False):
                f=QFont('Jost');f.setPixelSize(size);f.setBold(weight);p.setFont(f);p.setPen(QColor(color or c['text']));p.drawText(QRectF(x,y,w,h),align|Qt.AlignmentFlag.AlignVCenter,p.fontMetrics().elidedText(str(label),Qt.TextElideMode.ElideRight,int(w)))
            def glyph(name,x,y,size,color=None):
                color=color or c['text'];key=(name,color)
                if key not in self.renderers:
                    fill=color if name in ('play','prev','next') else 'none'
                    svg=f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24"><path d="{icons[name]}" fill="{fill}" stroke="{color}" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"/></svg>'
                    self.renderers[key]=QSvgRenderer(svg.encode())
                self.renderers[key].render(p,QRectF(x,y,size,size))
            def button(key,x,y,w,h,name,fn,label=None,active=False,outline=False,size=27,filled=False):
                self.hits[key]=(QRectF(x,y,w,h),fn,label or key)
                color=c['accent'] if active else c['text']
                if filled:
                    rect(x,y,w,h,c['accent'],c['accent'],5)
                    color='#FFFFFF' if self.light else '#17282A'
                elif outline:rect(x,y,w,h,None,c['accent'] if active else c['line'],5)
                glyph(name,x+(w-size)/2 if not label else x+12,y+(h-size)/2,size,color)
                if label:txt(x+size+20,y,w-size-28,h,label,17,color)
            def mode_buttons(x,y,w,h,step,icon_size):
                for i,(mode,label) in enumerate((('full','Grande'),('compact','Compatto'),('mini','Mini Player'))):
                    bx=x+i*step
                    active=self.mode==mode
                    button(label,bx,y,w,h,'mode-'+mode,lambda mode=mode:self.set_mode(mode),active=active,outline=not active,size=icon_size,filled=active)
            def fmt(ms):return f'{ms//60000:02d}:{ms//1000%60:02d}'
            def art(x,y,size):
                box=QRectF(x,y,size,size);rect(x,y,size,size,c['surface'],c['line'],6)
                if self.cover.isNull():glyph('note',x+size*.35,y+size*.35,size*.3,c['muted']);return
                p.save();clip=QPainterPath();clip.addRoundedRect(box,6,6);p.setClipPath(clip);side=min(self.cover.width(),self.cover.height());p.drawImage(box,self.cover,QRectF((self.cover.width()-side)/2,(self.cover.height()-side)/2,side,side));p.restore()
            duration=self.engine.player.duration();pos=self.engine.player.position();fraction=max(0,min(1,pos/max(1,duration)))
            playing=self.engine.player.playbackState()==QMediaPlayer.PlaybackState.PlayingState
            def seekbar(x,y,w,h):
                if self.peaks and h>10:
                    for i,peak in enumerate(self.peaks):
                        bh=max(2,peak*h);px=x+(i+.5)*w/len(self.peaks);line(px,y-bh/2,px,y+bh/2,c['accent'] if i/len(self.peaks)<fraction else c['wave'],max(1.3,w/len(self.peaks)*.42))
                else:line(x,y,x+w,y,c['wave'],2);line(x,y,x+w*fraction,y,c['accent'],2)
                if duration>0 and h>10:line(x+w*fraction,y-h/2,x+w*fraction,y+h/2,c['accent'],1)
                self.hits['wave']=(QRectF(x,y-max(8,h/2),w,max(16,h)),None,'Cerca nella traccia')
            def volume(x,y,w):
                glyph('volume',x-24,y-9,18,c['muted']);line(x,y,x+w,y,c['wave'],3);vol=self.engine.output.volume();line(x,y,x+w*vol,y,c['accent'],3);p.setPen(Qt.PenStyle.NoPen);p.setBrush(QColor(c['accent']));p.drawEllipse(QPointF(x+w*vol,y),4.5,4.5);self.hits['volume']=(QRectF(x,y-10,w,20),None,'Volume')
            def transport(center,y,gap,size):
                for offset,key,name,fn,active in [(-3,'Casuale','shuffle',self.set_shuffle,self.shuffle),(-2,'Precedente','prev',lambda:self.play_index(self.current-1),False),(-1,'Indietro 10 s','back',lambda:self.engine.skip(-10),False),(1,'Avanti 10 s','forward',lambda:self.engine.skip(10),False),(2,'Successivo','next',self.next_track,False),(3,'Ripeti','repeat',self.set_repeat,self.repeat!=0)]:
                    button(key,center+offset*gap-size/2,y-size/2,size,size,name,fn,active=active,size=size*.54)
                p.setPen(QPen(QColor(c['accent']),1.7));p.setBrush(Qt.BrushStyle.NoBrush);p.drawEllipse(QPointF(center,y),size*.63,size*.63)
                button('Riproduci / Pausa',center-size*.63,y-size*.63,size*1.26,size*1.26,'pause' if playing else 'play',self.engine.toggle,active=True,size=size*.67)
                txt(center-gap-20,y+size/2-2,40,15,'−10 s',10,align=Qt.AlignmentFlag.AlignHCenter);txt(center+gap-20,y+size/2-2,40,15,'+10 s',10,align=Qt.AlignmentFlag.AlignHCenter)
                if self.repeat==2:txt(center+3*gap+8,y-18,12,12,'1',9,c['accent'])
            label=(self.tags or {}).get('label','')
            def metadata(x,w,mode,album=''):
                for y,h,value,size,muted in track_metadata_rows(mode,self.artist,self.title,label,self.details,album):
                    txt(x,y,w,h,value,size,c['muted'] if muted else c['text'])
            if self.mode=='mini':
                glyph('logo',9,6,18,c['accent']);txt(32,2,100,27,'AudioStudio',13)
                if on_home:button('Home',148,2,25,27,'home',on_home,active=True,size=17)
                button('Sempre in primo piano',176,2,25,27,'pin',self.toggle_pin,active=self.pinned,size=16)
                mode_buttons(204,3,24,25,26,15)
                button('Apri file',288,2,25,27,'folder',self.pick,size=16);button('Playlist',318,2,25,27,'list',self.toggle_playlist,size=16)
                button('Tema',348,2,25,27,'moon' if self.light else 'sun',on_theme,size=16)
                button('Impostazioni',378,2,25,27,'settings',self.show_settings,size=16);line(10,31,410,31)
                art(10,39,45);metadata(65,341,'mini')
                seekbar(10,92,400,4);txt(10,96,44,16,fmt(pos),10,c['muted']);txt(365,96,45,16,fmt(duration),10,c['muted'],Qt.AlignmentFlag.AlignRight)
                for x,key,name,fn in [(75,'Precedente','prev',lambda:self.play_index(self.current-1)),(115,'Indietro 10 s','back',lambda:self.engine.skip(-10)),(155,'Riproduci / Pausa','pause' if playing else 'play',self.engine.toggle),(195,'Avanti 10 s','forward',lambda:self.engine.skip(10)),(235,'Successivo','next',self.next_track)]:
                    button(key,x-15,113,30,30,name,fn,active=key=='Riproduci / Pausa',size=20)
                volume(322,128,85);p.end();return
            if self.mode=='compact':
                glyph('logo',13,10,24,c['accent']);txt(46,0,162,42,'AudioStudio Player',16)
                if on_home:button('Home',251,5,32,32,'home',on_home,active=True,size=19)
                button('Sempre in primo piano',287,5,32,32,'pin',self.toggle_pin,active=self.pinned,size=18)
                mode_buttons(324,5,32,32,35,19)
                button('Tema',433,5,32,32,'moon' if self.light else 'sun',on_theme,size=18)
                button('Impostazioni',473,5,32,32,'settings',self.show_settings,size=19);line(10,44,510,44)
                art(16,60,122);txt(154,58,350,18,'IN RIPRODUZIONE' if playing else 'IN PAUSA' if duration else 'PRONTO',11,c['muted'])
                metadata(154,350,'compact')
                seekbar(16,228,488,75);txt(16,276,55,22,fmt(pos),13,c['muted']);txt(449,276,55,22,fmt(duration),13,c['muted'],Qt.AlignmentFlag.AlignRight)
                transport(260,340,58,38);line(12,390,508,390)
                button('Apri file',10,399,36,32,'folder',self.pick,size=21);button('Playlist',52,399,36,32,'list',self.toggle_playlist,active=self.playlist_visible,size=20)
                volume(360,415,125)
                if self.playlist_visible:
                    self.playlist_region=QRectF(0,440,520,210)
                    line(12,440,508,440);txt(16,445,300,25,f'Playlist · {len(self.queue)} brani',14,c['text']);button('Aggiungi brani',470,445,38,28,'plus',self.pick,size=18)
                    for i,path in enumerate(self.queue[self.scroll:self.scroll+4],self.scroll):
                        yy=478+(i-self.scroll)*41;active=i==self.current;rr=QRectF(12,yy,496,40);self.row_hits[i]=rr
                        if active:rect(12,yy,496,40,c['selected'],None,4)
                        tags=self.queue_tags.get(path,{});txt(20,yy,34,40,str(i+1),12,c['accent'] if active else c['muted']);txt(60,yy,380,22,self.title if active else tags.get('title',Path(path).stem),14,c['text']);txt(60,yy+22,380,16,self.artist if active else tags.get('artist',''),11,c['muted']);d=duration if active and duration else tags.get('duration');txt(450,yy,55,40,fmt(d) if d is not None else '—',12,c['muted'],Qt.AlignmentFlag.AlignRight)
                p.end();return
            # Header matches Home and Music Library; the primary accent is Soft Mint.
            glyph('logo',26,13,35,c['accent']);txt(76,0,155,64,'AudioStudio',23);line(232,16,232,48);txt(252,0,85,64,'Player',19);line(338,16,338,48)
            if on_home:button('Home',351,10,46,44,'home',on_home,active=True)
            mode_buttons(758,10,44,44,48,23)
            button('Sempre in primo piano',916,10,44,44,'pin',self.toggle_pin,active=self.pinned,outline=True,size=23)
            button('Apri file',960,10,135,44,'folder',self.pick,'Apri file',True,True,23)
            button('Playlist',1106,10,42,44,'list',self.toggle_playlist,active=self.playlist_visible,outline=True, size=23)
            button('Tema',1154,10,42,44,'moon' if self.light else 'sun',on_theme,outline=True,size=21)
            button('Impostazioni',1202,10,42,44,'settings',self.show_settings,outline=True,size=22);line(0,65,1260,65)
            main=905 if self.playlist_visible else 1260
            # The artwork and track information are real, not placeholders from the design mockup.
            cover=QRectF(58,116,210,210);rect(58,116,210,210,c['surface'],c['line'],9)
            if not self.cover.isNull():
                p.save();clip=QPainterPath();clip.addRoundedRect(cover,9,9);p.setClipPath(clip);side=min(self.cover.width(),self.cover.height());p.drawImage(cover,self.cover,QRectF((self.cover.width()-side)/2,(self.cover.height()-side)/2,side,side));p.restore()
            else:glyph('note',131,189,64,c['muted'])
            album=self.engine.player.metaData().stringValue(QMediaMetaData.Key.AlbumTitle)
            metadata(306,main-340,'full',album or '')
            duration=self.engine.player.duration();pos=self.engine.player.position();fraction=max(0,min(1,pos/max(1,duration)))
            wx,ww=50,main-100;wy=430
            if self.peaks:
                for i,peak in enumerate(self.peaks):
                    h=max(3,peak*126);x=wx+(i+.5)*ww/len(self.peaks);line(x,wy-h/2,x,wy+h/2,c['accent'] if i/len(self.peaks)<fraction else c['wave'],max(1.7,ww/len(self.peaks)*.42))
            else:line(wx,wy,wx+ww,wy,c['wave'],2)
            if duration>0:
                x=wx+fraction*ww;line(x,wy-70,x,wy+70,c['accent'],2);p.setPen(Qt.PenStyle.NoPen);p.setBrush(QColor(c['accent']));p.drawEllipse(QPointF(x,wy-70),4,4)
            self.hits['wave']=(QRectF(wx,wy-75,ww,150),None,'Cerca nella traccia')
            txt(wx,511,60,30,fmt(pos),17);txt(wx+ww-65,511,65,30,fmt(duration),17,align=Qt.AlignmentFlag.AlignRight);line(wx+70,525,wx+ww-75,525)
            # Transport remains centered; when playlist is open it occupies its own column.
            transport=main/2;cy=615;gap=70 if main>1000 else 56
            def control(key,offset,icon,fn,active=False):button(key,transport+offset*gap-24,cy-24,48,48,icon,fn,active=active)
            control('Casuale',-4,'shuffle',lambda:self.set_shuffle(),self.shuffle);control('Precedente',-3,'prev',lambda:self.play_index(self.current-1));control('Indietro 10 s',-2,'back',lambda:self.engine.skip(-10));txt(transport-2*gap-25,cy+18,50,24,'−10 s',14,align=Qt.AlignmentFlag.AlignHCenter)
            playing=self.engine.player.playbackState()==QMediaPlayer.PlaybackState.PlayingState
            p.setPen(QPen(QColor(c['accent']),2));p.setBrush(Qt.BrushStyle.NoBrush);p.drawEllipse(QPointF(transport,cy),31,31);button('Riproduci / Pausa',transport-31,cy-31,62,62,'pause' if playing else 'play',self.engine.toggle,active=True,size=28)
            control('Avanti 10 s',2,'forward',lambda:self.engine.skip(10));txt(transport+2*gap-25,cy+18,50,24,'+10 s',14,align=Qt.AlignmentFlag.AlignHCenter);control('Successivo',3,'next',self.next_track);control('Ripeti',4,'repeat',self.set_repeat,self.repeat!=0)
            if self.repeat==2:txt(transport+4*gap+12,cy-22,17,18,'1',12,c['accent'])
            vx=main-184;vy=685 if main<1000 else cy;vw=130
            glyph('volume',vx-36,vy-12,24,c['muted']);line(vx,vy,vx+vw,vy,c['wave'],4);vol=self.engine.output.volume();line(vx,vy,vx+vw*vol,vy,c['accent'],4);p.setPen(Qt.PenStyle.NoPen);p.setBrush(QColor(c['accent']));p.drawEllipse(QPointF(vx+vw*vol,vy),7,7);self.hits['volume']=(QRectF(vx,vy-15,vw,30),None,'Volume')
            if self.playlist_visible:
                self.playlist_region=QRectF(main,83,355,637)
                line(main,83,main,720);txt(main+20,91,220,36,'Playlist',23);button('Aggiungi brani',main+292,88,40,40,'plus',self.pick,active=True,outline=True,size=20)
                txt(main+20,132,300,25,f'{len(self.queue)} brani',16,c['muted'])
                if not self.queue:txt(main+20,195,300,30,'Nessun brano in playlist',16,c['muted'])
                for i,path in enumerate(self.queue[self.scroll:self.scroll+4],self.scroll):
                    y=174+(i-self.scroll)*78;active=i==self.current;rr=QRectF(main+12,y,330,70);self.row_hits[i]=rr
                    if active:rect(rr.x(),rr.y(),rr.width(),rr.height(),c['selected'],None,5)
                    tags=self.queue_tags.get(path,{});txt(main+20,y+4,32,28,f'{i+1:02d}',15,c['accent'] if active else c['muted']);txt(main+54,y+4,208,29,self.title if active else tags.get('title',Path(path).stem),16,c['accent'] if active else c['text']);txt(main+54,y+35,240,26,self.artist if active else tags.get('artist',''),14,c['muted']);d=duration if active and duration else tags.get('duration');txt(main+265,y+4,64,28,fmt(d) if d is not None else '—',14,c['muted'],Qt.AlignmentFlag.AlignRight)
                    line(main+20,y+72,1240,y+72)
                if len(self.queue)>4:txt(main+20,503,300,25,f'{self.scroll+1}–{min(self.scroll+4,len(self.queue))} / {len(self.queue)}',14,c['muted'])
            p.end()
        def logical(self,event):return (event.position()-self.origin)/self.scale
        def row(self,pos):return next((i for i,r in self.row_hits.items() if r.contains(pos)),None)
        def set_shuffle(self):self.shuffle=not self.shuffle;self.update()
        def set_repeat(self):self.repeat=(self.repeat+1)%3;self.update()
        def mousePressEvent(self,event):
            if event.button()!=Qt.MouseButton.LeftButton or not self.hits:return
            pos=self.logical(event);self.setFocus();self.pointer_action=None;self.drag_row=self.row(pos)
            if self.drag_row is not None:return
            for key,(r,fn,_) in self.hits.items():
                if r.contains(pos):
                    if key=='wave':self.pointer_action=key;self.engine.seek((pos.x()-r.x())/r.width()*self.engine.player.duration())
                    elif key=='volume':self.pointer_action=key;self.engine.volume((pos.x()-r.x())/r.width())
                    elif fn:fn()
                    self.update();return
        def mouseMoveEvent(self,event):
            if not self.hits:return
            pos=self.logical(event)
            for key,(r,_,tip) in self.hits.items():
                if r.contains(pos):
                    self.setToolTip(tip);self.setCursor(Qt.CursorShape.PointingHandCursor)
                    if event.buttons()&Qt.MouseButton.LeftButton and key=='volume' and self.pointer_action=='volume':self.engine.volume((pos.x()-r.x())/r.width())
                    return
            self.setToolTip('');self.setCursor(Qt.CursorShape.ArrowCursor)
        def mouseReleaseEvent(self,event):
            if self.drag_row is not None and self.hits:
                row=self.row(self.logical(event))
                if row is not None:self.move_track(self.drag_row,row)
            self.drag_row=None;self.pointer_action=None
        def mouseDoubleClickEvent(self,event):
            if not self.hits:return
            row=self.row(self.logical(event))
            if row is not None:self.play_index(row)
        def wheelEvent(self,event):
            if self.playlist_region is not None and self.hits and self.playlist_region.contains(self.logical(event)):
                self.scroll=max(0,min(max(0,len(self.queue)-4),self.scroll-(1 if event.angleDelta().y()>0 else -1)));self.update()
            else:QWidget.wheelEvent(self,event)
        def contextMenuEvent(self,event):
            if not self.playlist_visible or not self.hits:return
            pos=(QPointF(event.pos())-self.origin)/self.scale
            if self.playlist_region is None or not self.playlist_region.contains(pos):return
            row=self.row(pos);menu=QMenu(self)
            if row is not None:
                menu.addAction('Riproduci',lambda:self.play_index(row));menu.addAction('Rimuovi brano',lambda:self.remove_track(row))
            menu.addAction('Svuota playlist',self.clear_queue);menu.exec(event.globalPos())
    try:
        view=CarbonPlayer()
        keys=MediaKeys(app,view)
        def receive(paths):
            on_activate()
            bring_player_forward(host)
            if paths:view.add_paths(paths,play_new=True)
        instance.received.connect(receive)
        def close():
            view.persist_preferences();view.wave.stop();view.engine.stop();instance.server.close();instance.lock.unlock()
        view._player_objects=(instance,keys);view.close_player=close
        if paths:view.add_paths(list(paths),play_new=True)
        return view
    except Exception:
        instance.server.close();instance.lock.unlock();instance.deleteLater();raise
