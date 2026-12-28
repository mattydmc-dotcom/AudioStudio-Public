import json,tempfile,unittest
from pathlib import Path
from music_library.catalog import Catalog
from music_library.metadata_editor import field_status,suggestions

class EditorTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name);self.catalog=Catalog(self.root/"catalog.sqlite")
        self.ids=[self.catalog.add_track("Release A",self.root/"a.mp3","Artist"), self.catalog.add_track("Release B",self.root/"b.mp3","")]
        with self.catalog.connect() as c:
            c.execute("UPDATE tracks SET genre='Progressive Trance',album='Track A',year=2026 WHERE id=?",(self.ids[0],))
            c.execute("UPDATE tracks SET genre='Old Genre' WHERE id=?",(self.ids[1],))
            c.execute("INSERT INTO metadata_overrides(track_id,field,value,provider,external_id,source_url) VALUES(?,?,?,?,?,?)",(self.ids[1],"genre",json.dumps("Trance"),"manual","",""))
    def test_status_and_suggestions(self):
        result=field_status(self.catalog,self.ids)
        self.assertEqual(result['title']['missing'],0)
        self.assertEqual(result['album']['missing'],1)
        self.assertEqual(result['artist']['missing'],1)
        self.assertEqual(result['genre']['missing'],0)
        self.assertEqual(field_status(self.catalog,[self.ids[0]])['album']['value'],'Track A')
        self.assertEqual(suggestions(self.catalog,'genre','TRANCE')['items'],['Trance','Progressive Trance'])
        self.assertEqual(suggestions(self.catalog,'genre','Old')['items'],[])
        self.assertEqual(suggestions(self.catalog,'year')['items'],['2026'])
        self.assertEqual(suggestions(self.catalog,'genre','%')['items'],[])
        with self.assertRaises(ValueError):suggestions(self.catalog,'id')
        with self.assertRaises(ValueError):field_status(self.catalog,['unknown'])
    def test_search_after_limit(self):
        with self.catalog.connect() as c:
            c.executemany("INSERT INTO tracks (id,title,artist,album,label,genre,year,duration) VALUES(?,?,?,?,?,?,?,?)",[(str(i),f"Title {i:03}","","","","",None,None) for i in range(100)])
        self.assertTrue(suggestions(self.catalog,'title')['more'])
        self.assertEqual(suggestions(self.catalog,'title','Title 099')['items'],['Title 099'])
    def test_missing_only_protection(self):
        from music_library.catalog_management import edit_metadata
        result=edit_metadata(self.catalog,self.ids,{'title':'Unused','album':'Track B','artist':'Other Artist'},True)
        self.assertEqual(result['fields'],2)
        self.assertEqual(field_status(self.catalog,[self.ids[0]])['album']['value'],'Track A')
        self.assertEqual(field_status(self.catalog,[self.ids[1]])['album']['value'],'Track B')
        self.assertEqual(field_status(self.catalog,[self.ids[0]])['title']['value'],'Release A')
