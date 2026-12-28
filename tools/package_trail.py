from pathlib import Path
import zipfile
import hashlib
import sys

workspace=Path(__file__).resolve().parent.parent
project=workspace/"app"
python=Path(sys.executable).parent
bundle=workspace/"tools"/"TeyvatTrail-payload.zip"
excluded={"__pycache__","site-packages","test","tests","ensurepip","idlelib","turtledemo","venv","user"}

with zipfile.ZipFile(bundle,"w",zipfile.ZIP_DEFLATED,compresslevel=6) as z:
    for name in ["python.exe","pythonw.exe","python3.dll","python313.dll","vcruntime140.dll","vcruntime140_1.dll","LICENSE.txt","NEWS.txt"]:
        z.write(python/name,"python/"+name)
    for directory in ("Lib","DLLs","tcl"):
        for p in (python/directory).rglob("*"):
            rel=p.relative_to(python)
            if p.is_file() and not excluded.intersection(rel.parts) and not p.name.startswith("_test"):
                z.write(p,"python/"+rel.as_posix())
    for p in project.rglob("*"):
        rel=p.relative_to(project)
        if p.is_file() and not excluded.intersection(rel.parts):
            z.write(p,"app/"+rel.as_posix())
    z.write(workspace/"README.md","app/README.md")
    z.write(workspace/"tools"/"trail_bootstrap.py","app/main.py")
print(bundle, bundle.stat().st_size, hashlib.sha256(bundle.read_bytes()).hexdigest())

