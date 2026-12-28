import pathlib
import sys

source, output = map(pathlib.Path, sys.argv[1:])
output.write_text(source.with_name("common.hlsli").read_text() + source.read_text())
