"""Multi-file album/compilation storage, real read-only audio probing and rollback."""
import hashlib, shutil, subprocess, tempfile, unittest
from pathlib import Path
from unittest.mock import Mock
from PIL import Image
from music_library.catalog import Catalog
from album_archive import (list_albums,details,artwork,save_album,remove,probe_audio,disc,open_disc,PREFIX)

class ArchiveTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name).resolve();self.c=Catalog(self.root/'catalog.sqlite')
        self.audio=self.root/'external drive';self.audio.mkdir()
        ffmpeg=shutil.which('ffmpeg');ffprobe=shutil.which('ffprobe')
        self.assertTrue(ffmpeg and ffprobe)
        self.paths=[]
        for i in range(3):
            p=self.audio/f'File {i+1}.wav'
            subprocess.run([ffmpeg,'-v','error','-f','lavfi','-i','anullsrc=r=8000:cl=mono','-t',str(0.2+i/10),str(p)],check=True)
            self.paths.append(str(p))
        self.probe=lambda p:probe_audio(p,ffprobe)
        self.cover=self.root/'cover.png';Image.new('RGB',(64,64),'red').save(self.cover)
        self.fields={'title':'Example Album','artist':'Example Artist','label':'Example Label','genre':'Trance','year':2026}
        self.hashes=self.hash_audio()
        self.track=self.c.add_track('Independent library track',self.paths[0],'Artist')
        with self.c.connect() as c:
            c.execute("INSERT INTO playlists VALUES('p','Timeless')")
            c.execute("INSERT INTO playlist_items VALUES('p',0,?)",(self.track,))
            c.execute("UPDATE user_metadata SET favorite=1,rating=5 WHERE track_id=?",(self.track,))
    def hash_audio(self):
        return {p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in self.audio.iterdir()}
    def create(self,kind='album',paths=None):
        return save_album(self.c,kind,None,self.fields,self.paths if paths is None else paths,str(self.cover),self.probe)
    def test_create_reopen_order_cover_and_independence(self):
        album=self.create();comp=self.create('compilation',self.paths[:2])
        reopened=Catalog(self.c.path)
        self.assertEqual([a['id'] for a in list_albums(reopened,'album')],[album])
        self.assertEqual([a['id'] for a in list_albums(reopened,'compilation')],[comp])
        a=details(reopened,album);self.assertEqual(a['title'],self.fields['title'])
        self.assertEqual([d['path'] for d in a['discs']],self.paths)
        self.assertEqual([d['position'] for d in a['discs']],[1,2,3])
        self.assertTrue(a['cover'].startswith('data:image/jpeg;base64,'))
        old_ids={d['path']:d['id'] for d in a['discs']}
        save_album(reopened,'album',album,dict(self.fields,title='New Name'),self.paths[::-1],None,self.probe)
        changed=details(reopened,album)
        self.assertEqual([d['path'] for d in changed['discs']],self.paths[::-1])
        self.assertEqual({d['path']:d['id'] for d in changed['discs']},old_ids)
        self.assertEqual(changed['cover'],a['cover'])
        self.assertEqual(self.hash_audio(),self.hashes)
        remove(reopened,album);self.assertEqual(list_albums(reopened,'album'),[])
        self.assertEqual(len(list_albums(reopened,'compilation')),1)
        self.assertEqual(self.hash_audio(),self.hashes)
        with reopened.connect() as c:
            self.assertEqual(c.execute('SELECT track_id FROM playlist_items').fetchone()[0],self.track)
            self.assertEqual(tuple(c.execute('SELECT favorite,rating FROM user_metadata').fetchone()),(1,5))
            self.assertEqual(c.execute('SELECT COUNT(*) FROM suite_album_discs').fetchone()[0],2)
    def test_invalid_edits_rollback_and_cover_removal(self):
        a=self.create();before=details(self.c,a)
        for paths in [[self.paths[0],self.paths[0]],[self.paths[0],str(self.root/'missing.wav')],[]]:
            with self.assertRaises(ValueError):save_album(self.c,'album',a,self.fields,paths,None,self.probe)
            self.assertEqual(details(self.c,a),before)
        save_album(self.c,'album',a,self.fields,self.paths,'',self.probe)
        self.assertIsNone(artwork(self.c,a))
        self.assertEqual(self.hash_audio(),self.hashes)
    def test_missing_file_and_replacement(self):
        a=self.create(paths=self.paths[:2]);before=details(self.c,a)
        old=Path(self.paths[0]);new=old.with_name('Moved.wav');old.rename(new)
        self.assertFalse(details(self.c,a)['discs'][0]['available'])
        save_album(self.c,'album',a,self.fields,self.paths[:2],None,self.probe)
        self.assertFalse(details(self.c,a)['discs'][0]['available'])
        save_album(self.c,'album',a,self.fields,[str(new),self.paths[1]],None,self.probe)
        changed=details(self.c,a)
        self.assertTrue(all(d['available'] for d in changed['discs']))
        self.assertEqual(changed['discs'][1]['id'],before['discs'][1]['id'])
        playback=Mock();playback.catalog=self.c
        id=PREFIX+changed['discs'][0]['id']
        self.assertEqual(disc(self.c,id)['path'],str(new))
        open_disc(playback,id);playback.engine.open.assert_called_once_with(str(new))
        self.assertEqual(playback.track_id,id)

if __name__=='__main__':unittest.main()
