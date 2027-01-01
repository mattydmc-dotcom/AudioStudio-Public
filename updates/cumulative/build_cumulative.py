"""Assemble already-tested release assets; do not rebuild or embed full runtime."""
import argparse
import hashlib
import itertools
import json
import shutil
import subprocess
import tempfile
import zipfile
from pathlib import Path

import apply_update as installer

HERE=Path(__file__).resolve().parent


def read_config(path=HERE/"releases.json"):
    return json.loads(path.read_text(encoding="utf-8"))


def download(config, folder):
    folder.mkdir(parents=True,exist_ok=True)
    for release in [config["baseline"],*config["patches"]]:
        dest=folder/release["name"]
        if not dest.exists():
            subprocess.run(["gh","release","download",release["tag"],"--pattern",release["name"],"--dir",str(folder)],check=True)
        with dest.open("rb") as f:
            assert hashlib.file_digest(f,"sha256").hexdigest()==release["sha256"], "Asset SHA-256 mismatch: "+dest.name


def collect(config, folder):
    versions=[]
    all_names=set()
    binary_base={}
    for release in config["patches"]:
        with zipfile.ZipFile(folder/release["name"]) as z:
            if "binary_target" in release:
                m=json.loads(z.read("manifest.json"))
                name=release["binary_target"]
                binary_base[name]=m["old"]
                entries={name:z.read(release["binary_member"])}
                assert installer.sha(entries[name])==m["new"]
            else:
                manifest=json.loads(z.read("payload-sha256.json"))
                entries={name:z.read(name) for name in manifest}
                assert all(installer.sha(data)==manifest[name] for name,data in entries.items())
            for name in entries:
                installer.safe_name(name)
            versions.append(entries)
            all_names.update(entries)
    for patch in config.get("local_patches",[]):
        patch_dir=HERE.parent/patch["version"]
        entries={name:(patch_dir/name).read_bytes() for name in patch["files"]}
        for name in entries:
            installer.safe_name(name)
            all_names.add(name)
        versions.append(entries)
    with zipfile.ZipFile(folder/config["baseline"]["name"]) as z:
        names=set(z.namelist())
        flags=[n for n in names if n.endswith("FULL-PACKAGE.flag")]
        assert len(flags)==1,"Full package root not found"
        prefix=flags[0][:-len("FULL-PACKAGE.flag")]
        original={name:z.read(prefix+name) for name in sorted(all_names) if prefix+name in names}
        missing=all_names-set(original)
        # These are the only program files introduced since 1.0.0.
        assert missing=={"Launcher/album_archive.py","Launcher/video_converter_host.py","Apps/MusicLibrary/music_library/file_tags.py","Apps/MusicLibrary/music_library/metadata_editor.py"},f"Unexpected baseline differences: {missing}"
        assert prefix+"AudioStudio.exe" in names
        for name,expected in binary_base.items():
            assert installer.sha(original[name])==expected,"Video runtime baseline mismatch"
    latest=original.copy()
    allowed={name:[data] for name,data in original.items()}
    for entries in versions:
        latest.update(entries)
        for name,data in entries.items():
            allowed.setdefault(name,[]).append(data)
    for name,data in latest.items():
        if name.endswith(".py"):
            compile(data,name,"exec")
        elif name.endswith(".exe"):
            assert data[:2]==b"MZ"
    return original,versions,latest,allowed


def make_payload(config, out, original, latest, allowed):
    if out.exists():shutil.rmtree(out)
    out.mkdir(parents=True)
    manifest={"version":config["version"],"files":{}}
    for name,data in sorted(latest.items()):
        p=out/"payload"/name
        p.parent.mkdir(parents=True,exist_ok=True)
        p.write_bytes(data)
        hashes={installer.sha(x) for x in allowed[name]}
        blobs={installer.blob(x) for x in allowed[name]} if name.endswith(".py") else set()
        # Previously distributed 1.0.1 variants explicitly accepted by the
        # official 1.0.1 updater; don't accept arbitrary edited code.
        if name=="Launcher/library_patch.py":
            blobs.update(["0d11e7333183f614f1d2439fc7e152e51c19fe13","9e340c91a3e4ca324cfe9eb37472ade45fa0cb4a"])
        manifest["files"][name]={"new":installer.sha(data),"accepted_sha256":sorted(hashes),"accepted_git_blob":sorted(blobs),"new_in_updates":name not in original}
    (out/"manifest.json").write_text(json.dumps(manifest,indent=2),encoding="utf-8")
    for n in ("Aggiorna-AudioStudio.cmd","apply_update.py","LEGGIMI.txt"):
        shutil.copy2(HERE/n,out/n)


def fixture(root, state, latest):
    protected={
        "Launcher/DATA/home.json":b'{"personal":"keep"}',
        "Launcher/DATA/Icons/video.ico":b"personal icon",
        "Dati-Collaudo-Music-Library/music_library/catalog.sqlite":b"catalog fixture",
        "Dati-Collaudo-Music-Library/music_library/covers/cover.png":b"cover",
        "Music/example.mp3":b"audio fixture",
        "AudioStudio.exe":b"MZ unchanged suite",
        "AudioStudio Video Studio.exe":b"MZ unchanged association wrapper",
        "AudioStudio Music Library.exe":b"MZ unchanged library wrapper",
        "FULL-PACKAGE.flag":b"1.0",
    }
    for name in latest:
        (root/name).parent.mkdir(parents=True,exist_ok=True)
    for name,data in (state|protected).items():
        p=root/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(data)
    return protected


def snapshot(root,names):
    return {n:(root/n).read_bytes() if (root/n).is_file() else None for n in names}


def test_install(out, original, versions, latest):
    # Every combination of previously installed patches, including partial
    # updates on separate apps and the already-current state.
    count=0
    for flags in itertools.chain(((*prior,False,False,False) for prior in itertools.product((False,True),repeat=len(versions)-3)), [tuple(True for _ in versions[:-3])+recent for recent in itertools.product((False,True),repeat=3) if any(recent)]):
        state=original.copy()
        for enabled,patch in zip(flags,versions):
            if enabled:state.update(patch)
        with tempfile.TemporaryDirectory() as d:
            root=Path(d).resolve()
            protected=fixture(root,state,latest)
            backup=installer.apply(root,out,quiet=True)
            assert snapshot(root,latest)==latest
            assert snapshot(root,protected)==protected
            assert installer.apply(root,out,quiet=True) is None
            if backup:
                changed=json.loads((backup/"modifiche.json").read_text(encoding="utf-8"))
                for name,existed in changed.items():
                    assert existed==(name in state)
                    if existed:assert (backup/name).read_bytes()==state[name]
            count+=1
    # Refuse unknown files before changing anything.
    with tempfile.TemporaryDirectory() as d:
        root=Path(d).resolve();protected=fixture(root,original,latest)
        name="Launcher/library_patch.py"
        (root/name).write_bytes(b"unknown modified code")
        before=snapshot(root,latest)
        try:installer.apply(root,out,quiet=True)
        except ValueError:pass
        else:raise AssertionError("Unknown version accepted")
        assert snapshot(root,latest)==before and snapshot(root,protected)==protected
    # Simulate an interrupted write after several replacements. Both replaced
    # and newly-created files must roll back, personal files remain unchanged.
    with tempfile.TemporaryDirectory() as d:
        root=Path(d).resolve();protected=fixture(root,original,latest)
        before=snapshot(root,latest)
        replace=installer.os.replace
        calls=0
        def fail_once(src,dst):
            nonlocal calls
            calls+=1
            if calls==5:raise PermissionError("Simulated locked executable")
            return replace(src,dst)
        installer.os.replace=fail_once
        try:
            try:installer.apply(root,out,quiet=True)
            except RuntimeError:pass
            else:raise AssertionError("Simulated failure not detected")
        finally:installer.os.replace=replace
        assert snapshot(root,latest)==before and snapshot(root,protected)==protected
    print(f"Verified {count} version combinations, idempotency, backup, unknown-version rejection, rollback and personal data preservation.")


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--inputs",type=Path,default=Path("cumulative-inputs"))
    parser.add_argument("--dist",type=Path,default=Path("dist"))
    parser.add_argument("--no-download",action="store_true")
    args=parser.parse_args()
    config=read_config()
    if not args.no_download:download(config,args.inputs)
    original,versions,latest,allowed=collect(config,args.inputs)
    out=args.dist/("AudioStudio-"+config["version"]+"-Cumulativo")
    make_payload(config,out,original,latest,allowed)
    test_install(out, original,versions,latest)
    archive=shutil.make_archive(str(out),"zip",out)
    print(archive,Path(archive).stat().st_size,"bytes")


if __name__=="__main__":main()
