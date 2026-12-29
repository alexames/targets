"""Make an enum and a function that names its values from a list of names."""
import os
import pathlib
import sys

source, prefix, header, code = map(pathlib.Path, sys.argv[1:])
name = source.stem.title()
values = source.read_text().split()
header.write_text(f"""#pragma once
enum class {name} {{ {', '.join(values)} }};
const char* name({name} value);
""")
cases = "".join(f'  case {name}::{value}: return "{prefix.read_text()}{value}";\n' for value in values)
code.write_text(f"""#include "{os.path.relpath(header, code.parent)}"
const char* name({name} value) {{
  switch (value) {{
{cases}  }}
  return "";
}}
""")
with open(os.path.join(os.environ["LOG"], source.stem), "a") as log:
    log.write(f"{source.stem}\n")
