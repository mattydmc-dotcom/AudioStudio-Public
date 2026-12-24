import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from music_library.catalog import Catalog
from music_library.catalog_management import remove_tracks
from music_library import playlists
from music_library.importer import import_folder

TAGS=dict(title='Demo',artist='Artist',album='',label='',genre='',year=2026,duration=1,bpm=128,musical_key='8A',bitrate=128,sample_rate=44100,format='WAV')
class TestRemove(unittest.TestCase):
    def test_removal_preserves_disk_and_prevents_monitor_reimport(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);audio=root/'audio';audio.mkdir()
            a=audio/'a.wav';a.write_bytes(b'local-test')
            b=audio/'b.wav';b.write_bytes(b'local-test-2')
            c=Catalog(root/'catalog.sqlite')
            with patch('music_library.importer.read_metadata',return_value=TAGS),patch('music_library.importer.cache_cover',return_value=None):
                report=import_folder(c,audio,root/'covers')
                self.assertEqual(report['added'],2)
                with c.connect() as db:
                    ids={Path(r['path']).name:r['track_id'] for r in db.execute('SELECT path,track_id FROM locations')}
                p=playlists.create(c,'Test')
                playlists.add(c,p,[ids['a.wav'],ids['b.wav'],ids['a.wav']])
                with self.assertRaises(ValueError):remove_tracks(c,[ids['a.wav'],'unknown'])
                self.assertEqual(len(c.page()),2)
                self.assertEqual(remove_tracks(c,[ids['a.wav']]),{'removed':1})
                self.assertEqual(a.read_bytes(),b'local-test')
                self.assertEqual(playlists.items(c,p),[ids['b.wav']])
                self.assertEqual(import_folder(c,audio,root/'covers')['added'],0)
                self.assertEqual(len(c.page()),1)
                self.assertEqual(import_folder(c,a,root/'covers',include_removed=True)['added'],1)
                self.assertEqual(len(c.page()),2)
                with c.connect() as db:
                    self.assertFalse(db.execute('PRAGMA foreign_key_check').fetchall())
    def test_episode_links_and_multiple_locations(self):
        import json
        from music_library.episodes import _ensure
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);a=root/'one.wav';a.write_bytes(b'a')
            b=root/'two.wav';b.write_bytes(b'b')
            c=Catalog(root/'catalog.sqlite');id=c.add_track('One',a)
            with c.connect() as db:
                from music_library.catalog import _path_key
                db.execute('INSERT INTO locations(track_id,path,path_key) VALUES(?,?,?)',(id,str(b),_path_key(b)))
                _ensure(db)
                chapters=[{'t':0,'name':'One','track_id':id}]
                db.execute("INSERT INTO episodes VALUES('ep','dj',NULL,'Set','Artist',10,?,?,?,'d',NULL)",(json.dumps(chapters),str(a),a.name))
            remove_tracks(c,[id,id])
            with c.connect() as db:
                self.assertEqual(db.execute('SELECT count(*) FROM excluded_paths').fetchone()[0],2)
                self.assertEqual(json.loads(db.execute('SELECT chapters FROM episodes').fetchone()[0]),[{'t':0,'name':'One'}])
            self.assertTrue(a.exists() and b.exists())

if __name__=='__main__':unittest.main()
