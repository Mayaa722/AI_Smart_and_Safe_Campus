import sys
import shutil
import zipfile
from pathlib import Path

folder = Path(sys.argv[1])
pkl = next(folder.rglob("data.pkl"))
root = pkl.parent
tmp = folder.with_name(folder.stem + "_fixed.pt")
with zipfile.ZipFile(tmp, "w", zipfile.ZIP_STORED) as z:
    for p in sorted(root.rglob("*")):
        if p.is_file():
            z.write(p, f"{root.name}/{p.relative_to(root).as_posix()}")
shutil.rmtree(folder)
tmp.rename(folder)
print("rebuilt:", folder, round(folder.stat().st_size / 1024**2, 1), "MB")