import json,sys,tempfile,unittest
from pathlib import Path
here=Path(__file__).resolve()
if (here.parent/"Launcher").is_dir():sys.path.insert(0,str(here.parent/"Launcher"))
else:sys.path.insert(0,str(here.parent.parent/"updates/1.0.7/Launcher"))
from library_host import load_columns,save_columns

class PreferenceTests(unittest.TestCase):
    def test_disk_persistence(self):
        with tempfile.TemporaryDirectory() as tmp:
            file=Path(tmp)/"music_library"/"columns.json"
            self.assertIsNone(load_columns(file))
            value={"order":[0,3,1,2,4,5,6,7,8,9,10],"hidden":[5,9],"widths":[100]*11}
            save_columns(file,value)
            self.assertEqual(load_columns(file),value)
            self.assertEqual(json.loads(file.read_text()),value)
            with self.assertRaises(ValueError):save_columns(file,{"order":[0]*11,"hidden":[],"widths":None})
            self.assertEqual(load_columns(file),value)
            reset={"order":list(range(11)),"hidden":[],"widths":None}
            save_columns(file,reset);self.assertEqual(load_columns(file),reset)
            self.assertEqual(list(file.parent.iterdir()),[file])

if __name__=="__main__":unittest.main()
