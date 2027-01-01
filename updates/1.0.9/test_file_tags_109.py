"""Real audio metadata round trips; no recompression or new catalog tracks."""
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from PIL import Image
from music_library.catalog import Catalog, _path_key
from music_library.importer import import_folder
from music_library.metadata import read_metadata, read_tag
from music_library.metadata_overrides import effective
from music_library.catalog_management import edit_metadata
from music_library.file_tags import replace_cover, sync_catalog
from music_library.visual_metadata import prepare_proposal, confirm_proposal
from music_library.analysis import analyze_track
from music_library.corrections import correct
from music_library.auto_enrichment import AutoEnrichment

FFMPEG=os.environ.get("AS_TEST_FFMPEG") or shutil.which("ffmpeg")
assert FFMPEG, "FFmpeg is required for these tests"

class TagTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name).resolve(strict=True)
        self.cache=self.root/"cache"
        self.catalog=Catalog(self.root/"catalog.sqlite")
        self.catalog.write_file_tags=True
        self.red=self.root/"red.png"
        self.blue=self.root/"blue.png"
        Image.new("RGB",(100,100),"red").save(self.red)
        Image.new("RGB",(100,100),"blue").save(self.blue)

    def audio(self,ext="mp3",title="Original",name="sample"):
        f=self.root/(name+"."+ext)
        subprocess.run([FFMPEG,"-v","error","-f","lavfi","-i","anullsrc=r=44100:cl=stereo","-t","0.3",
                        "-metadata","title="+title,"-metadata","artist=Original Artist","-metadata","album=Original album","-metadata","comment=Keep this",str(f)],check=True)
        report=import_folder(self.catalog,f,self.cache)
        self.assertEqual(report["added"],1,report)
        with self.catalog.connect() as c:
            row=c.execute("SELECT track_id FROM locations WHERE path_key=?",(_path_key(f.resolve(strict=True)),)).fetchone()
            self.assertIsNotNone(row,"Imported file missing from normalized catalog path")
            track=row[0]
        return f,track

    def pcm(self,f):
        return subprocess.check_output([FFMPEG,"-v","error","-i",str(f),"-map","0:a:0","-c:a","pcm_s16le","-f","s16le","-"])

    def test_all_formats_replace_and_reimport(self):
        for ext in ("mp3","wav","flac","m4a","aac","ogg","opus","aiff","aif"):
            with self.subTest(ext=ext):
                f,track=self.audio(ext)
                pcm=self.pcm(f)
                fields={"title":"Nuovo titolo","artist":"Artista","album":"Release","year":2026,"label":"A State of Trance","genre":"Trance"}
                self.assertEqual(edit_metadata(self.catalog,[track],fields)["updated"],1)
                old=f;f=f.with_name("Nuovo titolo"+f.suffix)
                self.assertFalse(old.exists());self.assertTrue(f.exists())
                replace_cover(self.catalog,track,self.red,self.cache)
                replace_cover(self.catalog,track,self.blue,self.cache)
                correct(self.catalog,track,bpm=127.934,camelot="8A")
                tags=read_metadata(f)
                for k,v in fields.items():
                    if k=="album":self.assertEqual(tags["title"],v,(ext,k,tags))
                    elif k!="title":self.assertEqual(tags[k],v,(ext,k,tags))
                self.assertEqual(effective(self.catalog,track)["title"],"Nuovo titolo")
                self.assertEqual(effective(self.catalog,track)["album"],"Release")
                self.assertEqual(tags["bpm"],128)
                self.assertEqual(tags["musical_key"],"8A")
                self.assertTrue(read_tag(f,image=True).images.front_cover)
                import io
                pixel=Image.open(io.BytesIO(read_tag(f,image=True).images.front_cover.data)).getpixel((50,50))
                self.assertGreater(pixel[2],200)
                self.assertEqual(self.pcm(f),pcm)
                self.assertEqual(import_folder(self.catalog,f,self.cache)["unchanged"],1)
                with self.catalog.connect() as c:
                    loc=c.execute("SELECT digest FROM locations WHERE track_id=?",(track,)).fetchone()
                    self.assertEqual(loc[0],hashlib.sha256(f.read_bytes()).hexdigest())
                    self.assertEqual(c.execute("SELECT COUNT(*) FROM locations WHERE path_key=?",(_path_key(f.resolve(strict=True)),)).fetchone()[0],1)
                self.assertEqual(effective(self.catalog,track)["year"],2026)
                # A different PC / catalog cannot use prior database overrides.
                fresh=Catalog(self.root/("fresh-"+ext+".sqlite"))
                before=f.read_bytes()
                self.assertEqual(import_folder(fresh,f,self.cache)["added"],1)
                with fresh.connect() as c:
                    fresh_id=c.execute("SELECT id FROM tracks").fetchone()[0]
                result=effective(fresh,fresh_id)
                for k,v in fields.items():
                    self.assertEqual(result[k],v,(ext,k,result))
                self.assertEqual(f.read_bytes(),before)


    def test_beatport_write_and_preserve_existing(self):
        f,id=self.audio()
        local=effective(self.catalog,id)
        p=prepare_proposal(self.catalog,id,{"label":"Exact Label","year":2026},
             Image.new("RGB",(100,100),"blue"),"https://www.beatport.com/release/track/123",local)
        self.assertEqual(confirm_proposal(self.catalog,p,["label","year"],True,self.cache),{"updated":2,"cover":True})
        self.assertEqual(read_metadata(f)["label"],"Exact Label")
        self.assertEqual(read_metadata(f)["year"],2026)
        self.assertEqual(read_metadata(f)["title"],"Original")

    @patch("music_analysis.inspect_audio",return_value={"bpm":124.033,"camelot":"6A","wave":[0.0]})
    def test_analysis_cache_and_manual_reset(self,inspect):
        f,id=self.audio()
        worker=AutoEnrichment(self.catalog,self.cache,autostart=False)
        self.addCleanup(worker.close)
        with self.catalog.connect() as c:
            c.execute("INSERT INTO enrichment_scan_targets SELECT track_id,digest FROM locations WHERE track_id=?",(id,))
        analyze_track(self.catalog,id,"ffmpeg","ffprobe")
        self.assertEqual(read_metadata(f)["bpm"],124)
        self.assertEqual(read_metadata(f)["musical_key"],"6A")
        analyze_track(self.catalog,id,"ffmpeg","ffprobe")
        self.assertEqual(inspect.call_count,1)
        correct(self.catalog,id,bpm=128.9,camelot="7B")
        self.assertEqual(read_metadata(f)["bpm"],129)
        analyze_track(self.catalog,id,"ffmpeg","ffprobe",overwrite=True)
        self.assertEqual(read_metadata(f)["musical_key"],"7B")
        correct(self.catalog,id,bpm=None,camelot=None)
        self.assertEqual(read_metadata(f)["bpm"],124)
        self.assertEqual(read_metadata(f)["musical_key"],"6A")
        with self.catalog.connect() as c:
            self.assertEqual(c.execute("SELECT digest FROM enrichment_scan_targets").fetchone()[0],c.execute("SELECT digest FROM locations WHERE track_id=?",(id,)).fetchone()[0])

    def test_failure_rolls_back_metadata_and_file(self):
        f,id=self.audio()
        g,jd=self.audio(name="other")
        old=f.read_bytes()
        g.unlink()
        with self.assertRaises(ValueError):edit_metadata(self.catalog,[id,jd],{"title":"Changed"})
        self.assertEqual(f.read_bytes(),old)
        self.assertEqual(effective(self.catalog,id)["title"],"sample")
        self.assertEqual(list(self.root.glob(".as-tags-*")),[])
        with self.assertRaises(ValueError):replace_cover(self.catalog,id,f,self.cache)
        self.assertEqual(f.read_bytes(),old)

    def test_explicit_existing_catalog_sync(self):
        f,id=self.audio()
        self.catalog.write_file_tags=False
        edit_metadata(self.catalog,[id],{"year":2024,"label":"Previously saved"})
        self.catalog.write_file_tags=True
        self.assertNotEqual(read_metadata(f)["label"],"Previously saved")
        sync_catalog(self.catalog,[id],self.cache)
        self.assertEqual(read_metadata(f)["label"],"Previously saved")
        self.assertEqual(read_metadata(f)["year"],2024)

    def test_filename_only_keeps_exact_audio_bytes_and_identity(self):
        f,id=self.audio();old=f.read_bytes()
        with self.catalog.connect() as c:
            c.execute("INSERT INTO playlists VALUES('playlist','Personal')")
            c.execute("INSERT INTO playlist_items VALUES('playlist',0,?)",(id,))
            c.execute("UPDATE user_metadata SET rating=5,favorite=1 WHERE track_id=?",(id,))
        edit_metadata(self.catalog,[id],{"title":"Artist - New Name"})
        target=f.with_name("Artist - New Name.mp3")
        self.assertFalse(f.exists());self.assertEqual(target.read_bytes(),old)
        self.assertEqual(read_metadata(target)["title"],"Original")
        self.assertEqual(read_metadata(target)["album"],"Original album")
        self.assertEqual(import_folder(self.catalog,target,self.cache)["unchanged"],1)
        with self.catalog.connect() as c:
            self.assertEqual(_path_key(c.execute("SELECT path FROM locations WHERE track_id=?",(id,)).fetchone()[0]),_path_key(target))
            self.assertEqual(c.execute("SELECT track_id FROM playlist_items").fetchone()[0],id)
            self.assertEqual(tuple(c.execute("SELECT rating,favorite FROM user_metadata WHERE track_id=?",(id,)).fetchone()),(5,1))
            self.assertEqual(c.execute("SELECT count(*) FROM scan_signatures").fetchone()[0],1)
        edit_metadata(self.catalog,[id],{"album":"Track only","artist":"New Artist"})
        self.assertEqual(read_metadata(target)["title"],"Track only")
        self.assertEqual(read_metadata(target)["artist"],"New Artist")
        self.assertEqual(read_metadata(target)["album"],"Original album")
        self.assertEqual(effective(self.catalog,id)["title"],"Artist - New Name")

    def test_collision_and_invalid_name(self):
        f,id=self.audio();other=f.with_name("Occupied.mp3");other.write_bytes(b"do not replace")
        before=f.read_bytes()
        for invalid in ["Occupied","bad:filename","CON","../outside"]:
            with self.assertRaises(ValueError):edit_metadata(self.catalog,[id],{"title":invalid,"artist":"Changed"})
            self.assertEqual(f.read_bytes(),before)
            self.assertEqual(other.read_bytes(),b"do not replace")
            self.assertEqual(effective(self.catalog,id)["title"],"sample")
        self.assertFalse(list(self.root.glob(".as-tags-*")))

    def test_case_only_rename(self):
        f,id=self.audio(name="sample")
        edit_metadata(self.catalog,[id],{"title":"SAMPLE"})
        self.assertIn("SAMPLE.mp3",[x.name for x in self.root.iterdir()])
        self.assertNotIn("sample.mp3",[x.name for x in self.root.iterdir()])
        self.assertEqual(import_folder(self.catalog,f.with_name("SAMPLE.mp3"),self.cache)["unchanged"],1)

if __name__=="__main__":unittest.main()
