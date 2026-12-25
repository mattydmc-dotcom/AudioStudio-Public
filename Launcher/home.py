"""AudioStudio Home — standalone portable launcher. No network or audio processing."""
from __future__ import annotations
import colorsys
import base64
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import uuid

# Permit direct isolated portable launch as well as native EXE dispatch.
if str(Path(__file__).resolve().parent) not in sys.path:
    sys.path.insert(0,str(Path(__file__).resolve().parent))

# Official user-approved Graphite Porcelain artwork, embedded for single-file portable updates.
HOME_ICON_PNG_B64 = (
    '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'
)

GROUPS = ("Libreria e riproduzione", "Produzione e strumenti", "Software esterni")
DEFAULTS = [
    ("library", "Music Library", GROUPS[0], "#C5AD83"),
    ("player", "Player", GROUPS[0], "#A4C5B0"),
    ("video", "Video Studio", GROUPS[0], "#B0BAC6"),
    ("converter", "Audio Converter", GROUPS[1], "#8EAFCB"),
    ("video_converter", "Video Converter", GROUPS[1], "#BECA91"),
    ("normalizer", "Audio Normalizer", GROUPS[1], "#C9978B"),
    ("release", "Release Organizer", GROUPS[1], "#C48188"),
    ("downloader", "Downloader", GROUPS[1], "#B4AED0"),
    ("audacity", "Audacity", GROUPS[2], "#B0BAC6"),
    ("djstudio", "DJ.Studio", GROUPS[2], "#B0BAC6"),
]
# Keep the approved Carbon palette intact. Light mode gets deliberately
# chromatic, higher-contrast variants rather than darkening the pastel RGB.
LIGHT_ACCENTS = {
    "library": "#98631B", "player": "#26784E", "video": "#5C7189",
    "converter": "#246AA9", "video_converter": "#64752F", "normalizer": "#B65138", "release": "#A63B54",
    "downloader": "#7445AC", "mix": "#505BB0", "dj": "#087B80",
    "audacity": "#626E7B", "djstudio": "#626E7B",
}
DEFAULT_ACCENTS = {i: c for i, _, _, c in DEFAULTS}
EXTENSIONS = {".exe", ".cmd", ".bat"}

def accent_for(a, light):
    color = a["color"]
    if not light:
        return color
    if color.upper() == DEFAULT_ACCENTS.get(a["id"]):
        return LIGHT_ACCENTS[a["id"]]
    if color.upper() == "#B0BAC6":
        return "#626E7B"
    # Preserve the hue of user-supplied accents while increasing contrast.
    r, g, b = (int(color[i:i+2], 16)/255 for i in (1, 3, 5))
    h, sat, val = colorsys.rgb_to_hsv(r, g, b)
    if sat >= .12:
        sat = max(sat, .56)
    rgb = colorsys.hsv_to_rgb(h, sat, min(val, .48))
    return "#" + "".join(f"{round(c*255):02X}" for c in rgb)

def colorref(color):
    r, g, b = (int(color[i:i+2], 16) for i in (1, 3, 5))
    return r | (g << 8) | (b << 16)

def apply_native_titlebar(hwnd, dark, palette):
    """Use native Windows decorations, never change the OS-wide theme."""
    if sys.platform != "win32":
        return
    try:
        import ctypes
        from ctypes import wintypes
        set_attr = ctypes.windll.dwmapi.DwmSetWindowAttribute
        set_attr.argtypes = [wintypes.HWND, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD]
        set_attr.restype = ctypes.c_long
        def put(attr, value):
            return set_attr(hwnd, attr, ctypes.byref(value), ctypes.sizeof(value))
        if put(20, ctypes.c_int(int(dark))) != 0:
            put(19, ctypes.c_int(int(dark)))
        # On Windows 11 the caption, text and border can match Carbon exactly.
        # Older Windows versions simply ignore these optional attributes.
        for attr, key in ((35, "bg"), (36, "text"), (34, "line")):
            put(attr, wintypes.DWORD(colorref(palette[key])))
    except (AttributeError, OSError):
        pass


def defaults():
    return {"version":1,"light":False,"video_converter_added":True,"apps":[{"id":i,"name":n,"group":g,"color":c,"path":""} for i,n,g,c in DEFAULTS]}

def load(path):
    if not path.exists(): return defaults()
    obj=json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(obj,dict) or obj.get("version")!=1 or type(obj.get("light")) is not bool or not isinstance(obj.get("apps"),list):
        raise ValueError("Configurazione Home non valida.")
    ids=set()
    for a in obj["apps"]:
        if not isinstance(a,dict) or any(not isinstance(a.get(k),str) for k in ("id","name","group","color","path")):
            raise ValueError("Scheda Home non valida.")
        if not a["name"].strip() or not a["group"].strip() or a["id"] in ids:
            raise ValueError("Identità Home non valida.")
        if len(a["color"])!=7 or a["color"][0]!="#" or any(k not in "0123456789abcdefABCDEF" for k in a["color"][1:]):
            raise ValueError("Colore Home non valido.")
        ids.add(a["id"])
    # Add only the new built-in to an existing home, without replacing user order,
    # links, custom cards, preferences or previously removed cards.
    if not obj.get("video_converter_added",False):
        if "video_converter" not in ids:
            row=next(a for a in defaults()["apps"] if a["id"]=="video_converter")
            position=next((i+1 for i,a in enumerate(obj["apps"]) if a["id"]=="converter"),len(obj["apps"]))
            obj["apps"].insert(position,row)
        obj["video_converter_added"]=True
    from portable_paths import absolute
    for key in ("library_source","player_source"):
        if isinstance(obj.get(key),str):obj[key]=absolute(obj[key],path.parent.parent.parent)
    return obj

def save(path,obj):
    from portable_paths import stored
    obj=dict(obj)
    for key in ("library_source","player_source"):
        if isinstance(obj.get(key),str):obj[key]=stored(obj[key],path.parent.parent.parent)
    path.parent.mkdir(parents=True,exist_ok=True)
    fd,tmp=tempfile.mkstemp(prefix=".home-",suffix=".json",dir=path.parent)
    try:
        with os.fdopen(fd,"w",encoding="utf-8") as f:
            json.dump(obj,f,ensure_ascii=False,indent=2); f.flush(); os.fsync(f.fileno())
        os.replace(tmp,path)
    finally:
        if os.path.exists(tmp): os.unlink(tmp)

def store_path(base,path):
    path=Path(path).resolve(strict=True)
    if not path.is_file() or path.suffix.lower() not in EXTENSIONS:
        raise ValueError("Seleziona un eseguibile .exe oppure un avvio .cmd/.bat.")
    try: return path.relative_to(base.resolve()).as_posix()
    except ValueError: return str(path)

def resolve_path(base,value):
    if not value: raise ValueError("Collegamento non ancora configurato.")
    p=Path(value)
    p=(p if p.is_absolute() else base/p).resolve()
    if not p.is_file() or p.suffix.lower() not in EXTENSIONS:
        raise ValueError("Il programma non è disponibile. Ricollega il file.")
    return p

def launch(base,value):
    p=resolve_path(base,value)
    if p.suffix.lower() in {".cmd",".bat"}:
        if os.name!="nt": raise ValueError("Questo collegamento richiede Windows.")
        os.startfile(str(p),cwd=str(p.parent)) # Explicitly selected local script; no shell string construction.
    else:
        subprocess.Popen([str(p)],cwd=str(p.parent),shell=False)

def filtered_groups(apps,query):
    query=query.strip().casefold()
    out={g:[] for g in GROUPS}
    for a in apps:
        if query in (a["name"]+" "+a["group"]).casefold():
            out.setdefault(a["group"],[]).append(a)
    return [(g,rows) for g,rows in out.items() if rows]

TILE_SIZE=182
TILE_GAP=16
SIDEBAR_WIDTH=244
CONTENT_MARGIN=34

def home_columns(width):
    available=max(TILE_SIZE,width-SIDEBAR_WIDTH-2*CONTENT_MARGIN-16)
    return max(1,min(6,(available+TILE_GAP)//(TILE_SIZE+TILE_GAP)))

def blend_color(a,b,amount):
    return "#"+"".join(f"{round(int(a[i:i+2],16)*(1-amount)+int(b[i:i+2],16)*amount):02X}" for i in (1,3,5))

def home_groups(apps,query,selected=None):
    return [(g,rows) for g,rows in filtered_groups(apps,query) if selected is None or g==selected]


def self_test():
    import unittest
    from unittest.mock import patch
    class Test(unittest.TestCase):
        def test_defaults(self):
            d=defaults(); self.assertEqual(len(d["apps"]),10)
            self.assertEqual(len({a["id"] for a in d["apps"]}),10)
            self.assertNotIn("editor",{a["id"] for a in d["apps"]})
            self.assertEqual(len(filtered_groups(d["apps"],"Downloader")),1)
            self.assertEqual(filtered_groups(d["apps"],"does not exist"),[])
        def test_save_and_relocation(self):
            with tempfile.TemporaryDirectory() as tmp:
                root=Path(tmp).resolve(); base=root/"suite"; base.mkdir()
                p=base/"Programmi"/"Player.exe"; p.parent.mkdir(); p.write_bytes(b"test")
                d=defaults(); d["apps"][1]["path"]=store_path(base,p); d["light"]=True
                data=base/"Launcher"/"DATA"/"home.json"; save(data,d); self.assertEqual(load(data),d)
                dest=root/"moved"; shutil.copytree(base,dest)
                self.assertEqual(resolve_path(dest,d["apps"][1]["path"]),dest/"Programmi"/"Player.exe")
                with patch("subprocess.Popen") as run:
                    launch(dest,d["apps"][1]["path"])
                    run.assert_called_once_with([str(dest/"Programmi"/"Player.exe")],cwd=str(dest/"Programmi"),shell=False)
                with self.assertRaises(ValueError): resolve_path(dest,"missing.exe")
                bad=base/"x.txt"; bad.touch()
                with self.assertRaises(ValueError): store_path(base,bad)
                data.write_text("invalid",encoding="utf-8")
                with self.assertRaises(ValueError): load(data)
                self.assertEqual(data.read_text(),"invalid")
        def test_light_accents(self):
            def luminance(color):
                rgb = [int(color[i:i+2],16)/255 for i in (1,3,5)]
                rgb = [v/12.92 if v <= .04045 else ((v+.055)/1.055)**2.4 for v in rgb]
                return sum(v*w for v,w in zip(rgb,(.2126,.7152,.0722)))
            apps = defaults()["apps"]
            self.assertEqual(len({accent_for(a,True) for a in apps[:7]}),7)
            for a in apps:
                self.assertEqual(accent_for(a,False),a["color"])
                self.assertGreaterEqual(1.05/(luminance(accent_for(a,True))+.05),4.5)
            custom = dict(apps[0],color="#FFAAAA")
            self.assertNotEqual(accent_for(custom,True),LIGHT_ACCENTS["library"])
            self.assertEqual(accent_for(custom,False),"#FFAAAA")
        def test_grid_and_categories(self):
            self.assertEqual(home_columns(1536),6)
            self.assertEqual(home_columns(1260),4)
            self.assertEqual(home_columns(780),2)
            self.assertEqual(home_columns(640),1)
            self.assertEqual(blend_color("#202429","#C5AD83",.07),"#2C2E2F")
            apps=defaults()["apps"]
            self.assertEqual(len(home_groups(apps,"",GROUPS[2])[0][1]),2)
            self.assertEqual(home_groups(apps,"Downloader",GROUPS[0]),[])
            self.assertEqual(home_groups(apps,"Downloader",None)[0][0],GROUPS[1])
        def test_native_colorref(self):
            self.assertEqual(colorref("#123456"),0x563412)
            with patch("sys.platform","linux"):
                self.assertIsNone(apply_native_titlebar(0,True,{}))
        def test_groups_and_order(self):
            d=defaults(); rows=d["apps"]; rows.insert(0,rows.pop(1))
            self.assertEqual(filtered_groups(rows,"")[0][1][0]["id"],"player")
            rows.append({"id":"custom","name":"Tool","group":"Nuovo gruppo","color":"#AAAAAA","path":""})
            self.assertEqual(filtered_groups(rows,"tool")[0][0],"Nuovo gruppo")
    result=unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(Test))
    return 0 if result.wasSuccessful() else 1

def main():
    from PySide6.QtCore import Qt, QSize, QRect, QRectF, QPointF, QCoreApplication, QTimer, QFileInfo, QByteArray
    from PySide6.QtGui import QColor,QPainter,QPen,QFont,QFontDatabase,QFontMetrics,QIcon,QPixmap
    from PySide6.QtSvg import QSvgRenderer
    from PySide6.QtWidgets import (QApplication,QMainWindow,QWidget,QVBoxLayout,QHBoxLayout,QGridLayout,
        QLabel,QLineEdit,QPushButton,QScrollArea,QFrame,QFileDialog,QMessageBox,QInputDialog,
        QDialog,QListWidget,QDialogButtonBox,QAbstractButton,QSizePolicy,QStackedWidget,QFileIconProvider)
    ROOT=Path(__file__).resolve().parent
    BASE=ROOT.parent
    DATA=ROOT/"DATA"/"home.json"
    QCoreApplication.setAttribute(Qt.ApplicationAttribute.AA_ShareOpenGLContexts)
    app=QApplication(sys.argv)
    app.setApplicationName("AudioStudio Home")
    native_icon=QIcon()
    native_pixmap=QPixmap()
    if native_pixmap.loadFromData(QByteArray(base64.b64decode(HOME_ICON_PNG_B64)),"PNG"):
        for px in (16,20,24,32,40,48,64,128,256):
            native_icon.addPixmap(native_pixmap.scaled(px,px,Qt.KeepAspectRatio,Qt.SmoothTransformation))
        app.setWindowIcon(native_icon)
    # Jost included with the launcher under OFL; fall back only if Qt cannot load it.
    font=ROOT/"assets"/"Jost-Regular.ttf"
    if font.is_file(): QFontDatabase.addApplicationFont(str(font))
    family="Jost" if "Jost" in QFontDatabase.families() else "Segoe UI"
    app.setFont(QFont(family,11))
    try: data=load(DATA)
    except (ValueError,OSError) as exc:
        QMessageBox.critical(None,"AudioStudio",f"Impossibile leggere la configurazione. Il file è stato preservato.\n{exc}")
        return 1
    DARK={"bg":"#15181C","surface":"#202429","line":"#343B44","text":"#E8EBEE","muted":"#A0A9B2","accent":"#A9C5C6","on":"#17282A"}
    LIGHT={"bg":"#F1F3F4","surface":"#FFFFFF","line":"#CCD4D8","text":"#27343B","muted":"#576B72","accent":"#38676D","on":"#FFFFFF"}
    palette=DARK

    glyphs={'logo': 'M3 11v10M9 5v22M15 1v30M21 7v18M27 12v8', 'home': 'M3 15 16 4l13 11M6 13v15h20V13M12 28V18h8v10', 'library': 'M7 3h18M10 0h12M3 7h26v21H3z M17 12v10m0-10 7-2v10 M17 22a3 3 0 1 1-6 0 3 3 0 0 1 6 0M24 20a3 3 0 1 1-6 0 3 3 0 0 1 6 0', 'player': 'M30 16a14 14 0 1 1-28 0 14 14 0 0 1 28 0zM13 9l10 7-10 7z', 'video': 'M3 13h26v16H3zM3 9 29 2l1 5-26 7zM9 8l5 4M19 5l5 4M13 17l8 5-8 5z', 'converter': 'M28 11A13 13 0 0 0 5 7L3 11m0-7v7h7M4 21a13 13 0 0 0 23 4l2-4m0 7v-7h-7', 'video_converter': 'M4 13h24v13H4zM13 16l7 3.5-7 3.5zM28 9A13 13 0 0 0 5 5L3 9m0-7v7h7', 'normalizer': 'M3 11v10M9 5v22M15 1v30M21 7v18M27 12v8', 'release': 'M2 5h10l4 4h14v18H2z', 'downloader': 'M16 2v19M9 14l7 7 7-7M3 23v6h26v-6', 'mix': 'M5 2v6m0 7v15M16 2v17m0 7v4M27 2v10m0 7v11M8 11a3 3 0 1 1-6 0 3 3 0 0 1 6 0M19 22a3 3 0 1 1-6 0 3 3 0 0 1 6 0M30 15a3 3 0 1 1-6 0 3 3 0 0 1 6 0', 'dj': 'M3 16a13 13 0 0 1 26 0M3 15h7v13H3zM22 15h7v13h-7z', 'djstudio': 'M29 16a13 13 0 1 1-26 0 13 13 0 0 1 26 0zM20 16a4 4 0 1 1-8 0 4 4 0 0 1 8 0zM23 9l7-7', 'search': 'M22 13a9 9 0 1 1-18 0 9 9 0 0 1 18 0zM20 20l9 9', 'sun': 'M21 16a5 5 0 1 1-10 0 5 5 0 0 1 10 0zM16 2v5m0 18v5M2 16h5m18 0h5M6 6l4 4m12 12 4 4M6 26l4-4M22 10l4-4', 'gear': 'M13 2h6l1 5 4 2 5-1 3 5-4 3v4l4 3-3 5-5-1-4 2-1 3h-6l-1-3-4-2-5 1-3-5 4-3v-4l-4-3 3-5 5 1 4-2zM21 17a5 5 0 1 1-10 0 5 5 0 0 1 10 0z', 'plus': 'M16 5v22M5 16h22', 'organize': 'M4 8h24M4 16h24M4 24h24M10 4v8M22 12v8M14 20v8', 'external': 'M9 7h16v16M25 7 7 25', 'audacity': 'M3 16a13 13 0 0 1 26 0M3 15h7v13H3zM22 15h7v13h-7z', 'custom': 'M4 5h24v22H4zM10 11h12M10 17h12'}
    glyphs["moon"]="M28 20A13 13 0 0 1 12 4a13 13 0 1 0 16 16z"
    icon_provider=QFileIconProvider()
    def paint_glyph(p,key,x,y,size,color):
        path=glyphs.get(key,glyphs["custom"])
        svg=f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32"><path d="{path}" fill="none" stroke="{color}" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"/></svg>'
        renderer=QSvgRenderer(QByteArray(svg.encode("utf-8")))
        renderer.render(p,QRectF(x,y,size,size))
    def glyph_icon(key,color,size=20):
        pix=QPixmap(size,size);pix.fill(Qt.transparent)
        p=QPainter(pix);p.setRenderHint(QPainter.Antialiasing);paint_glyph(p,key,0,0,size,color);p.end()
        return QIcon(pix)
    def font(px):
        f=QFont(family);f.setPixelSize(px);return f
    def box(p,r,fill,stroke=None,radius=6):
        p.setBrush(QColor(fill));p.setPen(QPen(QColor(stroke),1) if stroke else Qt.NoPen)
        p.drawRoundedRect(r,radius,radius)
    def is_external(a):
        return a["id"] in ("audacity","djstudio") or a["id"] not in DEFAULT_ACCENTS
    def native_app_icon(a):
        if not is_external(a) or not a["path"]:return QIcon()
        try:
            path=resolve_path(BASE,a["path"])
            if path.suffix.lower()==".exe":
                return icon_provider.icon(QFileInfo(str(path)))
        except (ValueError,OSError):pass
        return QIcon()
    class Tile(QAbstractButton):
        def __init__(self,a):
            super().__init__();self.a=a;self.setText(a["name"]);self.setAccessibleName(a["name"])
            self.setCursor(Qt.PointingHandCursor);self.setFixedSize(TILE_SIZE,TILE_SIZE)
            self.setToolTip("Apri Video Converter" if a["id"]=="video_converter" else a["path"] or "Seleziona il percorso del programma al primo avvio")
            self.original_icon=native_app_icon(a)
        def sizeHint(self):return QSize(TILE_SIZE,TILE_SIZE)
        def paintEvent(self,event):
            p=QPainter(self);p.setRenderHint(QPainter.Antialiasing);c=palette
            accent=accent_for(self.a,data["light"])
            active=self.underMouse() or self.isDown()
            fill=blend_color(c["surface"],accent,.07 if not data["light"] else .055)
            edge=blend_color(c["line"],accent,.18)
            if active:fill=blend_color(c["surface"],accent,.22 if not data["light"] else .17)
            if active or self.hasFocus():edge=accent
            box(p,QRectF(.5,.5,self.width()-1,self.height()-1),fill,edge,11)
            x=(self.width()-66)/2
            box(p,QRectF(x,36,66,66),blend_color(c["surface"],accent,.12 if not data["light"] else .09),None,14)
            if not self.original_icon.isNull():
                self.original_icon.paint(p,QRect(round(x+12),48,42,42))
            else:paint_glyph(p,self.a["id"],x+12,48,42,accent)
            p.setFont(font(16));p.setPen(QColor(accent))
            name=self.a["name"];fm=QFontMetrics(p.font())
            if fm.horizontalAdvance(name)>self.width()-16:
                name=fm.elidedText(name,Qt.ElideRight,self.width()-16)
            p.drawText(QRectF(8,113,self.width()-16,40),Qt.AlignCenter,name)
            if is_external(self.a):paint_glyph(p,"external",self.width()-25,11,15,c["muted"])
            p.end()
    class Logo(QWidget):
        def __init__(self):
            super().__init__();self.setFixedSize(27,27);self.setAccessibleName("AudioStudio")
        def paintEvent(self,event):
            p=QPainter(self);p.setRenderHint(QPainter.Antialiasing);paint_glyph(p,"logo",0,0,27,palette["accent"]);p.end()
    class HeaderButton(QAbstractButton):
        def __init__(self,key,label,callback):
            super().__init__();self.key=key;self.setFixedSize(34,34);self.setToolTip(label);self.setAccessibleName(label)
            self.setCursor(Qt.PointingHandCursor);self.clicked.connect(callback)
        def paintEvent(self,event):
            p=QPainter(self);p.setRenderHint(QPainter.Antialiasing);c=palette
            box(p,QRectF(.5,.5,33,33),c["surface"],c["accent"] if self.underMouse() or self.hasFocus() else c["line"],6)
            paint_glyph(p,self.key,8,8,18,c["text"]);p.end()
    class NavButton(QAbstractButton):
        def __init__(self,key,label,callback):
            super().__init__();self.key=key;self.setText(label);self.setAccessibleName(label);self.setToolTip(label)
            self.selected=False;self.setFixedHeight(44);self.setSizePolicy(QSizePolicy.Expanding,QSizePolicy.Fixed)
            self.setCursor(Qt.PointingHandCursor);self.clicked.connect(callback)
        def paintEvent(self,event):
            p=QPainter(self);p.setRenderHint(QPainter.Antialiasing);c=palette
            color=c["muted"]
            if self.selected:
                color=c["accent"]
                box(p,QRectF(0,0,self.width(),44),blend_color(c["bg"],c["accent"],.12 if data["light"] else .17),None,6)
                box(p,QRectF(0,7,2,30),c["accent"],None,1)
            elif self.underMouse() or self.hasFocus():
                box(p,QRectF(0,0,self.width(),44),blend_color(c["bg"],c["accent"],.07),None,6)
            paint_glyph(p,self.key,14,12,20,color)
            p.setPen(QColor(color));p.setFont(font(14))
            p.drawText(QRectF(45,0,self.width()-53,44),Qt.AlignVCenter|Qt.AlignLeft,QFontMetrics(p.font()).elidedText(self.text(),Qt.ElideRight,self.width()-53))
            p.end()

    class Window(QMainWindow):
        def __init__(self):
            super().__init__();self.setWindowTitle("AudioStudio 1.0");self.setWindowIcon(native_icon);self.resize(1536,930);self.setMinimumSize(640,510);self.cols=0
            self.selected_group=None;self.nav_buttons={};self.nav_signature=None
            self.pages=QStackedWidget();self.pages.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Ignored);self.setCentralWidget(self.pages);self.library=None;self.player=None;self.converter=None;self.video_converter=None;self.normalizer=None;self.release=None;self.downloader=None;self.player_return_geometry=None;self.player_layout_mode=None;self.home_page=QWidget();root=self.home_page;self.pages.addWidget(root);root.setObjectName("root")
            outer=QHBoxLayout(root);outer.setContentsMargins(0,0,0,0);outer.setSpacing(0)
            sidebar=QFrame();sidebar.setObjectName("homeSidebar");sidebar.setFixedWidth(SIDEBAR_WIDTH);side=QVBoxLayout(sidebar);side.setContentsMargins(0,0,0,0);side.setSpacing(0);outer.addWidget(sidebar)
            brandbar=QFrame();brandbar.setObjectName("homeBrandBar");brandbar.setFixedHeight(74);brandrow=QHBoxLayout(brandbar);brandrow.setContentsMargins(26,0,0,0);brandrow.setSpacing(11);brandrow.addWidget(Logo());brand=QLabel("AudioStudio");brand.setObjectName("brand");brandrow.addWidget(brand);brandrow.addStretch();side.addWidget(brandbar)
            nav_scroll=QScrollArea();nav_scroll.setWidgetResizable(True);nav_scroll.setFrameShape(QFrame.NoFrame);nav_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff);nav_scroll.setObjectName("homeNavScroll");side.addWidget(nav_scroll,1)
            nav_widget=QWidget();nav_widget.setObjectName("homeNavContent");nav_scroll.setWidget(nav_widget)
            self.nav_layout=QVBoxLayout(nav_widget);self.nav_layout.setContentsMargins(15,24,14,8);self.nav_layout.setSpacing(7)
            bottom=QWidget();bottom.setObjectName("homeNavContent");bl=QVBoxLayout(bottom);bl.setContentsMargins(15,0,14,18);bl.setSpacing(1)
            line=QFrame();line.setObjectName("rule");line.setFixedHeight(1);bl.addWidget(line);bl.addSpacing(9)
            bl.addWidget(NavButton("organize","Organizza",self.organize));bl.addWidget(NavButton("plus","Aggiungi software",self.add));side.addWidget(bottom)
            main=QWidget();maincol=QVBoxLayout(main);maincol.setContentsMargins(0,0,0,0);maincol.setSpacing(0);outer.addWidget(main,1)
            bar=QFrame();bar.setObjectName("header");bar.setFixedHeight(74);h=QHBoxLayout(bar);h.setContentsMargins(30,0,30,0);h.setSpacing(14)
            self.query=QLineEdit();self.query.setObjectName("homeSearch");self.query.setFixedHeight(40);self.query.setPlaceholderText("Cerca un software…");self.search_icon=self.query.addAction(QIcon(),QLineEdit.LeadingPosition);self.query.textChanged.connect(self.rebuild);h.addWidget(self.query,1)
            self.theme=HeaderButton("sun","Passa al tema chiaro",self.toggle_theme);h.addWidget(self.theme)
            settings=HeaderButton("gear","Impostazioni",self.settings);h.addWidget(settings);maincol.addWidget(bar)
            scroll=QScrollArea();scroll.setWidgetResizable(True);scroll.setFrameShape(QFrame.NoFrame);scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff);maincol.addWidget(scroll,1)
            self.content=QWidget();scroll.setWidget(self.content);self.layout=QVBoxLayout(self.content);self.layout.setContentsMargins(CONTENT_MARGIN,20,CONTENT_MARGIN,30);self.layout.setSpacing(0)
            self.sections=QVBoxLayout();self.sections.setSpacing(39);self.layout.addLayout(self.sections);self.layout.addStretch(1)
            self.video_page=None;self.video_process=None;self.video_session=None
            self.video_timer=QTimer(self);self.video_timer.setInterval(100);self.video_timer.timeout.connect(self.poll_video)
            self.video_verified=False;self.video_full=False;self.video_geometry=None;self.video_last_theme=None
            app.aboutToQuit.connect(self.close_video)
            self.apply_theme();self.rebuild()
        def apply_theme(self):
            nonlocal palette
            palette=LIGHT if data["light"] else DARK;c=palette
            self.theme.key="moon" if data["light"] else "sun"
            label="Passa al tema scuro" if data["light"] else "Passa al tema chiaro"
            self.theme.setToolTip(label);self.theme.setAccessibleName(label);self.theme.update()
            self.search_icon.setIcon(glyph_icon("search",c["muted"],18))
            side_bg="#E8ECEE" if data["light"] else "#171B20"
            side_line="#CCD4D8" if data["light"] else "#30363C"
            app.setStyleSheet(f"""
            QWidget{{background:{c['bg']};color:{c['text']};font-family:"{family}";}}
            #homeSidebar{{background:{side_bg};border-right:1px solid {side_line};}}
            #homeBrandBar{{background:{side_bg};border-bottom:1px solid {side_line};}}
            #homeBrandBar QLabel{{background:transparent;}} #homeBrandBar QWidget{{background:transparent;}}
            #homeNavContent,#homeNavScroll{{background:{side_bg};}}
            #header{{background:{c['bg']};border-bottom:1px solid {c['line']};}}
            QLabel#brand{{font-size:20px;font-weight:400;}} QLabel#title{{font-size:25px;font-weight:500;}}
            QLabel#section{{font-size:20px;color:{c['text']};font-weight:400;}}
            QPushButton,QLineEdit{{background:{c['surface']};border:1px solid {c['line']};border-radius:5px;padding:8px 13px;}}
            QPushButton:hover,QLineEdit:focus{{border:1px solid {c['accent']};}}
            QPushButton#primary{{background:{c['accent']};color:{c['on']};font-weight:500;}}
            QLineEdit{{min-height:22px;}} QLineEdit#homeSearch{{padding:0 12px;border-radius:7px;font-size:14px;min-height:0;}}
            QListWidget{{background:{c['surface']};border:1px solid {c['line']};padding:5px;}}
            QListWidget::item{{padding:8px;}} QListWidget::item:selected{{background:{c['accent']};color:{c['on']};}}
            QScrollArea{{border:0;}} QFrame#rule{{background:{c['line']};max-height:1px;}}
            """)
            if self.isVisible(): self.apply_native_theme()
        def apply_native_theme(self):
            apply_native_titlebar(int(self.winId()),not data["light"],palette)
        def showEvent(self,event):
            super().showEvent(event)
            self.apply_native_theme()
        def persist(self):
            try:save(DATA,data);return True
            except OSError as exc:QMessageBox.warning(self,"AudioStudio",f"Impossibile salvare la configurazione:\n{exc}");return False
        def select_group(self,group):
            self.selected_group=group;self.rebuild()
        def sync_navigation(self):
            names=tuple(dict.fromkeys([*GROUPS,*[a["group"] for a in data["apps"]]]))
            if self.selected_group is not None and self.selected_group not in names:self.selected_group=None
            if names!=self.nav_signature:
                while self.nav_layout.count():
                    it=self.nav_layout.takeAt(0)
                    if it.widget():it.widget().deleteLater()
                self.nav_buttons={}
                for group in (None,*names):
                    key={None:"home",GROUPS[0]:"library",GROUPS[1]:"mix",GROUPS[2]:"external"}.get(group,"custom")
                    b=NavButton(key,group or "Home",lambda checked=False,g=group:self.select_group(g))
                    self.nav_buttons[group]=b;self.nav_layout.addWidget(b)
                self.nav_layout.addStretch(1);self.nav_signature=names
            for group,b in self.nav_buttons.items():
                b.selected=group==self.selected_group;b.update()
        def rebuild(self,*_):
            self.sync_navigation()
            while self.sections.count():
                it=self.sections.takeAt(0)
                if it.widget():it.widget().deleteLater()
            self.cols=home_columns(self.width())
            groups=home_groups(data["apps"],self.query.text(),self.selected_group)
            if not groups:
                label=QLabel("Nessun software corrispondente.");self.sections.addWidget(label);return
            for group,rows in groups:
                section=QWidget();v=QVBoxLayout(section);v.setContentsMargins(0,0,0,0);v.setSpacing(10)
                label=QLabel(group);label.setObjectName("section");label.setFixedHeight(26);v.addWidget(label)
                grid=QGridLayout();grid.setContentsMargins(0,0,0,0);grid.setSpacing(TILE_GAP);grid.setAlignment(Qt.AlignLeft|Qt.AlignTop)
                for col in range(self.cols):grid.setColumnMinimumWidth(col,TILE_SIZE)
                for idx,a in enumerate(rows):
                    b=Tile(a);b.clicked.connect(lambda checked=False,a=a:self.open(a));grid.addWidget(b,idx//self.cols,idx%self.cols,Qt.AlignLeft|Qt.AlignTop)
                v.addLayout(grid);self.sections.addWidget(section)
        def resizeEvent(self,event):
            super().resizeEvent(event)
            if hasattr(self,"sections") and home_columns(self.width())!=self.cols:self.rebuild()
        def choose(self,a):
            filename,_=QFileDialog.getOpenFileName(self,"Collega "+a["name"],str(BASE),"Programmi (*.exe *.cmd *.bat)")
            if not filename:return False
            try:new=store_path(BASE,filename)
            except (OSError,ValueError) as e:QMessageBox.warning(self,"Collegamento",str(e));return False
            old=a["path"];a["path"]=new
            if not self.persist():a["path"]=old;return False
            self.rebuild();return True
        def show_home(self):
            self.pages.setCurrentWidget(self.home_page);self.setWindowTitle("AudioStudio 1.0");self.setMinimumSize(640,510)
            if self.player_return_geometry is not None:
                if self.windowFlags()&Qt.WindowStaysOnTopHint:self.setWindowFlag(Qt.WindowStaysOnTopHint,False);self.show()
                self.restoreGeometry(self.player_return_geometry);self.player_return_geometry=None;self.player_layout_mode=None
            self.apply_theme()
        def open_library(self,a):
            if self.library is None:
                try:
                    sys.path.insert(0,str(ROOT))
                    from library_host import find_source,mount
                    source=None
                    saved=data.get("library_source")
                    if isinstance(saved,str) and Path(saved).is_dir():source=Path(saved)
                    if source is None and a["path"]:
                        try:source=find_source(resolve_path(BASE,a["path"]))
                        except ValueError:pass
                    if source is None:
                        picked=QFileDialog.getExistingDirectory(self,"Seleziona il sorgente Music Library collaudato",str(BASE))
                        if not picked:return
                        source=Path(picked)
                    self.library=mount(source,self,self.show_home,data["light"],self.toggle_theme)
                    self.pages.addWidget(self.library)
                    data["library_source"]=str(source);self.persist()
                    app.aboutToQuit.connect(self.library.close_library)
                except (ImportError,RuntimeError,ValueError,OSError) as exc:
                    QMessageBox.warning(self,"Music Library",str(exc));return
            self.library.set_library_theme(data["light"])
            self.pages.setCurrentWidget(self.library);self.setWindowTitle("AudioStudio — Music Library");self.setMinimumSize(1100,680)
            self.library.setFocus()
        def player_layout(self,view):
            if self.pages.currentWidget() is not view:return
            mode=view.mode;changed=mode!=self.player_layout_mode
            if mode=='full':
                self.setMinimumSize(900,575)
                if changed and self.player_return_geometry is not None:self.restoreGeometry(self.player_return_geometry)
            else:
                w,h=view.logical_size();self.setMinimumSize(0,0)
                if self.isMaximized():self.showNormal()
                self.resize(w,h)
            if bool(self.windowFlags()&Qt.WindowStaysOnTopHint)!=view.pinned:
                self.setWindowFlag(Qt.WindowStaysOnTopHint,view.pinned);self.show()
            self.player_layout_mode=mode;self.apply_native_theme()
        def show_player(self):
            if self.player is None:return
            if self.pages.currentWidget() is not self.player:
                self.player_return_geometry=self.saveGeometry();self.player_layout_mode=None
            self.player.set_player_theme(data["light"])
            self.pages.setCurrentWidget(self.player);self.setWindowTitle("AudioStudio — Player")
            self.player_layout(self.player);self.player.setFocus()
        def open_player(self,a):
            if self.player is None:
                try:
                    sys.path.insert(0,str(ROOT))
                    from player_host import verify_source,mount,ForwardedPlayer
                    from player_standalone import register_windows,remember_launch
                    source=None
                    saved=data.get("player_source")
                    if isinstance(saved,str) and Path(saved).is_dir():source=Path(saved)
                    if source is None:
                        picked=QFileDialog.getExistingDirectory(self,"Seleziona il sorgente AudioStudio Player",str(BASE))
                        if not picked:return
                        source=Path(picked)
                    verify_source(source)
                    self.player=mount(source,self,self.show_home,data["light"],self.toggle_theme,self.show_player,on_layout=self.player_layout,on_register=lambda:register_windows(self))
                    self.pages.addWidget(self.player)
                    data["player_source"]=str(source);self.persist();remember_launch(source,data["light"])
                    app.aboutToQuit.connect(self.player.close_player)
                except ForwardedPlayer:
                    return
                except (ImportError,RuntimeError,ValueError,OSError) as exc:
                    QMessageBox.warning(self,"AudioStudio Player",str(exc));return
            self.show_player()
        def open_video(self,a):
            if sys.platform!="win32":
                QMessageBox.warning(self,"Video Studio","L'integrazione nativa richiede Windows.");return
            if self.video_process is not None:return
            try:
                exe=resolve_path(BASE,a["path"])
                if exe.suffix.lower()!=".exe":raise ValueError("Seleziona VideoStudio.exe")
            except ValueError:
                filename,_=QFileDialog.getOpenFileName(self,"Collega VideoStudio.exe (nuova versione integrata)",str(BASE),"Eseguibili (*.exe)")
                if not filename:return
                try:exe=Path(filename).resolve(strict=True);a["path"]=store_path(BASE,exe)
                except (OSError,ValueError) as exc:QMessageBox.warning(self,"Video Studio",str(exc));return
                if not self.persist():return
            try:
                self.video_session=tempfile.TemporaryDirectory(prefix="AudioStudio-Video-")
                self.video_state=Path(self.video_session.name)/"state.json"
                self.video_page=QWidget()
                self.video_page.setAttribute(Qt.WidgetAttribute.WA_NativeWindow,True)
                self.video_page.setObjectName("videoNativeHost")
                self.video_page.setStyleSheet("#videoNativeHost {background:#15191C;}")
                self.pages.addWidget(self.video_page);self.pages.setCurrentWidget(self.video_page)
                self.setWindowTitle("AudioStudio — Video Studio");self.setMinimumSize(820,510)
                handle=int(self.video_page.winId())
                args=[str(exe),"--suite-parent",str(handle),"--suite-state",str(self.video_state)]
                if data["light"]:args.append("--suite-light")
                self.video_verified=False;self.video_full=False;self.video_geometry=None;self.video_last_theme=data["light"]
                self.video_started=time.monotonic()
                self.video_process=subprocess.Popen(args,cwd=str(exe.parent),shell=False)
                self.video_timer.start()
            except (OSError,RuntimeError,ValueError) as exc:
                self.finish_video(f"Impossibile aprire Video Studio: {exc}")
        def video_window_owned(self,state):
            # Acknowledgement from the child is validated against the real HWND.
            import ctypes
            from ctypes import wintypes
            try:
                hwnd=int(state["hwnd"]);pid=wintypes.DWORD()
                api=ctypes.WinDLL("user32",use_last_error=True)
                api.GetWindowThreadProcessId.argtypes=[wintypes.HWND,ctypes.POINTER(wintypes.DWORD)]
                api.GetWindowThreadProcessId.restype=wintypes.DWORD
                api.GetParent.argtypes=[wintypes.HWND];api.GetParent.restype=wintypes.HWND
                api.GetWindowThreadProcessId(hwnd,ctypes.byref(pid))
                return bool(hwnd and pid.value==self.video_process.pid and int(api.GetParent(hwnd) or 0)==int(self.video_page.winId()))
            except (KeyError,ValueError,OSError,TypeError):return False
        def poll_video(self):
            if self.video_process is None:return
            code=self.video_process.poll()
            if code is not None:
                self.finish_video(None if code==0 and self.video_verified else f"Video Studio non si è aperto nella suite (codice {code}). Verifica di aver collegato la versione integrata.");return
            try:state=json.loads(self.video_state.read_text(encoding="utf-8"))
            except (OSError,ValueError):state=None
            if isinstance(state,dict) and self.video_window_owned(state):
                self.video_verified=True
                light=state.get("light")
                if type(light) is bool and light!=self.video_last_theme:
                    self.video_last_theme=light
                    if light!=data["light"]:self.toggle_theme()
                full=state.get("fullscreen")
                if type(full) is bool and full!=self.video_full:
                    if full:
                        self.video_geometry=self.saveGeometry()
                        self.video_was_maximized=self.isMaximized()
                        self.showFullScreen()
                    else:self.restore_video_window()
                    self.video_full=full
            if not self.video_verified and time.monotonic()-self.video_started>15:
                self.finish_video("La versione collegata non supporta l'integrazione o non risponde. Ricollega il nuovo VideoStudio.exe tramite Organizza.")
        def restore_video_window(self):
            if self.video_geometry is not None:
                self.showNormal();self.restoreGeometry(self.video_geometry)
                if self.video_was_maximized:self.showMaximized()
                self.video_geometry=None
            self.video_full=False
        def close_video(self):
            self.video_timer.stop()
            proc=self.video_process;self.video_process=None
            if proc is not None and proc.poll() is None:
                try:
                    Path(str(self.video_state)+".quit").touch()
                    proc.wait(timeout=1.5)
                except (OSError,subprocess.TimeoutExpired):
                    try:proc.terminate();proc.wait(timeout=1)
                    except (OSError,subprocess.TimeoutExpired):
                        try:proc.kill();proc.wait(timeout=1)
                        except (OSError,subprocess.TimeoutExpired):pass
            if self.video_session is not None:
                try:self.video_session.cleanup()
                except OSError:pass
                self.video_session=None
        def finish_video(self,error=None):
            self.close_video();self.restore_video_window();self.show_home()
            if self.video_page is not None:
                self.pages.removeWidget(self.video_page);self.video_page.deleteLater();self.video_page=None
            if error:QMessageBox.warning(self,"Video Studio",error)
        def open_converter(self,a):
            if self.converter is None:
                try:
                    sys.path.insert(0,str(ROOT))
                    from converter_host import mount
                    folders=[BASE/"Engine",BASE,ROOT/"Engine"]
                    for item in [a]+[x for x in data["apps"] if x["id"] in ("video","library","normalizer")]:
                        try:
                            location=resolve_path(BASE,item["path"]).parent
                            folders.extend([location/"Engine",location])
                        except (OSError,ValueError):pass
                    runtime=Path(sys.executable).resolve()
                    if len(runtime.parents)>3:
                        folders.append(runtime.parents[3]/"AudioStudioMusicLibrary"/"Engine")
                    source=data.get("library_source")
                    if isinstance(source,str) and source:
                        folders.extend([Path(source)/"Engine",Path(source)/"AudioStudioMusicLibrary"/"Engine"])
                    self.converter=mount(self,self.show_home,data["light"],self.toggle_theme,engine_folders=folders,data_dir=ROOT/"DATA")
                    self.pages.addWidget(self.converter)
                    app.aboutToQuit.connect(self.converter.close_converter)
                except (ImportError,RuntimeError,ValueError,OSError) as exc:
                    QMessageBox.warning(self,"Audio Converter",str(exc));return
            self.converter.set_converter_theme(data["light"]);self.pages.setCurrentWidget(self.converter)
            self.setWindowTitle("AudioStudio — Audio Converter");self.setMinimumSize(980,600);self.converter.setFocus()
        def open_video_converter(self,a):
            if self.video_converter is None:
                try:
                    sys.path.insert(0,str(ROOT))
                    from video_converter_host import mount
                    folders=[BASE/"Engine",BASE,ROOT/"Engine"]
                    for item in [a]+[x for x in data["apps"] if x["id"] in ("video","library","normalizer")]:
                        try:
                            location=resolve_path(BASE,item["path"]).parent
                            folders.extend([location/"Engine",location])
                        except (OSError,ValueError):pass
                    runtime=Path(sys.executable).resolve()
                    if len(runtime.parents)>3:
                        folders.append(runtime.parents[3]/"AudioStudioMusicLibrary"/"Engine")
                    source=data.get("library_source")
                    if isinstance(source,str) and source:
                        folders.extend([Path(source)/"Engine",Path(source)/"AudioStudioMusicLibrary"/"Engine"])
                    self.video_converter=mount(self,self.show_home,data["light"],self.toggle_theme,engine_folders=folders,data_dir=ROOT/"DATA")
                    self.pages.addWidget(self.video_converter)
                    app.aboutToQuit.connect(self.video_converter.close_video_converter)
                except (ImportError,RuntimeError,ValueError,OSError) as exc:
                    QMessageBox.warning(self,"Video Converter",str(exc));return
            self.video_converter.set_video_converter_theme(data["light"]);self.pages.setCurrentWidget(self.video_converter)
            self.setWindowTitle("AudioStudio — Video Converter");self.setMinimumSize(1100,650);self.video_converter.setFocus()
        def open_normalizer(self,a):
            if self.normalizer is None:
                try:
                    sys.path.insert(0,str(ROOT))
                    from normalizer_host import mount
                    folders=[BASE/"Engine",BASE,ROOT/"Engine"]
                    for item in [a]+[x for x in data["apps"] if x["id"] in ("video","library","converter")]:
                        try:
                            location=resolve_path(BASE,item["path"]).parent
                            folders.extend([location/"Engine",location])
                        except (OSError,ValueError):pass
                    runtime=Path(sys.executable).resolve()
                    if len(runtime.parents)>3:
                        folders.append(runtime.parents[3]/"AudioStudioMusicLibrary"/"Engine")
                    source=data.get("library_source")
                    if isinstance(source,str) and source:
                        folders.extend([Path(source)/"Engine",Path(source)/"AudioStudioMusicLibrary"/"Engine"])
                    self.normalizer=mount(self,self.show_home,data["light"],self.toggle_theme,engine_folders=folders,data_dir=ROOT/"DATA")
                    self.pages.addWidget(self.normalizer)
                    app.aboutToQuit.connect(self.normalizer.close_normalizer)
                except (ImportError,RuntimeError,ValueError,OSError) as exc:
                    QMessageBox.warning(self,"Audio Normalizer",str(exc));return
            self.normalizer.set_normalizer_theme(data["light"]);self.pages.setCurrentWidget(self.normalizer)
            self.setWindowTitle("AudioStudio — Audio Normalizer");self.setMinimumSize(980,600);self.normalizer.setFocus()
        def open_release(self,a):
            if self.release is None:
                try:
                    sys.path.insert(0,str(ROOT))
                    from release_host import mount
                    folders=[BASE/"Engine",BASE,ROOT/"Engine"]
                    for item in [a]+[x for x in data["apps"] if x["id"] in ("video","library","converter","normalizer")]:
                        try:
                            location=resolve_path(BASE,item["path"]).parent
                            folders.extend([location/"Engine",location])
                        except (OSError,ValueError):pass
                    runtime=Path(sys.executable).resolve()
                    if len(runtime.parents)>3:
                        folders.append(runtime.parents[3]/"AudioStudioMusicLibrary"/"Engine")
                    source=data.get("library_source")
                    if isinstance(source,str) and source:
                        folders.extend([Path(source)/"Engine",Path(source)/"AudioStudioMusicLibrary"/"Engine"])
                    self.release=mount(self,self.show_home,data["light"],self.toggle_theme,engine_folders=folders,data_dir=ROOT/"DATA")
                    self.pages.addWidget(self.release)
                except (ImportError,RuntimeError,ValueError,OSError) as exc:
                    QMessageBox.warning(self,"Release Organizer",str(exc));return
            self.release.set_release_theme(data["light"]);self.pages.setCurrentWidget(self.release)
            self.setWindowTitle("AudioStudio — Release Organizer");self.setMinimumSize(980,600);self.release.setFocus()
        def open_downloader(self,a):
            if self.downloader is None:
                try:
                    sys.path.insert(0,str(ROOT))
                    from downloader_host import mount
                    folders=[BASE/"Engine",BASE,ROOT/"Engine"]
                    for item in [a]+[x for x in data["apps"] if x["id"] in ("video","library","converter","normalizer","release")]:
                        try:
                            location=resolve_path(BASE,item["path"]).parent
                            folders.extend([location/"Engine",location])
                        except (OSError,ValueError):pass
                    runtime=Path(sys.executable).resolve()
                    if len(runtime.parents)>3:
                        folders.append(runtime.parents[3]/"AudioStudioMusicLibrary"/"Engine")
                    source=data.get("library_source")
                    if isinstance(source,str) and source:
                        folders.extend([Path(source)/"Engine",Path(source)/"AudioStudioMusicLibrary"/"Engine"])
                    self.downloader=mount(self,self.show_home,data["light"],self.toggle_theme,engine_folders=folders,data_dir=ROOT/"DATA")
                    self.pages.addWidget(self.downloader)
                    app.aboutToQuit.connect(self.downloader.close_downloader)
                except (ImportError,RuntimeError,ValueError,OSError) as exc:
                    QMessageBox.warning(self,"Downloader",str(exc));return
            self.downloader.set_downloader_theme(data["light"]);self.pages.setCurrentWidget(self.downloader)
            self.setWindowTitle("AudioStudio — Downloader");self.setMinimumSize(980,600);self.downloader.setFocus()
        def closeEvent(self,event):
            if self.video_converter is not None and self.video_converter.running:
                self.video_converter.request_stop()
                QMessageBox.information(self,"Video Converter","Interruzione richiesta. Chiudi AudioStudio al termine dell’interruzione.")
                event.ignore();return
            if self.downloader is not None and self.downloader.running:
                self.downloader.request_stop()
                QMessageBox.information(self,"Downloader","Interruzione richiesta. Il download in corso verrà completato; chiudi AudioStudio al termine.")
                event.ignore();return
            if self.release is not None and self.release.running:
                QMessageBox.information(self,"Release Organizer","Attendi il completamento dell’operazione prima di chiudere AudioStudio.")
                event.ignore();return
            if self.normalizer is not None and self.normalizer.running:
                self.normalizer.request_stop()
                QMessageBox.information(self,"Audio Normalizer","Interruzione richiesta. Il file in corso verrà completato; chiudi AudioStudio al termine.")
                event.ignore();return
            if self.converter is not None and self.converter.running:
                self.converter.request_stop()
                QMessageBox.information(self,"Audio Converter","Interruzione richiesta. Il file in corso verrà completato; chiudi AudioStudio al termine della conversione.")
                event.ignore();return
            super().closeEvent(event)
        def open(self,a):
            if a["id"]=="downloader":
                self.open_downloader(a);return
            if a["id"]=="release":
                self.open_release(a);return
            if a["id"]=="normalizer":
                self.open_normalizer(a);return
            if a["id"]=="converter":
                self.open_converter(a);return
            if a["id"]=="video_converter":
                self.open_video_converter(a);return
            if a["id"]=="video":
                self.open_video(a);return
            if a["id"]=="player":
                self.open_player(a);return
            if a["id"]=="library":
                self.open_library(a);return
            try:resolve_path(BASE,a["path"])
            except ValueError:
                if not self.choose(a):return
            try:launch(BASE,a["path"])
            except (OSError,ValueError) as e:QMessageBox.warning(self,"Avvio non riuscito",str(e))
        def add(self):
            name,ok=QInputDialog.getText(self,"Aggiungi software","Nome:")
            if not ok or not name.strip():return
            a={"id":uuid.uuid4().hex,"name":name.strip(),"group":GROUPS[2],"color":"#B0BAC6","path":""}
            filename,_=QFileDialog.getOpenFileName(self,"Seleziona programma",str(BASE),"Programmi (*.exe *.cmd *.bat)")
            if not filename:return
            try:a["path"]=store_path(BASE,filename)
            except (OSError,ValueError) as e:QMessageBox.warning(self,"Collegamento",str(e));return
            data["apps"].append(a)
            if not self.persist():data["apps"].pop()
            self.selected_group=GROUPS[2];self.query.clear();self.rebuild()
        def toggle_theme(self):
            data["light"]=not data["light"]
            if not self.persist():data["light"]=not data["light"]
            self.apply_theme();self.rebuild()
            if self.library is not None:self.library.set_library_theme(data["light"])
            if self.converter is not None:self.converter.set_converter_theme(data["light"])
            if self.video_converter is not None:self.video_converter.set_video_converter_theme(data["light"])
            if self.normalizer is not None:self.normalizer.set_normalizer_theme(data["light"])
            if self.release is not None:self.release.set_release_theme(data["light"])
            if self.downloader is not None:self.downloader.set_downloader_theme(data["light"])
            if self.player is not None:
                self.player.set_player_theme(data["light"])
                try:
                    from player_standalone import remember_launch
                    remember_launch(data["player_source"],data["light"])
                except (OSError,ValueError,KeyError):pass
        def settings(self):
            QMessageBox.information(self,"Impostazioni Home","I collegamenti e il tema vengono conservati localmente.\n\nUsa Organizza per modificare i collegamenti, l'ordine o le categorie.\n\nConfigurazione: "+str(DATA))
        def organize(self):
            dlg=QDialog(self);dlg.setWindowTitle("Organizza software");dlg.resize(630,550)
            v=QVBoxLayout(dlg);lst=QListWidget();v.addWidget(lst)
            def refresh(row=0):
                lst.clear()
                for a in data["apps"]:lst.addItem(a["group"]+"  ·  "+a["name"]+("  ✓" if a["path"] else ""))
                if lst.count():lst.setCurrentRow(max(0,min(row,lst.count()-1)))
            def move(delta):
                i=lst.currentRow();j=i+delta
                if i<0 or j<0 or j>=len(data["apps"]):return
                rows=data["apps"];rows[i],rows[j]=rows[j],rows[i]
                if not self.persist():rows[i],rows[j]=rows[j],rows[i];return
                refresh(j);self.rebuild()
            def relink():
                i=lst.currentRow()
                if i>=0:self.choose(data["apps"][i]);refresh(i)
            def group():
                i=lst.currentRow()
                if i<0:return
                a=data["apps"][i];g,ok=QInputDialog.getText(dlg,"Categoria","Nome categoria:",text=a["group"])
                if ok and g.strip():
                    prev=a["group"];a["group"]=g.strip()
                    if not self.persist():a["group"]=prev
                    refresh(i);self.rebuild()
            def remove():
                i=lst.currentRow()
                if i<0:return
                if QMessageBox.question(dlg,"Rimuovi scheda","Rimuovere il collegamento dalla Home? Nessun file verrà eliminato.")!=QMessageBox.Yes:return
                row=data["apps"].pop(i)
                if not self.persist():data["apps"].insert(i,row)
                refresh(i);self.rebuild()
            buttons=QHBoxLayout()
            for title,fn in [("↑",lambda:move(-1)),("↓",lambda:move(1)),("Collega file…",relink),("Categoria…",group),("Rimuovi",remove)]:
                b=QPushButton(title);b.clicked.connect(fn);buttons.addWidget(b)
            v.addLayout(buttons);done=QDialogButtonBox(QDialogButtonBox.Close);done.rejected.connect(dlg.reject);v.addWidget(done);refresh();dlg.exec()
    view=Window();view.show();return app.exec()

if __name__=="__main__":
    sys.exit(self_test() if "--self-test" in sys.argv else main())

