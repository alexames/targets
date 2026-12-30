"""List the files of a folder."""
import os
import sys

with open(sys.argv[2], "w") as file:
    file.write(" ".join(sorted(os.listdir(sys.argv[1]))))
