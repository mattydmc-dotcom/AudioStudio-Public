import hashlib,json,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from music_library.catalog import Catalog, _path_key, _file_signature
from music_library.importer import import_folder
from music_library.metadata_overrides import effective

class ImportMappingTests(unittest.TestCase):
    def setUp(self):
        d=tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.root=Path(d.name).resolve()
        self.f=self.root/"16 Bit Lolita's - Sedna (Original Mix).mp3"
        self.f.write_bytes(b"fixture; not audio")
        self.catalog=Catalog(self.root/"catalog.sqlite")
        self.cache=self.root/"cache"
        self.tags=dict(title="Sedna (Original Mix)",artist="16 Bit Lolita's",album="Sedna EP",label="Test label",genre="Trance",year=2006,duration=100,bpm=128,musical_key="8A",bitrate=320,sample_rate=44100,format="mp3")
        self.reader=patch("music_library.importer.read_metadata",return_value=self.tags).start()
        self.addCleanup(patch.stopall)
        patch("music_library.importer.cache_cover",return_value=None).start()

    def imported(self, catalog=None):
        return import_folder(catalog or self.catalog,self.f,self.cache)

    def test_fresh_catalog(self):
        before=self.f.read_bytes()
        self.assertEqual(self.imported()["added"],1)
        with self.catalog.connect() as c:
            track=c.execute("SELECT id FROM tracks").fetchone()[0]
        result=effective(self.catalog,track)
        self.assertEqual(result["title"],self.f.stem)
        self.assertEqual(result["album"],self.tags["title"])
        self.assertEqual(result["artist"],self.tags["artist"])
        self.assertEqual(self.imported()["unchanged"],1)
        self.assertEqual(self.reader.call_count,1)
        self.assertEqual(self.f.read_bytes(),before)

    def test_legacy_cached_mapping_repair_preserves_catalog(self):
        self.assertEqual(self.imported()["added"],1)
        with self.catalog.connect() as c:
            track=c.execute("SELECT id FROM tracks").fetchone()[0]
            c.execute("UPDATE tracks SET title=?,album=? WHERE id=?",(self.tags["title"],self.tags["album"],track))
            c.execute("UPDATE scan_signatures SET signature=?",(json.dumps(_file_signature(self.f.stat())),))
            c.execute("UPDATE user_metadata SET rating=5,favorite=1 WHERE track_id=?",(track,))
            c.execute("INSERT INTO playlists VALUES('p','Timeless')")
            c.execute("INSERT INTO playlist_items VALUES('p',0,?)",(track,))
            c.execute("UPDATE imported_details SET cover='previous.jpg' WHERE track_id=?",(track,))
        before=self.f.read_bytes()
        self.assertEqual(self.imported()["updated"],1)
        result=effective(self.catalog,track)
        self.assertEqual(result["title"],self.f.stem)
        self.assertEqual(result["album"],self.tags["title"])
        with self.catalog.connect() as c:
            self.assertEqual(c.execute("SELECT count(*) FROM tracks").fetchone()[0],1)
            self.assertEqual(tuple(c.execute("SELECT rating,favorite FROM user_metadata").fetchone()),(5,1))
            self.assertEqual(c.execute("SELECT track_id FROM playlist_items").fetchone()[0],track)
            self.assertEqual(c.execute("SELECT cover FROM imported_details").fetchone()[0],"previous.jpg")
        self.assertEqual(self.imported()["unchanged"],1)
        self.assertEqual(self.f.read_bytes(),before)

    def test_missing_title_not_invented_from_album(self):
        self.tags["title"]=""
        self.assertEqual(self.imported()["added"],1)
        with self.catalog.connect() as c:
            row=c.execute("SELECT title,album FROM tracks").fetchone()
        self.assertEqual(tuple(row),(self.f.stem,""))

if __name__=="__main__":unittest.main()
