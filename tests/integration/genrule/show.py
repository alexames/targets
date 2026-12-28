import os
import sys

with open(sys.argv[1], "w") as file:
    for value in sys.argv[2:] + [os.environ["VALUE"]]:
        print(ascii(value), file=file)
if os.environ["VALUE"].startswith("configured/"):
    open(os.environ["VALUE"], "w").close()
