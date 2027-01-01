"""Real local tag edits through the archive, retaining original audio and references."""
import hashlib, shutil, subprocess, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
from PIL import Image
from music_library.catalog import Catalog,_sha256_file,_path_key
from music_library.metadata import read_metadata
from music_library.importer import import_folder
from music_library.catalog_management import edit_metadata
from music_library.metadata_overrides import effective
from album_archive import save_album,details,disc,artwork,cover_url,track_fields,edit_track_fields,PREFIX

class AlbumTrackTests(unittest.TestCase):
    def setUp(self):
        d=tempfile.TemporaryDirectory();self.addCleanup(d.cleanup)
        self.root=Path(d.name).resolve();self.catalog=Catalog(self.root/'catalog.sqlite');self.catalog.write_file_tags=True
        self.cache=self.root/'covers';self.file=self.root/'Test file.mp3'
        ffmpeg=shutil.which('ffmpeg');self.assertTrue(ffmpeg)
        subprocess.run([ffmpeg,'-v','error','-f','lavfi','-i','anullsrc=r=44100:cl=stereo','-t','0.3','-metadata','title=Old title','-metadata','artist=Old artist','-metadata','album=Physical album',str(self.file)],check=True)
        self.cover=self.root/'cover.png';Image.new('RGB',(64,64),'red').save(self.cover)
        self.fields={'title':'Virtual Album','artist':'Album artist','year':2026}
        self.a=save_album(self.catalog,'album',None,self.fields,[str(self.file)],str(self.cover),lambda _:0.3)
        self.b=save_album(self.catalog,'compilation',None,{'title':'Other collection'},[str(self.file)],None,lambda _:0.3)
        self.id=PREFIX+details(self.catalog,self.a)['discs'][0]['id']
    def pcm(self,path):
        return subprocess.check_output([shutil.which('ffmpeg'),'-v','error','-i',str(path),'-map','0:a:0','-c:a','pcm_s16le','-f','s16le','-'])
    def test_archive_only_write_and_reimport(self):
        old=self.file.read_bytes();pcm=self.pcm(self.file);initial=track_fields(self.catalog,self.id)
        self.assertEqual(initial['fields']['title'],'Test file')
        self.assertEqual(initial['fields']['album'],'Old title')
        self.assertEqual(cover_url(disc(self.catalog,self.id)['cover']),artwork(self.catalog,self.a))
        self.assertEqual(self.file.read_bytes(),old)
        values={'title':'Artist - New name','album':'New song','artist':'New artist','label':'Exact Label','genre':'Trance','year':2025}
        result=edit_track_fields(self.catalog,self.id,values,initial['stamp'])
        new=Path(result['path']);self.assertFalse(self.file.exists());self.assertEqual(new.stem,values['title'])
        self.assertEqual(self.pcm(new),pcm);self.assertEqual(read_metadata(new)['album'],'Physical album')
        self.assertEqual(track_fields(self.catalog,self.id)['fields'],values)
        for a in (self.a,self.b):self.assertEqual(details(self.catalog,a)['discs'][0]['path'],str(new))
        self.assertEqual(details(self.catalog,self.a)['title'],'Virtual Album')
        self.assertEqual(details(self.catalog,self.a)['discs'][0]['track_title'],'New song')
        with self.catalog.connect() as c:self.assertEqual(c.execute('SELECT count(*) FROM tracks').fetchone()[0],0)
        self.assertEqual(import_folder(self.catalog,new,self.cache)['added'],1)
        with self.catalog.connect() as c:tid=c.execute('SELECT id FROM tracks').fetchone()[0]
        self.assertEqual({k:effective(self.catalog,tid)[k] for k in values},values)
    def test_registered_track_and_reverse_rename(self):
        self.assertEqual(import_folder(self.catalog,self.file,self.cache)['added'],1)
        with self.catalog.connect() as c:
            tid=c.execute('SELECT id FROM tracks').fetchone()[0]
            c.execute("UPDATE user_metadata SET rating=5,favorite=1 WHERE track_id=?",(tid,))
        initial=track_fields(self.catalog,self.id)
        edit_track_fields(self.catalog,self.id,{'album':'Updated title','title':'Renamed'},initial['stamp'])
        self.assertEqual(effective(self.catalog,tid)['album'],'Updated title')
        with self.catalog.connect() as c:
            self.assertEqual(tuple(c.execute('SELECT rating,favorite FROM user_metadata').fetchone()),(5,1))
            self.assertEqual(c.execute('SELECT count(*) FROM tracks').fetchone()[0],1)
        edit_metadata(self.catalog,[tid],{'title':'Renamed again'})
        self.assertEqual(Path(disc(self.catalog,self.id)['path']).stem,'Renamed again')
        self.assertEqual(Path(details(self.catalog,self.b)['discs'][0]['path']).stem,'Renamed again')
    def test_external_change_collision_and_failed_verification(self):
        initial=track_fields(self.catalog,self.id);old=self.file.read_bytes()
        other=self.root/'Occupied.mp3';other.write_bytes(b'protected')
        with self.assertRaises(ValueError):edit_track_fields(self.catalog,self.id,{'title':'Occupied'},initial['stamp'])
        self.assertEqual(other.read_bytes(),b'protected');self.assertEqual(self.file.read_bytes(),old)
        with patch('album_archive._read_fields',return_value=initial['fields']):
            with self.assertRaisesRegex(ValueError,'Verifica'):edit_track_fields(self.catalog,self.id,{'title':'Revert'},initial['stamp'])
        self.assertEqual(self.file.read_bytes(),old);self.assertEqual(disc(self.catalog,self.id)['path'],str(self.file))
        initial=track_fields(self.catalog,self.id)
        self.file.write_bytes(old+b'changed')
        with self.assertRaisesRegex(ValueError,'esternamente'):edit_track_fields(self.catalog,self.id,{'title':'Moved'},initial['stamp'])

if __name__=='__main__':unittest.main()
