import tempfile, unittest
from pathlib import Path
from unittest.mock import patch
from music_library.catalog import Catalog
from music_library.file_tags import transaction
from album_archive import save_album,details,disc,track_fields,edit_track_fields,PREFIX,artwork,cover_url

class ArchiveRenameTests(unittest.TestCase):
    def test_archive_rename_and_rollback(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp).resolve();c=Catalog(root/'catalog.sqlite');c.write_file_tags=True
            f=root/'Original.mp3';f.write_bytes(b'fixture')
            a=save_album(c,'album',None,{'title':'Album'},[str(f)],None,lambda p:10)
            b=save_album(c,'compilation',None,{'title':'Compilation'},[str(f)],None,lambda p:10)
            id=PREFIX+details(c,a)['discs'][0]['id']
            with patch('album_archive._read_fields',side_effect=lambda path:{'title':path.stem}):
                initial=track_fields(c,id)
                edit_track_fields(c,id,{'title':'New'},initial['stamp'])
                self.assertFalse(f.exists());new=root/'New.mp3';self.assertEqual(new.read_bytes(),b'fixture')
                self.assertEqual(disc(c,id)['path'],str(new));self.assertEqual(details(c,b)['discs'][0]['path'],str(new))
                initial=track_fields(c,id)
            with patch('album_archive._read_fields',return_value={'title':'New'}):
                with self.assertRaises(ValueError):edit_track_fields(c,id,{'title':'Rollback'},initial['stamp'])
            self.assertEqual(new.read_bytes(),b'fixture');self.assertEqual(disc(c,id)['path'],str(new))
            with c.connect() as con:self.assertEqual(con.execute('SELECT count(*) FROM tracks').fetchone()[0],0)

if __name__=='__main__':unittest.main()
