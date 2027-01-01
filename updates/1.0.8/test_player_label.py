import importlib.util
import struct
import subprocess
import tempfile
import unittest
import wave
from pathlib import Path
from types import SimpleNamespace

spec=importlib.util.spec_from_file_location('player_host',Path(__file__).parent/'Launcher/player_host.py')
host=importlib.util.module_from_spec(spec)
spec.loader.exec_module(host)

class LayoutTests(unittest.TestCase):
    def test_all_modes_order_and_no_overlaps(self):
        for mode,end in [('mini',92),('compact',182),('full',326)]:
            for label in ('Label Records',''):
                rows=host.track_metadata_rows(mode,'Artist','Title',label,'MP3 · 320 kbps','Album')
                self.assertEqual([r[2] for r in rows[:2]],['Artist','Title'])
                if label:self.assertEqual(rows[2][2],label)
                else:self.assertNotIn('',[r[2] for r in rows])
                for a,b in zip(rows,rows[1:]):self.assertLessEqual(a[0]+a[1],b[0])
                self.assertLessEqual(rows[-1][0]+rows[-1][1],end)

    def test_aliases_and_priority(self):
        self.assertEqual(host.label_from_tags({'TPUB':SimpleNamespace(text=['Label A']),'TXXX:Label':SimpleNamespace(text=['Old'])}),'Label A')
        for key in ['LABEL','organization','publisher','WM/Publisher','----:com.apple.iTunes:LABEL','©pub','TXXX:label']:
            self.assertEqual(host.label_from_tags({key:[b'Label B']}),'Label B')
        self.assertEqual(host.label_from_tags({'album':['Not a label'],'artist':['Not a label']}),'')

    def test_wave_info(self):
        with tempfile.TemporaryDirectory() as folder:
            f=Path(folder)/'legacy.wav'
            with wave.open(str(f),'wb') as w:
                w.setnchannels(1);w.setsampwidth(2);w.setframerate(8000);w.writeframes(b'\0'*1600)
            name='Étiquette Records'.encode('utf-8')+b'\0'
            field=b'IPUB'+struct.pack('<I',len(name))+name+b'\0'*(len(name)%2)
            chunk=b'LIST'+struct.pack('<I',4+len(field))+b'INFO'+field
            raw=f.read_bytes()+chunk
            f.write_bytes(raw[:4]+struct.pack('<I',len(raw)-8)+raw[8:])
            self.assertEqual(host._riff_label(f),'Étiquette Records')

class RealTagsTests(unittest.TestCase):
    def test_audio_formats_and_unlabelled_next_track(self):
        import mutagen
        from mutagen.id3 import TPUB,ID3
        with tempfile.TemporaryDirectory() as folder:
            for ext,encoder in [('mp3','libmp3lame'),('flac','flac'),('ogg','libvorbis'),('m4a','aac'),('wav','pcm_s16le'),('aiff','pcm_s16be'),('aac','aac')]:
                with self.subTest(ext=ext):
                    f=Path(folder)/('test.'+ext)
                    subprocess.run(['ffmpeg','-hide_banner','-loglevel','error','-f','lavfi','-i','anullsrc=r=44100:cl=stereo','-t','0.12','-c:a',encoder,str(f)],check=True)
                    if ext=='aac':
                        tags=ID3();tags.add(TPUB(encoding=3,text=['Label Élite']));tags.save(f,v2_version=3)
                    else:
                        audio=mutagen.File(f)
                        if audio.tags is None:audio.add_tags()
                        if ext in ('mp3','wav','aiff'):
                            audio.tags.add(TPUB(encoding=3,text=['Label Élite']))
                        elif ext=='m4a':audio.tags['----:com.apple.iTunes:LABEL']=['Label Élite'.encode()]
                        else:audio.tags['label']=['Label Élite']
                        audio.save()
                    before=f.read_bytes()
                    tags=host.read_tags_with_label(f,lambda _:dict(title='Title',artist='Artist',cover=b'',details='Audio'))
                    self.assertEqual(tags['label'],'Label Élite')
                    self.assertEqual(tags['title'],'Title')
                    self.assertEqual(tags['artist'],'Artist')
                    self.assertEqual(f.read_bytes(),before)
            blank=Path(folder)/'blank.mp3'
            subprocess.run(['ffmpeg','-hide_banner','-loglevel','error','-f','lavfi','-i','anullsrc=r=44100:cl=stereo','-t','0.12','-c:a','libmp3lame',str(blank)],check=True)
            self.assertEqual(host.read_tags_with_label(blank,lambda _:dict(title='Next',artist='Next Artist'))['label'],'')

if __name__=='__main__':unittest.main(verbosity=2)
