import hashlib, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
from music_library.catalog import Catalog, _path_key
from music_library.catalog_management import edit_metadata
from music_library.file_tags import sync_catalog
from music_library.metadata_overrides import effective

class RenameTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name);self.c=Catalog(self.root/"catalog.sqlite")
        self.c.write_file_tags=True
    def audio(self,name="old"):
        p=self.root/(name+".mp3");p.write_bytes(b"test payload "+name.encode())
        id=self.c.add_track(name,p,"Original artist",hashlib.sha256(p.read_bytes()).hexdigest())
        return p,id
    @patch("music_library.file_tags._apply_tags")
    def test_mapping(self,codec):
        f,id=self.audio();old=f.read_bytes()
        with self.c.connect() as c:
            c.execute("INSERT INTO playlists VALUES('p','Personal')")
            c.execute("INSERT INTO playlist_items VALUES('p',0,?)",(id,))
        edit_metadata(self.c,[id],{"title":"Artist - File","album":"Song","artist":"Artist"})
        self.assertEqual(codec.call_args.args[1],{"title":"Song","artist":"Artist"})
        target=f.with_name("Artist - File.mp3")
        self.assertEqual(target.read_bytes(),old);self.assertFalse(f.exists())
        self.assertEqual(effective(self.c,id)["title"],"Artist - File")
        self.assertEqual(effective(self.c,id)["album"],"Song")
        with self.c.connect() as c:
            self.assertEqual(tuple(c.execute("SELECT path,path_key FROM locations WHERE track_id=?",(id,)).fetchone()),(str(target),_path_key(target)))
            self.assertEqual(c.execute("SELECT track_id FROM playlist_items").fetchone()[0],id)
            self.assertEqual(c.execute("SELECT COUNT(*) FROM scan_signatures").fetchone()[0],1)
        edit_metadata(self.c,[id],{"title":"Another filename"})
        self.assertEqual(codec.call_count,1)
        self.assertTrue(f.with_name("Another filename.mp3").exists())
    @patch("music_library.file_tags._apply_tags")
    def test_rollback(self,codec):
        f,id=self.audio();g,jd=self.audio("other");old=f.read_bytes()
        with self.assertRaises(ValueError):edit_metadata(self.c,[id,jd],{"title":"Shared","artist":"New"})
        self.assertEqual(f.read_bytes(),old);self.assertTrue(g.exists())
        self.assertFalse(f.with_name("Shared.mp3").exists())
        self.assertEqual(effective(self.c,id)["title"],"old")
        self.assertFalse(list(self.root.glob(".as-tags-*")))
    @patch("music_library.file_tags._apply_tags")
    def test_conflicts(self,codec):
        f,id=self.audio();other=f.with_name("Occupied.mp3");other.write_bytes(b"protected")
        for invalid in ["Occupied","bad:filename","CON","../outside"]:
            with self.assertRaises(ValueError):edit_metadata(self.c,[id],{"title":invalid})
        self.assertEqual(other.read_bytes(),b"protected")
        self.assertTrue(f.exists())
        self.assertEqual(codec.call_count,0)
    @patch("music_library.file_tags._apply_tags")
    def test_sync(self,codec):
        f,id=self.audio();self.c.write_file_tags=False
        edit_metadata(self.c,[id],{"title":"New File","album":"New Title","artist":"New Artist"})
        self.c.write_file_tags=True;sync_catalog(self.c,[id],self.root)
        self.assertEqual(codec.call_args.args[1],{"title":"New Title","artist":"New Artist"})
        self.assertTrue(f.with_name("New File.mp3").exists())
        self.assertFalse(f.exists())

if __name__=="__main__":unittest.main()
