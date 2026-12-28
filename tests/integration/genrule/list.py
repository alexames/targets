import os
import sys

with open(sys.argv[1], "w") as out:
    for folder in sys.argv[2:]:
        for name in sorted(os.listdir(folder)):
            print(os.path.basename(folder), name, file=out)
