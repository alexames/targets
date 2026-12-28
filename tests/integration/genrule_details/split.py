"""Make a file for each word."""
import sys

with open(sys.argv[1]) as names:
    for name in names.read().split():
        open(f"{sys.argv[2]}/{name}", "w").close()
