"""Portable configuration paths: relative to the launcher parent, never the CWD."""
from pathlib import Path
ROOT=Path(__file__).resolve().parent.parent

def absolute(value,root=ROOT):
    if not value:return value
    p=Path(value)
    return str((p if p.is_absolute() else root/p).resolve())

def stored(value,root=ROOT):
    if not value:return value
    p=Path(absolute(value,root))
    try:return p.relative_to(root.resolve()).as_posix()
    except ValueError:return str(p)
