import sys, math, random
from PySide6.QtCore import Qt, QRectF, QPointF, QThreadPool, QRunnable, QObject, Signal, Slot, QTimer
from PySide6.QtGui import QPainter, QColor, QPen, QFont, QLinearGradient, QFontDatabase, QImage, QPainterPath, QIcon
from PySide6.QtSvg import QSvgRenderer
from pathlib import Path
from PySide6.QtWidgets import QApplication, QWidget, QFileDialog, QMessageBox, QMenu
from audio_engine import AudioEngine
from preferences import SettingsDialog, load_preferences, save_preferences, DEFAULTS
from waveform import Waveform
from audio_tags import read_tags
from mutagen import File as MutagenFile

class QueueSignals(QObject):
    ready=Signal(str,dict)

class QueueJob(QRunnable):
    def __init__(self,path,signals):
        super().__init__()
        self.path=path
        self.signals=signals
    def run(self):
        data={"title":Path(self.path).stem,"artist":"","duration":None}
        try:
            audio=MutagenFile(self.path,easy=True)
            if audio is not None:
                data["duration"]=round(audio.info.length*1000)
                for key in ("title","artist"):
                    values=(audio.tags or {}).get(key)
                    if values: data[key]=str(values[0])
        except Exception:
            pass
        self.signals.ready.emit(self.path,data)

class TagSignals(QObject):
    ready=Signal(int,dict)

class TagJob(QRunnable):
    def __init__(self,path,serial):
        super().__init__()
        self.path=path
        self.serial=serial
        self.signals=TagSignals()
    def run(self):
        self.signals.ready.emit(self.serial,read_tags(self.path))

from PySide6.QtMultimedia import QMediaPlayer, QMediaMetaData
class Player(QWidget):
    def __init__(self, demo=False, settings_path=None):
        super().__init__()
        self.setWindowTitle("AudioStudio Player")
        self.setWindowIcon(QIcon(str(Path(__file__).with_name("app_icon.svg"))))
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setFixedSize(440, 396)
        self.playlist_visible=False
        self.mini=False
        self.pinned=False
        self.setAcceptDrops(True)
        self.demo=demo
        self.settings_path=settings_path
        self.preferences=DEFAULTS.copy() if demo else load_preferences(settings_path)
        self.queue=[]
        self.queue_tags={}
        self.pending_tags=set()
        self.queue_pool=QThreadPool(self)
        self.queue_pool.setMaxThreadCount(2)
        self.queue_signals=QueueSignals(self)
        self.queue_signals.ready.connect(self.queue_metadata,Qt.ConnectionType.QueuedConnection)
        self.current=-1
        self.shuffle=False
        self.repeat=0
        self.scroll=0
        self.drag_row=None
        self.engine=AudioEngine(self)
        self.engine.player.mediaStatusChanged.connect(self.media_status)
        self.title='Nessun brano selezionato'
        self.artist=''
        self.details=''
        self.cover=QImage()
        self.tag_serial=0
        self.tags=None
        self.engine.player.metaDataChanged.connect(self.refresh_metadata)
        self.engine.player.positionChanged.connect(self.update)
        self.engine.player.durationChanged.connect(self.update)
        self.engine.player.playbackStateChanged.connect(self.update)
        self.engine.player.errorOccurred.connect(lambda *_: self.update())
        self.engine.output.volumeChanged.connect(self.update)
        self.icons={}
        self.wave=Waveform(self)
        self.peaks=[]
        self.wave.ready.connect(self.set_peaks)
        self.wave.partial.connect(self.set_peaks)
        self.wave.failed.connect(lambda _: self.update())
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.engine.volume(self.preferences['volume'] if self.preferences['remember_volume'] else .75)
        self.pinned=self.preferences['always_on_top']
        self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint,self.pinned)
        if self.preferences['mini_on_start']: self.toggle_mini()
    def persist_preferences(self):
        if self.demo: return
        self.preferences['volume']=self.engine.output.volume() if self.preferences['remember_volume'] else .75
        self.preferences['always_on_top']=self.pinned
        try: save_preferences(self.preferences,self.settings_path)
        except OSError as exc: QMessageBox.warning(self,'Impostazioni',f'Impossibile salvare le preferenze: {exc}')
    def show_settings(self):
        dialog=SettingsDialog(self.preferences | {'always_on_top':self.pinned},self)
        if dialog.exec():
            self.preferences.update(dialog.values())
            self.pinned=self.preferences['always_on_top']
            self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint,self.pinned); self.show()
            self.persist_preferences()
    def closeEvent(self,event):
        self.persist_preferences()
        super().closeEvent(event)
    def toggle_mini(self):
        self.mini=not self.mini
        self.setFixedSize(360,130) if self.mini else self.setFixedSize(440,650 if self.playlist_visible else 396)
        self.update()
    def paint_mini(self):
        p=QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        mint="#83CBB2"
        def rect(x,y,w,h,c,r=0):
            p.setPen(Qt.PenStyle.NoPen); p.setBrush(QColor(c)); p.drawRoundedRect(QRectF(x,y,w,h),r,r)
        def txt(x,y,s,size=12,c="#B5C9CE",width=200):
            f=QFont("Jost"); f.setPixelSize(size); p.setFont(f); p.setPen(QColor(c))
            p.drawText(QPointF(x,y),p.fontMetrics().elidedText(s,Qt.TextElideMode.ElideRight,width))
        def icon(name,x,y,size,color):
            path=Path(__file__).with_name("icons")/(name+".svg")
            if path.exists(): QSvgRenderer(path.read_text(encoding="utf-8").replace("currentColor",color).encode()).render(p,QRectF(x,y,size,size))
        rect(0,0,360,130,"#304C57",13); rect(1,1,358,128,"#102B35",12)
        for i,h in enumerate([4,10,16,10,4]): rect(12+i*3,15-h/2,1.5,h,mint,1)
        txt(34,20,"AudioStudio Player",12)
        txt(285,20,"◆",13,mint if self.pinned else "#819AA4")
        txt(309,20,"□",16); txt(337,20,"×",18)
        rect(12,32,58,58,"#33535e",6)
        if not self.cover.isNull():
            p.save(); clip=QPainterPath(); clip.addRoundedRect(QRectF(12,32,58,58),6,6); p.setClipPath(clip)
            side=min(self.cover.width(),self.cover.height()); p.drawImage(QRectF(12,32,58,58),self.cover,QRectF((self.cover.width()-side)/2,(self.cover.height()-side)/2,side,side)); p.restore()
        else: txt(22,65,"AUDIO",10)
        txt(80,54,"Fahrenheit" if self.demo else self.title,16,"#eef4f5",145)
        txt(80,74,"Michael Hutcheson" if self.demo else self.artist,11,"#B5C9CE",145)
        icon("skip-back",230,50,20,"#B5C9CE"); rect(263,41,38,38,mint,19)
        if not self.demo and self.engine.player.playbackState()==QMediaPlayer.PlaybackState.PlayingState:
            rect(275,51,4,18,"#102B35",1); rect(285,51,4,18,"#102B35",1)
        else: icon("play",273,50,20,"#102B35")
        icon("skip-forward",316,50,20,"#B5C9CE")
        duration=self.engine.player.duration(); position=self.engine.player.position()
        fraction=.38 if self.demo else min(1,position/max(1,duration))
        rect(12,101,336,3,"#47616D",1.5); rect(12,101,336*fraction,3,mint,1.5)
        fmt=lambda ms:f"{ms//60000:02d}:{ms//1000%60:02d}"
        txt(12,119,"02:41" if self.demo else fmt(position),11); txt(316,119,"07:08" if self.demo else fmt(duration),11)
    def paintEvent(self,event):
        if self.mini: return self.paint_mini()
        p=QPainter(self); p.setRenderHint(QPainter.RenderHint.Antialiasing)
        def rect(x,y,w,h,c,r=0):
            p.setPen(Qt.PenStyle.NoPen); p.setBrush(QColor(c)); p.drawRoundedRect(QRectF(x,y,w,h),r,r)
        def line(x,y,a,b,c="#304C57",w=1):
            p.setPen(QPen(QColor(c),w)); p.drawLine(QPointF(x,y),QPointF(a,b))
        def txt(x,y,s,size=14,c="#eef4f5",bold=False):
            f=QFont("Jost",size); f.setPixelSize(size); f.setBold(bold); p.setFont(f); p.setPen(QColor(c)); p.drawText(QPointF(x,y),p.fontMetrics().elidedText(s,Qt.TextElideMode.ElideRight,428-x))
        rect(0,0,440,self.height(),"#304C57",16); rect(1,1,438,self.height()-2,"#102B35",15)
        mint="#83CBB2"
        for i,h in enumerate([4,12,20,12,4]): line(16+i*4,23-h/2,16+i*4,23+h/2,mint,1.7)
        txt(42,28,"AudioStudio Player")
        line(361,23,371,23,"#9AAEB7"); p.setBrush(Qt.BrushStyle.NoBrush); p.setPen(QColor("#9AAEB7")); p.drawRect(387,18,10,10)
        line(415,18,425,28,"#9AAEB7"); line(425,18,415,28,"#9AAEB7")
        line(12,44,428,44)
        p.save(); p.translate(12,57); p.scale(.9,.9)
        g=QLinearGradient(0,0,120,120); g.setColorAt(0,QColor("#09151e")); g.setColorAt(1,QColor("#33535e"))
        p.setPen(Qt.PenStyle.NoPen); p.setBrush(g); p.drawRoundedRect(QRectF(0,0,120,120),8,8)
        for i in range(13) if self.demo else []:
            p.save(); p.translate(60,57); p.rotate(i*13); p.setBrush(Qt.BrushStyle.NoBrush); p.setPen(QPen(QColor(177,201,205,166),.55)); rx=12+i*3.2; ry=38-i*1.6; p.drawEllipse(QRectF(-rx,-ry,2*rx,2*ry)); p.restore()
        if not self.demo and not self.cover.isNull():
            clip=QPainterPath(); clip.addRoundedRect(QRectF(0,0,120,120),8,8)
            p.setClipPath(clip)
            side=min(self.cover.width(),self.cover.height())
            source=QRectF((self.cover.width()-side)/2,(self.cover.height()-side)/2,side,side)
            p.drawImage(QRectF(0,0,120,120),self.cover,source)
        else: txt(25,106,"F A H R E N H E I T" if self.demo else "AUDIO",7,"#c1d4d8")
        p.restore()
        playing=self.engine.player.playbackState()==QMediaPlayer.PlaybackState.PlayingState
        txt(136,82,"IN RIPRODUZIONE" if self.demo or playing else "IN PAUSA" if self.engine.player.source().isValid() else "PRONTO",12,"#9AAEB7")
        txt(136,111,"Fahrenheit" if self.demo else self.title,23,bold=True)
        txt(136,133,"Michael Hutcheson" if self.demo else self.artist,15,"#B5C9CE")
        txt(136,153,"MP3 · 320 kbps · 44.1 kHz" if self.demo else self.details,12,"#9AAEB7")
        p.save(); p.translate(12,177); p.scale(416/340,416/340)
        for i in range(113) if self.demo else []:
            h=5+abs(math.sin(i*1.71)*math.cos(i*.13))*47; rect(i*3,32-h/2,1.8,h,mint if i<43 else "#47616D",.8)
        if self.demo: line(129,3,129,61,"#EBDAD5",1.2)
        else:
            fraction=self.engine.player.position()/max(1,self.engine.player.duration())
            if self.peaks:
                for i,peak in enumerate(self.peaks):
                    h=5+peak*47
                    rect(i*3,32-h/2,1.8,h,mint if i/113<fraction else "#47616D",.8)
                line(340*fraction,3,340*fraction,61,"#EBDAD5",1.2)
            else:
                line(0,32,340,32,"#47616D",2)
                line(0,32,340*fraction,32,mint,2)
        p.restore()
        fmt=lambda ms: f"{ms//60000:02d}:{ms//1000%60:02d}"
        txt(12,270,"02:41" if self.demo else fmt(self.engine.player.position()),12,"#9AAEB7"); txt(395,270,"07:08" if self.demo else fmt(self.engine.player.duration()),12,"#9AAEB7")
        rect(192,284,56,56,mint,28)
        def svg(name,x,y,size,color):
            path=Path(__file__).with_name("icons") / (name+".svg")
            key=(name,color)
            if key not in self.icons:
                raw=path.read_text(encoding="utf-8").replace("currentColor",color)
                self.icons[key]=QSvgRenderer(raw.encode())
            renderer=self.icons[key]
            renderer.render(p,QRectF(x,y,size,size))
        def seek_icon(forward,x):
            path = "M25 10 A12 12 0 1 0 27 21 M25 3 V10 H18" if forward else "M7 10 A12 12 0 1 1 5 21 M7 3 V10 H14"
            raw = f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32"><path d="{path}" fill="none" stroke="#B5C9CE" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"/><text x="16" y="21" font-size="11" fill="#B5C9CE" text-anchor="middle">10</text></svg>'
            QSvgRenderer(raw.encode()).render(p,QRectF(x,297,30,30))
        if playing and not self.demo:
            rect(211,301,6,22,"#102B35",1); rect(223,301,6,22,"#102B35",1)
        else: svg("play",207,299,26,"#102B35")
        svg("shuffle",62,302,20,mint if self.shuffle else "#819AA4")
        svg("skip-back",103,300,24,"#eef4f5")
        seek_icon(False,145)
        seek_icon(True,265)
        svg("skip-forward",313,300,24,"#eef4f5")
        svg("repeat",358,302,20,mint if self.repeat else "#819AA4")
        if self.repeat==2: txt(379,309,"1",10,mint)
        line(12,354,428,354)
        svg("folder-open",12,366,20,"#A6BCC5")
        svg("list-music",48,366,20,"#83CBB2" if self.playlist_visible else "#A6BCC5")
        svg("volume-2",280,366,20,"#A6BCC5")
        rect(310,374,85,4,"#405A65",2); rect(310,374,85*self.engine.output.volume(),4,mint,2)
        svg("settings",406,366,20,"#A6BCC5")
        if self.playlist_visible:
            line(12,396,428,396)
            txt(15,425,"Playlist",17,bold=True)
            txt(90,425,"4 brani" if self.demo else f"{len(self.queue)} brani",12,"#9AAEB7")
            txt(400,425,"+",20,mint)
            if self.demo:
                tracks=[("Fahrenheit","Michael Hutcheson","07:08"),("Alcyone","Aerium & Chris Johnson","08:14"),("Nova","Aeon Shift","06:42"),("Ziran","Forceflow","07:25")]
                for i,(title,artist,duration) in enumerate(tracks):
                    y=438+i*44
                    if i==0: rect(12,y,416,42,"#23483f",5)
                    txt(23,y+24,"▶" if i==0 else f"{i+1:02d}",13,mint if i==0 else "#819AA4")
                    txt(52,y+17,title,14,mint if i==0 else "#eef4f5")
                    txt(52,y+33,artist,11,"#9AAEB7")
                    txt(375,y+24,duration,12,"#B5C9CE")
                txt(15,638,"4 brani · 29:29",12,"#9AAEB7")
            elif self.queue:
                for i,path in enumerate(self.queue[self.scroll:self.scroll+4],self.scroll):
                    y=438+(i-self.scroll)*44
                    active=i==self.current
                    if active: rect(12,y,416,42,"#23483f",5)
                    txt(23,y+24,"▶" if active else f"{i+1:02d}",13,mint if active else "#819AA4")
                    tags=self.queue_tags.get(path,{})
                    txt(52,y+17,self.title if active else tags.get("title",Path(path).stem),14,mint if active else "#eef4f5")
                    txt(52,y+33,self.artist if active else tags.get("artist",""),11,"#9AAEB7")
                    duration=self.engine.player.duration() if active and self.engine.player.duration()>0 else tags.get("duration")
                    txt(375,y+24,fmt(duration) if duration is not None else "—",12,"#B5C9CE")
                durations=[self.queue_tags.get(path,{}).get("duration") for path in self.queue]
                total=sum(d for d in durations if d is not None)
                suffix=" · "+fmt(total) if all(d is not None for d in durations) else " · "+fmt(total)+" + …"
                txt(15,638,f"{len(self.queue)} brani"+suffix,12,"#9AAEB7")
            else: txt(15,465,"Nessun brano in playlist",14,"#9AAEB7")
    def toggle_playlist(self):
        self.playlist_visible=not self.playlist_visible
        self.setFixedSize(440,650 if self.playlist_visible else 396)
        self.update()
    def refresh_metadata(self):
        media=self.engine.player
        meta=media.metaData()
        key=QMediaMetaData.Key
        path=Path(media.source().toLocalFile())
        self.title=meta.stringValue(key.Title) or path.stem or "Nessun brano selezionato"
        self.artist=meta.stringValue(key.ContributingArtist) or meta.stringValue(key.AlbumArtist)
        parts=[path.suffix.lstrip(".").upper()] if path.suffix else []
        bitrate=meta.value(key.AudioBitRate)
        if isinstance(bitrate,(int,float)) and bitrate>0: parts.append(f"{bitrate/1000:.0f} kbps")
        self.details=" · ".join(parts)
        cover=meta.value(key.CoverArtImage)
        if not isinstance(cover,QImage) or cover.isNull(): cover=meta.value(key.ThumbnailImage)
        self.cover=cover if isinstance(cover,QImage) else QImage()
        if self.tags: self.apply_tags(self.tag_serial,self.tags)
        self.update()
    def apply_tags(self,serial,tags):
        if serial!=self.tag_serial: return
        self.tags=tags
        self.title=tags["title"] or self.title
        self.artist=tags["artist"] or self.artist
        self.details=tags["details"] or self.details
        if tags["cover"]:
            image=QImage.fromData(tags["cover"])
            if not image.isNull(): self.cover=image
        self.update()
    def set_peaks(self,peaks):
        self.peaks=peaks
        self.update()
    def open_path(self,path,autoplay=True):
        try:
            self.tag_serial+=1
            self.tags=None
            self.engine.open(path,autoplay=autoplay)
            self.refresh_metadata()
            job=TagJob(str(Path(path).resolve()),self.tag_serial)
            job.signals.ready.connect(self.apply_tags,Qt.ConnectionType.QueuedConnection)
            QThreadPool.globalInstance().start(job)
            self.peaks=[]
            self.wave.stop()
            serial=self.tag_serial
            source=Path(path).resolve()
            QTimer.singleShot(150,lambda: self.wave.start(source,self.engine.player.duration()) if serial==self.tag_serial else None)
            self.update()
        except (OSError,ValueError) as exc:
            QMessageBox.warning(self,"AudioStudio Player",str(exc))
    AUDIO_EXTENSIONS={".mp3",".wav",".flac",".aac",".m4a",".aiff",".aif",".ogg",".opus",".wma"}
    def dragEnterEvent(self,event):
        if event.mimeData().hasUrls() and any(u.isLocalFile() for u in event.mimeData().urls()):
            event.acceptProposedAction()
    def dropEvent(self,event):
        paths=[]
        for url in event.mimeData().urls():
            if not url.isLocalFile(): continue
            path=Path(url.toLocalFile())
            if path.is_dir():
                paths.extend(str(p) for p in sorted(path.iterdir(),key=lambda p:p.name.casefold()) if p.is_file() and p.suffix.lower() in self.AUDIO_EXTENSIONS)
            elif path.is_file() and path.suffix.lower() in self.AUDIO_EXTENSIONS:
                paths.append(str(path))
        if paths:
            self.add_paths(paths,play_new=True)
            event.acceptProposedAction()
    def add_paths(self,paths,play_new=False):
        valid=[str(Path(p).resolve()) for p in paths if Path(p).is_file()]
        if not valid: return
        first=len(self.queue)
        self.queue.extend(valid)
        if play_new: self.play_index(first,autoplay=True)
        elif self.current<0: self.play_index(0,autoplay=self.preferences['autoplay'])
        for path in valid:
            if path in self.queue_tags or path in self.pending_tags: continue
            self.pending_tags.add(path)
            job=QueueJob(path,self.queue_signals)
            self.queue_pool.start(job)
        self.update()
    @Slot(str,dict)
    def queue_metadata(self,path,data):
        self.pending_tags.discard(path)
        if path in self.queue: self.queue_tags[path]=data
        self.update()
    def play_index(self,index,autoplay=True):
        if 0<=index<len(self.queue):
            self.current=index
            self.scroll=max(0,min(index,max(0,len(self.queue)-4)))
            self.open_path(self.queue[index],autoplay=autoplay)
    def media_status(self,status):
        if status==QMediaPlayer.MediaStatus.EndOfMedia:
            self.next_track(automatic=True)
    def next_track(self,automatic=False):
        if not self.queue: return
        if automatic and self.repeat==2:
            self.play_index(self.current)
            return
        if self.shuffle and len(self.queue)>1:
            self.play_index(random.choice([i for i in range(len(self.queue)) if i!=self.current]))
        elif self.current+1<len(self.queue):
            self.play_index(self.current+1)
        elif self.repeat==1 or (self.shuffle and self.repeat==2):
            self.play_index(0)
    def wheelEvent(self,event):
        if self.mini:
            self.engine.volume(self.engine.output.volume()+(0.05 if event.angleDelta().y()>0 else -0.05))
        elif self.playlist_visible and event.position().y()>=438:
            self.scroll=max(0,min(max(0,len(self.queue)-4),self.scroll-(1 if event.angleDelta().y()>0 else -1)))
            self.update()
        else: super().wheelEvent(event)
    def mouseDoubleClickEvent(self,event):
        y=event.position().y()
        if self.playlist_visible and 438<=y<614:
            self.play_index(self.scroll+int((y-438)//44))
    def pick(self):
        paths,_=QFileDialog.getOpenFileNames(self,"Apri audio","","Audio (*.mp3 *.wav *.flac *.aac *.m4a *.aiff *.ogg *.opus);;Tutti i file (*)")
        self.add_paths(paths)
    def keyPressEvent(self,event):
        key=event.key()
        if key in (Qt.Key.Key_Space,Qt.Key.Key_MediaTogglePlayPause): self.engine.toggle()
        elif key==Qt.Key.Key_MediaPlay: self.engine.player.play()
        elif key==Qt.Key.Key_MediaPause: self.engine.stop() if self.engine.pending_play else self.engine.player.pause()
        elif key==Qt.Key.Key_MediaStop: self.engine.stop()
        elif key==Qt.Key.Key_MediaNext: self.next_track()
        elif key==Qt.Key.Key_MediaPrevious: self.play_index(self.current-1)
        elif key==Qt.Key.Key_Left: self.engine.skip(-10)
        elif key==Qt.Key.Key_Right: self.engine.skip(10)
        else: super().keyPressEvent(event)
    def row_at(self,y):
        if self.playlist_visible and 438<=y<614:
            i=self.scroll+int((y-438)//44)
            if i<len(self.queue): return i
        return None
    def move_track(self,source,target):
        if source==target or not (0<=source<len(self.queue) and 0<=target<len(self.queue)): return
        order=list(range(len(self.queue)))
        order.insert(target,order.pop(source))
        self.queue=[self.queue[i] for i in order]
        if self.current>=0: self.current=order.index(self.current)
        self.update()
    def remove_track(self,index):
        if not 0<=index<len(self.queue): return
        self.queue.pop(index)
        if index==self.current:
            self.current=-1
            self.engine.stop()
            if self.queue: self.play_index(min(index,len(self.queue)-1))
            else: self.reset_empty()
        elif index<self.current: self.current-=1
        self.scroll=min(self.scroll,max(0,len(self.queue)-4))
        self.update()
    def reset_empty(self):
        from PySide6.QtCore import QUrl
        self.tag_serial+=1
        self.tags=None
        self.wave.stop()
        self.engine.stop()
        self.engine.player.setSource(QUrl())
        self.title="Nessun brano selezionato"
        self.artist=self.details=""
        self.cover=QImage()
        self.peaks=[]
        self.update()
    def clear_queue(self):
        self.queue.clear()
        self.current=-1
        self.scroll=0
        self.reset_empty()
    def contextMenuEvent(self,event):
        if not self.playlist_visible or event.pos().y()<396: return
        index=self.row_at(event.pos().y())
        menu=QMenu(self)
        menu.setStyleSheet("QMenu {background:#102B35;color:#eef4f5;border:1px solid #304C57;} QMenu::item:selected {background:#23483f;color:#83CBB2;}")
        if index is not None:
            menu.addAction("Riproduci",lambda:self.play_index(index))
            menu.addAction("Rimuovi brano",lambda:self.remove_track(index))
        menu.addAction("Svuota playlist",self.clear_queue)
        menu.exec(event.globalPos())
    def mouseReleaseEvent(self,event):
        if self.drag_row is not None:
            target=self.row_at(event.position().y())
            if target is not None: self.move_track(self.drag_row,target)
            self.drag_row=None
        super().mouseReleaseEvent(event)
    def mousePressEvent(self,event):
        x,y=event.position().x(),event.position().y()
        if event.button()!=Qt.MouseButton.LeftButton: return
        if self.mini:
            if y<28:
                if x>330: self.close()
                elif x>303: self.toggle_mini()
                elif x>275:
                    self.pinned=not self.pinned
                    self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint,self.pinned); self.show()
                else: self.windowHandle().startSystemMove()
            elif 40<=y<=80:
                if 230<=x<=253: self.play_index(self.current-1)
                elif 263<=x<=301: self.engine.toggle()
                elif 310<=x<=345: self.next_track()
            elif 94<=y<=110: self.engine.seek((x-12)/336*self.engine.player.duration())
            self.update(); return
        self.drag_row=self.row_at(y)
        if self.drag_row is not None: return
        if 177<=y<=256 and 12<=x<=428: self.engine.seek((x-12)/416*self.engine.player.duration())
        elif 284<=y<=340:
            if 192<=x<=248: self.engine.toggle()
            elif 100<=x<=130: self.play_index(self.current-1)
            elif 310<=x<=340: self.next_track()
            elif 55<=x<=90: self.shuffle=not self.shuffle
            elif 350<=x<=390: self.repeat=(self.repeat+1)%3
            elif 140<=x<=180: self.engine.skip(-10)
            elif 260<=x<=300: self.engine.skip(10)
        elif 360<=y<=395:
            if 8<=x<=38: self.pick()
            elif 42<=x<=74: self.toggle_playlist()
            elif 310<=x<=395: self.engine.volume((x-310)/85)
            elif 400<=x<=432: self.show_settings()
        elif self.playlist_visible and 400<=y<=434 and x>=380: self.pick()
        self.update()
        if event.position().y()<44:
            if event.position().x()>406: self.close()
            elif 350<event.position().x()<380: self.showMinimized()
            elif 380<=event.position().x()<=406: self.toggle_mini()
            elif event.position().x()<350: self.windowHandle().startSystemMove()
if __name__=="__main__":
    app=QApplication(sys.argv)
    paths=[str(Path(p).resolve()) for p in sys.argv[1:] if not p.startswith("--")]
    instance=None
    if "--screenshot" not in sys.argv:
        from single_instance import SingleInstance
        instance=SingleInstance(app)
        try:
            if not instance.start(paths): sys.exit(0)
        except RuntimeError as exc:
            QMessageBox.warning(None,"AudioStudio Player",str(exc)); sys.exit(1)
    app.setWindowIcon(QIcon(str(Path(__file__).with_name('app_icon.svg')))); QFontDatabase.addApplicationFont(str(Path(__file__).with_name("Jost.ttf"))); w=Player(demo="--screenshot" in sys.argv); w.show()
    def receive_files(paths):
        if paths: w.add_paths(paths,play_new=True)
        if w.isMinimized(): w.showNormal()
        else: w.show()
        w.raise_(); w.activateWindow()
    media_keys=None
    if instance is not None:
        instance.received.connect(receive_files)
        from media_keys import MediaKeys
        media_keys=MediaKeys(app,w)
    if paths: w.add_paths(paths,play_new=True)
    if "--playlist-preview" in sys.argv: w.demo=True; w.toggle_playlist()
    if "--mini-preview" in sys.argv: w.toggle_mini()
    if "--screenshot" in sys.argv:
        from PySide6.QtCore import QTimer
        def capture():
            ok=w.grab().save("mini-preview.png" if "--mini-preview" in sys.argv else "playlist-preview.png" if "--playlist-preview" in sys.argv else "player-preview.png"); app.exit(0 if ok else 1)
        QTimer.singleShot(800,capture)
    sys.exit(app.exec())
