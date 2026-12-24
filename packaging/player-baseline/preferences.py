import json
import sys
from pathlib import Path
from PySide6.QtWidgets import QDialog, QVBoxLayout, QLabel, QCheckBox, QPushButton, QDialogButtonBox, QMessageBox
from PySide6.QtGui import QDesktopServices
from PySide6.QtCore import QUrl

DEFAULTS={"autoplay":True,"remember_volume":True,"volume":0.75,"mini_on_start":False,"always_on_top":False}

def preferences_path():
    return Path(sys.executable if getattr(sys,"frozen",False) else __file__).resolve().with_name("player-settings.json")

def load_preferences(path=None):
    data=DEFAULTS.copy()
    try:
        raw=json.loads((path or preferences_path()).read_text(encoding="utf-8"))
        for key,value in DEFAULTS.items():
            candidate=raw.get(key,value)
            if isinstance(value,bool) and isinstance(candidate,bool): data[key]=candidate
            elif key=="volume" and type(candidate) in (float,int): data[key]=max(0.,min(1.,candidate))
    except (OSError,ValueError,AttributeError): pass
    return data

def save_preferences(data,path=None):
    path=path or preferences_path()
    temp=path.with_suffix(".tmp")
    temp.write_text(json.dumps(data,indent=2),encoding="utf-8")
    temp.replace(path)

class SettingsDialog(QDialog):
    def __init__(self,data,parent=None):
        super().__init__(parent)
        self.setWindowTitle("AudioStudio Player · Impostazioni")
        self.setMinimumWidth(360)
        self.setStyleSheet("QDialog {background:#102B35;color:#eef4f5;} QLabel,QCheckBox {color:#eef4f5;font-family:Jost;font-size:14px;} QPushButton {background:#23483f;color:#83CBB2;border:1px solid #47616D;border-radius:5px;padding:8px;} QCheckBox::indicator:checked {background:#83CBB2;border:1px solid #83CBB2;} QCheckBox::indicator:unchecked {background:#102B35;border:1px solid #819AA4;} QCheckBox::indicator {width:14px;height:14px;border-radius:3px;}")
        layout=QVBoxLayout(self)
        layout.setSpacing(12)
        self.fields={}
        for heading,items in [("Riproduzione",[("autoplay","Riproduci automaticamente i file aperti"),("remember_volume","Ricorda il volume")]),("Finestra",[("mini_on_start","Avvia in modalità Mini Player"),("always_on_top","Sempre in primo piano")])]:
            label=QLabel(heading); label.setStyleSheet("color:#83CBB2;font-weight:bold;"); layout.addWidget(label)
            for key,title in items:
                field=QCheckBox(title); field.setChecked(data[key]); self.fields[key]=field; layout.addWidget(field)
        label=QLabel("Windows"); label.setStyleSheet("color:#83CBB2;font-weight:bold;"); layout.addWidget(label)
        register=QPushButton("Registra AudioStudio Player in Windows"); register.clicked.connect(self.register_windows); layout.addWidget(register)
        button=QPushButton("Apri impostazioni app predefinite"); button.clicked.connect(lambda:QDesktopServices.openUrl(QUrl("ms-settings:defaultapps"))); layout.addWidget(button)
        buttons=QDialogButtonBox(QDialogButtonBox.StandardButton.Save|QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Save).setText("Salva")
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("Annulla")
        buttons.accepted.connect(self.accept); buttons.rejected.connect(self.reject); layout.addWidget(buttons)
    def register_windows(self):
        from windows_integration import register_player
        try:
            register_player()
        except (OSError,RuntimeError) as exc:
            QMessageBox.warning(self,'Windows',str(exc)); return
        QDesktopServices.openUrl(QUrl('ms-settings:defaultapps'))
    def values(self):
        return {key:field.isChecked() for key,field in self.fields.items()}
