import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'Launcher'))
# For local development or the package test the Launcher location is explicit.
if os.environ.get('AUDIOSTUDIO_LAUNCHER'):sys.path.insert(0,os.environ['AUDIOSTUDIO_LAUNCHER'])
import video_converter_host as v
import home

class Tests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
        self.ff,self.fp=v.engine_pair([])
        self.assertTrue(self.ff and self.fp,'FFmpeg and FFprobe required')
    def fixture(self):
        p=self.root/'test 1080.mp4'
        subprocess.run([self.ff,'-hide_banner','-v','error','-f','lavfi','-i','testsrc2=size=1920x1080:rate=12','-f','lavfi','-i','anullsrc=r=48000:cl=stereo','-t','1.5','-c:v','mpeg4','-q:v','5','-c:a','aac',str(p)],check=True)
        return p
    def test_sizes_and_rotation(self):
        for info,res,expected in [(v.VideoInfo(0,1920,1080,10,1),'720p (HD)',(1280,720)),(v.VideoInfo(0,1920,1080,10,1),'480p (SD)',(852,480)),(v.VideoInfo(0,1080,1920,10,1),'720p (HD)',(720,1280)),(v.VideoInfo(0,1920,1080,10,1,1,90),'720p (HD)',(720,1280)),(v.VideoInfo(0,640,360,10,0),'720p (HD)',(640,360)),(v.VideoInfo(0,720,576,10,0,16/15),'480p (SD)',(640,480))]:
            self.assertEqual(v.dimensions(info,res),expected)
            self.assertGreater(v.estimated_bytes(info,res,'Bilanciata','AAC · 160 kbps'),0)
    def test_conversion_and_preservation(self):
        source=self.fixture();original=source.read_bytes()
        for res,size in [('720p (HD)',(1280,720)),('480p (SD)',(852,480))]:
            events=[]
            target,enc=v.convert_video(source,self.root,res,'Bilanciata','Originale','AAC · 160 kbps',self.ff,self.fp,'CPU (compatibile)',progress=events.append)
            info=v.probe_video(target,self.fp)
            self.assertEqual((info.width,info.height),size);self.assertEqual(info.audio_count,1)
            self.assertAlmostEqual(info.duration,1.5,delta=.25);self.assertEqual(enc,'libx264');self.assertEqual(events[-1],1.)
            self.assertEqual(source.read_bytes(),original)
        before=(self.root/'test 1080_720p.mp4').read_bytes()
        again,_=v.convert_video(source,self.root,'720p (HD)','Dimensione minima','Originale','Senza audio',self.ff,self.fp,'CPU (compatibile)')
        self.assertEqual(again.name,'test 1080_720p_1.mp4')
        self.assertEqual((self.root/'test 1080_720p.mp4').read_bytes(),before)
        self.assertEqual(v.probe_video(again,self.fp).audio_count,0)
        stopped=threading.Event();stopped.set()
        with self.assertRaises(v.Cancelled):v.convert_video(source,self.root,'720p (HD)','Bilanciata','Originale','AAC · 160 kbps',self.ff,self.fp,stop=stopped)
        self.assertEqual(list(self.root.glob('.video-converter-*')),[])
    def test_fallback(self):
        source=self.fixture()
        dest,enc=v.convert_video(source,self.root,'480p (SD)','Dimensione minima','Originale','Senza audio',self.ff,self.fp,encoders=['encoder_nonexistent','libx264'])
        self.assertEqual(enc,'libx264');self.assertTrue(dest.is_file())
    def test_home_migration(self):
        f=self.root/'Launcher'/'DATA'/'home.json'
        old=home.defaults();old.pop('video_converter_added')
        old['apps']=[a for a in old['apps'] if a['id'] not in ('video_converter','audacity')]
        old['light']=True;old['apps'][0]['path']='custom.exe'
        old['apps'].append({'id':'custom','name':'Tool','group':'Custom','color':'#AABBCC','path':'tool.exe'})
        home.save(f,old);new=home.load(f)
        self.assertEqual([x for x in new['apps'] if x['id']!='video_converter'],old['apps'])
        self.assertTrue(new['light']);self.assertTrue(new['video_converter_added'])
        new['apps']=[a for a in new['apps'] if a['id']!='video_converter'];home.save(f,new)
        self.assertEqual(home.load(f),new)
if __name__=='__main__':unittest.main(verbosity=2)
