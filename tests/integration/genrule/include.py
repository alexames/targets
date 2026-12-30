"""Replace each line "include <file>" by the file."""
import os
import pathlib
import sys

source, dest, depfile = map(pathlib.Path, sys.argv[1:])
found = []
text = ""
for line in source.read_text().splitlines():
    if line.startswith("include "):
        found.append(source.parent / line[8:])
        line = found[-1].read_text().strip()
    text += line + "\n"
dest.write_text(text)
names = " ".join(str(path).replace(" ", "\\ ") for path in found)
depfile.write_text(f"{dest}: {names}\n")
with open(os.path.join(os.environ["LOG"], "include"), "a") as log:
    log.write("include\n")
