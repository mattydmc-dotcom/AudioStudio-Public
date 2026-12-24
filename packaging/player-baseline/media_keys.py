"""Optional Windows global transport hotkeys, without keyboard hooks."""
import sys
import ctypes
from PySide6.QtCore import QAbstractNativeEventFilter

class MediaKeys(QAbstractNativeEventFilter):
    KEYS={0xA510:0xB3,0xA511:0xB0,0xA512:0xB1,0xA513:0xB2}
    def __init__(self,app,player):
        super().__init__()
        self.app=app
        self.player=player
        self.registered=[]
        if sys.platform!='win32': return
        self.user32=ctypes.windll.user32
        for ident,key in self.KEYS.items():
            if self.user32.RegisterHotKey(None,ident,0x4000,key):
                self.registered.append(ident)
        app.installNativeEventFilter(self)
        app.aboutToQuit.connect(self.close)
    def nativeEventFilter(self,eventType,message):
        if self.registered and bytes(eventType) in (b'windows_generic_MSG',b'windows_dispatcher_MSG'):
            from ctypes.wintypes import MSG
            msg=MSG.from_address(int(message))
            if msg.message==0x0312 and msg.wParam in self.registered:
                self.dispatch(int(msg.wParam))
                return True,0
        return False,0
    def dispatch(self,ident):
        if ident==0xA510: self.player.engine.toggle()
        elif ident==0xA511: self.player.next_track()
        elif ident==0xA512: self.player.play_index(self.player.current-1)
        elif ident==0xA513: self.player.engine.stop()
    def close(self):
        for ident in self.registered:
            self.user32.UnregisterHotKey(None,ident)
        self.registered.clear()
        self.app.removeNativeEventFilter(self)
