"""Write a text to each of the files."""
import os
import sys

for name in sys.argv[2:]:
    os.makedirs(os.path.dirname(name) or ".", exist_ok=True)
    with open(name, "w") as file:
        file.write(sys.argv[1])
