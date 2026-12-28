import pathlib
import sys

book, folder = map(pathlib.Path, sys.argv[1:])
folder.mkdir(exist_ok=True)
for number, page in enumerate(book.read_text().split("# ")[1:], 1):
    (folder / f"{number}.txt").write_text(page)
