"""Write a file with every value of a byte."""
import sys

with open(sys.argv[1], "wb") as file:
    file.write(bytes(range(256)))
