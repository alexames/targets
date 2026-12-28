"""Write an enum, and a function that returns the name of a value, from a list of names.

usage: make_enum.py <list> <header> <source>
"""
import pathlib
import sys

names, header, source = map(pathlib.Path, sys.argv[1:])
enum = names.stem.title()
values = names.read_text(encoding="utf-8").split()

header.write_text(f"""#pragma once

enum class {enum} {{ {', '.join(values)} }};

const char* name({enum} value);
""", encoding="utf-8")

cases = "\n".join(f'    case {enum}::{value}: return "{value}";' for value in values)
source.write_text(f"""#include "{header.name}"

const char* name({enum} value) {{
  switch (value) {{
{cases}
  }}
  return "";
}}
""", encoding="utf-8")
