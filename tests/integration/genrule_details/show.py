"""Write down the arguments and the environment."""
import os
import sys

with open(sys.argv[1], "w") as file:
    names = [name for name in ("FIRST", "ProgramFiles(x86)", "LAST") if name in os.environ]
    for value in sys.argv[2:] + [os.environ[name] for name in names]:
        print(ascii(value), file=file)
