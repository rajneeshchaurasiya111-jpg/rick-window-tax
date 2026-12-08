"""Run once from your project folder if it is not C:\\cartoon-kit:  python set_root.py
Points the kit's scripts at this folder."""
import pathlib
here = pathlib.Path(__file__).resolve().parent
n = 0
for p in here.rglob("*.py"):
    if p == pathlib.Path(__file__).resolve(): continue
    s = p.read_bytes().decode("utf8")
    t = s.replace("C:\\" + "cartoon-kit", str(here)).replace("C:/" + "cartoon-kit", here.as_posix())
    if t != s: p.write_bytes(t.encode("utf8")); n += 1
print("pointed", n, "files at", here)
