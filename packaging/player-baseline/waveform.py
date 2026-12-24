from PySide6.QtCore import QObject, Signal, QProcess
from pathlib import Path
from collections import OrderedDict
import imageio_ffmpeg
import array

class Waveform(QObject):
    ready=Signal(list)
    partial=Signal(list)
    failed=Signal(str)
    def __init__(self,parent=None):
        super().__init__(parent)
        self.process=None
        self.cache=OrderedDict()
        self.peaks=[]
    def stop(self):
        if self.process is not None:
            p=self.process
            self.process=None
            p.finished.connect(p.deleteLater)
            p.kill()
            if p.state()==QProcess.ProcessState.NotRunning: p.deleteLater()
    def start(self,path,duration=0):
        self.stop()
        try:
            path=Path(path).resolve()
            stat=path.stat()
            self.key=(str(path),stat.st_size,stat.st_mtime_ns)
            if self.key in self.cache:
                self.ready.emit(self.cache[self.key]); return
            executable=imageio_ffmpeg.get_ffmpeg_exe()
        except Exception as exc:
            self.failed.emit(str(exc)); return
        self.peaks=[]
        self.tail=b''
        self.expected=max(0,int(duration/100))
        p=QProcess(self)
        self.process=p
        p.readyReadStandardOutput.connect(self.consume)
        p.finished.connect(self.finish)
        p.errorOccurred.connect(self.error)
        p.start(executable,['-nostdin','-v','error','-i',str(path),'-vn','-sn','-dn','-ac','1','-ar','8000','-f','s16le','pipe:1'])
    def consume(self):
        p=self.sender()
        if p is not self.process: return
        self.read(p)
    def read(self,p):
        data=self.tail+bytes(p.readAllStandardOutput())
        end=len(data)//1600*1600
        self.tail=data[end:]
        samples=array.array('h',data[:end])
        for i in range(0,len(samples),800):
            block=samples[i:i+800]
            self.peaks.append(max(abs(min(block)),abs(max(block))))
        if self.expected and self.peaks:
            self.partial.emit(self.bins(max(self.expected,len(self.peaks))))
    def bins(self,n):
        values=[max(self.peaks[i*n//113:max(i*n//113+1,(i+1)*n//113)],default=0) for i in range(113)]
        peak=max(values) or 1
        return [v/peak for v in values]
    def finish(self,code,status):
        p=self.sender()
        if p is not self.process: return
        self.read(p)
        if len(self.tail)>=2:
            block=array.array('h',self.tail[:len(self.tail)//2*2])
            self.peaks.append(max(abs(min(block)),abs(max(block))))
        self.process=None
        error=bytes(p.readAllStandardError()).decode(errors='replace')
        p.deleteLater()
        if code!=0 or not self.peaks:
            self.failed.emit(error or 'Nessun campione audio'); return
        result=self.bins(len(self.peaks))
        self.cache[self.key]=result
        while len(self.cache)>128: self.cache.popitem(last=False)
        self.ready.emit(result)
    def error(self,*args):
        if self.sender() is self.process:
            self.failed.emit(self.process.errorString())
