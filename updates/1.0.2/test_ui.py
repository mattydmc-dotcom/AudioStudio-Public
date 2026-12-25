"""Offscreen Windows Qt smoke test for the existing-style queue."""
import os,sys,time,tempfile,subprocess
from pathlib import Path
from unittest.mock import patch
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'Launcher'))
from PySide6.QtWidgets import QApplication,QWidget,QMessageBox
import video_converter_host as v

app=QApplication([])
ff,fp=v.engine_pair([])
assert ff and fp
with tempfile.TemporaryDirectory() as t:
    root=Path(t);source=root/'fixture.mp4'
    subprocess.run([ff,'-v','error','-f','lavfi','-i','testsrc2=size=1280x720:rate=10','-t','1','-an','-c:v','mpeg4',str(source)],check=True)
    host=QWidget();page=v.mount(host,lambda:None,False,lambda:None,engine_folders=[Path(ff).parent],data_dir=root/'data')
    page.resize(1500,900);page.show();page.add_paths([source])
    def wait_for(pred,timeout=60):
        start=time.monotonic()
        while not pred():
            app.processEvents();time.sleep(.02)
            if time.monotonic()-start>timeout:raise TimeoutError('Qt page not ready')
    wait_for(lambda:bool(page.info))
    assert page.table.rowCount()==1 and page.table.item(0,3).text()=='1280 × 720'
    assert page.estimated_size.text().startswith('~')
    page.set_video_converter_theme(True);page.set_video_converter_theme(False)
    page.resolution.setCurrentText('480p (SD)');page.encoder.setCurrentText('CPU (compatibile)')
    with patch.object(QMessageBox,'question',return_value=QMessageBox.StandardButton.Yes):page.start_conversion()
    wait_for(lambda:not page.running)
    assert page.table.item(0,7).text()=='Completato',page.table.item(0,7).toolTip()
    assert v.probe_video(root/'fixture_480p.mp4',fp).height==480
    page.close();host.close()
print('Qt queue, metadata probe, both themes, conversion and result passed.')
