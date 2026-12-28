"""Write schemas with an enumeration of the words in a file."""
import sys

source, fbs, proto, notes = sys.argv[1:]
with open(source, encoding="utf-8") as file:
    names = file.read().split()
with open(fbs, "w", encoding="utf-8") as file:
    file.write(f"enum Color : byte {{ {', '.join(names)} }}\n")
with open(proto, "w", encoding="utf-8") as file:
    values = " ".join(f"{name} = {index};" for index, name in enumerate(names))
    file.write(f'syntax = "proto3";\npackage common;\nenum Color {{ {values} }}\n')
with open(notes, "w", encoding="utf-8") as file:
    file.write(f"{len(names)} colors\n")
