"""Write down the arguments and the environment."""
import os
import sys

with open(sys.argv[1], "w") as file:
    for value in sys.argv[2:] + [os.environ[name] for name in ("FIRST", "ProgramFiles(x86)", "LAST")]:
        print(ascii(value), file=file)
