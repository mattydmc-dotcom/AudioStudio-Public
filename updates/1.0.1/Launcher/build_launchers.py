"""Generate small GUI EXEs locally, using the existing Windows .NET compiler.
No dependency download, no installation and no GitHub Actions."""
import ast
import base64
import os
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import shutil

HERE=Path(__file__).resolve().parent
BASE=HERE.parent
DATA=HERE/'DATA'
NAMES={'home':'AudioStudio','player':'AudioStudio Player','video':'AudioStudio Video Studio','library':'AudioStudio Music Library'}
CS=r"""
using System;
using System.IO;
using System.Diagnostics;
using System.Text;
using System.Windows.Forms;
using System.Reflection;
using System.Runtime.InteropServices;
[assembly: AssemblyTitle("APP_TITLE")]
[assembly: AssemblyProduct("AudioStudio")]
[assembly: AssemblyDescription("AudioStudio portable launcher")]
static class Program {
    [DllImport("user32.dll")] static extern bool AllowSetForegroundWindow(uint pid);
    // Match Windows CommandLineToArgvW rules, including trailing backslashes.
    static string Quote(string s) {
        StringBuilder b=new StringBuilder(); b.Append('"'); int slash=0;
        foreach(char c in s) {
            if(c=='\\') {slash++; continue;}
            if(c=='"') {b.Append('\\',slash*2+1);b.Append('"');}
            else {b.Append('\\',slash);b.Append(c);}
            slash=0;
        }
        b.Append('\\',slash*2);b.Append('"');return b.ToString();
    }
    [STAThread] static void Main(string[] args) {
        try {
            string root=AppDomain.CurrentDomain.BaseDirectory;
            string launcher=Path.Combine(root,"Launcher");
            string relative=Path.Combine(root,@".portable-build\python\tools\python.exe");
            string py=relative;
            if(!File.Exists(py)) {
                string config=Path.Combine(launcher,@"DATA\runtime-path.txt");
                if(File.Exists(config))py=File.ReadAllText(config).Trim();
            }
            if(!File.Exists(py)) {
                MessageBox.Show("Runtime portable non trovato. Esegui Launcher\\Crea-EXE.cmd dalla suite.","AudioStudio");return;
            }
            string entry=Path.Combine(launcher,"portable_entry.py");
            if(!File.Exists(entry))throw new FileNotFoundException("Cartella Launcher incompleta.",entry);
            StringBuilder command=new StringBuilder("-I "+Quote(entry)+" APP_MODE");
            foreach(string x in args)command.Append(" ").Append(Quote(x));
            ProcessStartInfo info=new ProcessStartInfo(py,command.ToString());
            info.WorkingDirectory=root;info.UseShellExecute=false;info.CreateNoWindow=true;
            using (Process child=Process.Start(info)) {
                if ("APP_MODE"=="player" && child!=null && args.Length>0)
                    AllowSetForegroundWindow((uint)child.Id);
            }
        } catch(Exception e) {MessageBox.Show(e.Message,"AudioStudio",MessageBoxButtons.OK,MessageBoxIcon.Error);}
    }
}
"""

def read_home_graphics():
    # Read the approved PNG and the very same paths/colors used by the Home.
    source=ast.parse((HERE/'home.py').read_text(encoding='utf-8'))
    logo=colors=glyphs=None
    for node in ast.walk(source):
        if isinstance(node,ast.Assign):
            for target in node.targets:
                if isinstance(target,ast.Name):
                    if target.id=='HOME_ICON_PNG_B64':logo=ast.literal_eval(node.value)
                    elif target.id=='glyphs':glyphs=ast.literal_eval(node.value)
    for node in source.body:
        if isinstance(node,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='DEFAULTS' for t in node.targets):
            colors={x.elts[0].value:x.elts[3].value for x in node.value.elts}
    if not logo or not colors or not glyphs:raise RuntimeError('Grafica Home approvata non trovata.')
    return base64.b64decode(logo),colors,glyphs

def make_icons(folder):
    from PySide6.QtCore import QByteArray,QBuffer,QIODevice,Qt
    from PySide6.QtGui import QImage,QPainter
    from PySide6.QtSvg import QSvgRenderer
    logo,colors,glyphs=read_home_graphics()
    folder.mkdir(parents=True,exist_ok=True)
    for mode in NAMES:
        pngs=[]
        for size in (16,24,32,48,64,128,256):
            if mode=='home':
                img=QImage.fromData(logo,'PNG').scaled(size,size,Qt.KeepAspectRatio,Qt.SmoothTransformation)
            else:
                img=QImage(size,size,QImage.Format_ARGB32);img.fill(Qt.transparent)
                svg=f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64"><rect x="2" y="2" width="60" height="60" rx="13" fill="#22272D" stroke="#42484E"/><g transform="translate(12 12) scale(1.25)" stroke="{colors[mode]}" stroke-width="2.1" fill="none" stroke-linecap="round" stroke-linejoin="round"><path d="{glyphs[mode]}"/></g></svg>'
                renderer=QSvgRenderer(QByteArray(svg.encode()))
                painter=QPainter(img);renderer.render(painter);painter.end()
            if img.isNull():raise RuntimeError('Icona non valida: '+mode)
            buf=QBuffer();buf.open(QIODevice.WriteOnly)
            if not img.save(buf,'PNG'):raise RuntimeError('Impossibile creare icona '+mode)
            pngs.append((size,bytes(buf.data())))
        offset=6+16*len(pngs);directory=[];body=[]
        for size,png in pngs:
            edge=size if size<256 else 0
            directory.append(struct.pack('<BBBBHHII',edge,edge,0,0,1,32,len(png),offset))
            body.append(png);offset+=len(png)
        (folder/f'{mode}.ico').write_bytes(struct.pack('<HHH',0,1,len(pngs))+b''.join(directory+body))

def main():
    if os.name!='nt':raise RuntimeError('La compilazione degli EXE richiede Windows.')
    windir=Path(os.environ['WINDIR'])/'Microsoft.NET'
    compiler=next((x for x in (windir/'Framework64/v4.0.30319/csc.exe',windir/'Framework/v4.0.30319/csc.exe') if x.is_file()),None)
    if compiler is None:raise RuntimeError('Compilatore .NET Framework non presente. Nessun componente verra installato.')
    for f in ('home.py','portable_entry.py','player_standalone.py','library_host.py'):
        if not (HERE/f).is_file():raise RuntimeError('File mancante: '+f)
    DATA.mkdir(exist_ok=True)
    # Build together in staging; leave the previous working launches intact on compile errors.
    with tempfile.TemporaryDirectory(prefix='AudioStudio-EXE-',dir=DATA) as td:
        stage=Path(td)
        make_icons(stage)
        for mode,name in NAMES.items():
            src=stage/(mode+'.cs')
            src.write_text(CS.replace('APP_MODE',mode).replace('APP_TITLE',name),encoding='utf-8')
            exe=stage/(name+'.exe')
            subprocess.run([str(compiler),'/nologo','/target:winexe','/platform:anycpu','/optimize+','/reference:System.Windows.Forms.dll',f'/win32icon:{stage/(mode+".ico")}',f'/out:{exe}',str(src)],check=True)
            if exe.read_bytes()[:2]!=b'MZ':raise RuntimeError('EXE non valido: '+name)
        existing=[BASE/(name+'.exe') for name in NAMES.values() if (BASE/(name+'.exe')).exists()]
        if existing:
            print('Gia presenti: '+', '.join(x.name for x in existing))
            if input('Sostituire questi avvii? [s/N] ').strip().lower()!='s':return 1
        (DATA/'runtime-path.txt').write_text(str(Path(sys.executable).resolve()),encoding='utf-8')
        icons=DATA/'Icons';icons.mkdir(exist_ok=True)
        for mode,name in NAMES.items():
            dest=BASE/(name+'.exe')
            if dest.exists():shutil.copy2(dest,dest.with_suffix('.exe.bak'))
            os.replace(stage/(name+'.exe'),dest)
            os.replace(stage/(mode+'.ico'),icons/(mode+'.ico'))
    for mode in ('player','video'):
        name=NAMES[mode]
        (BASE/f'Registra {name}.cmd').write_text(f'@echo off\nstart "" "%~dp0{name}.exe" --register\n',encoding='ascii')
    print('\nCreati nella cartella:',BASE)
    for name in NAMES.values():print('  '+name+'.exe')
    print('Per le app predefinite, usa i due file Registra ...cmd.')
    return 0

if __name__=='__main__':
    try:sys.exit(main())
    except Exception as exc:print('Errore:',exc);sys.exit(1)
