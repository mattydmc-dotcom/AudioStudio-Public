import json, hashlib, os
from PySide6.QtCore import QObject, Signal, QLockFile, QStandardPaths
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from pathlib import Path

class SingleInstance(QObject):
    received=Signal(list)
    def __init__(self,parent=None):
        super().__init__(parent)
        folder=Path(QStandardPaths.writableLocation(QStandardPaths.StandardLocation.GenericDataLocation))/'AudioStudioPlayer'
        folder.mkdir(parents=True,exist_ok=True)
        self.name='AudioStudioPlayer-'+hashlib.sha256(str(folder).lower().encode()).hexdigest()[:24]
        self.lock=QLockFile(str(folder/'instance.lock'))
        self.server=QLocalServer(self)
        self.server.setSocketOptions(QLocalServer.SocketOption.UserAccessOption)
        self.server.newConnection.connect(self.accept)
        self.clients={}
    def start(self,paths):
        if self.lock.tryLock(0):
            QLocalServer.removeServer(self.name)
            if not self.server.listen(self.name):
                self.lock.unlock()
                raise RuntimeError(self.server.errorString())
            return True
        payload=json.dumps(paths,ensure_ascii=False).encode('utf-8')+b'\n'
        for _ in range(20):
            socket=QLocalSocket()
            socket.connectToServer(self.name)
            if socket.waitForConnected(250):
                socket.write(payload)
                socket.flush()
                if socket.bytesToWrite() and not socket.waitForBytesWritten(2000):
                    raise RuntimeError('Invio al player non riuscito')
                if not socket.bytesAvailable(): socket.waitForReadyRead(2000)
                if bytes(socket.readAll()).strip()==b'OK': return False
                raise RuntimeError('Il player aperto non ha confermato la ricezione')
            import time
            time.sleep(.1)
        raise RuntimeError('Il player è già aperto ma non risponde')
    def accept(self):
        while self.server.hasPendingConnections():
            socket=self.server.nextPendingConnection()
            self.clients[socket]=bytearray()
            socket.readyRead.connect(lambda s=socket:self.read(s))
            socket.disconnected.connect(lambda s=socket:self.cleanup(s))
            self.read(socket)
    def read(self,socket):
        if socket not in self.clients: return
        data=self.clients[socket]
        data.extend(bytes(socket.readAll()))
        if len(data)>4*1024*1024:
            socket.abort(); return
        if b'\n' not in data: return
        try:
            paths=json.loads(bytes(data).split(b'\n',1)[0].decode('utf-8'))
            if not isinstance(paths,list) or not all(isinstance(p,str) for p in paths): raise ValueError()
        except (ValueError,UnicodeError):
            socket.abort(); return
        self.received.emit(paths)
        socket.write(b'OK\n')
        socket.flush()
        socket.disconnectFromServer()
    def cleanup(self,socket):
        self.clients.pop(socket,None)
        socket.deleteLater()
