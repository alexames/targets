"""The code in the documentation, and the files that its examples make up.

usage: documents.py <folder> <document>...    write these files into a folder
"""
import pathlib
import re
import sys

REPOSITORY = pathlib.Path(__file__).resolve().parents[2]
FENCE = re.compile(r"^```(\w*)\n(.*?)^```$", re.MULTILINE | re.DOTALL)
FILE = re.compile(r"(?:#|//|<!--) ([\w./-]+\.\w+)(?: -->)?")


def blocks(document):
    """Yield the line, the language, the code and the name of the file of each block.

    A complete example names its file in a comment, in its first line or hidden in the line
    before the block. The usage text of the port consists of one example.
    """
    text = document.read_text(encoding="utf-8")
    if document.suffix != ".md":
        code = re.findall(r"^(?: {4}(.*)|())$", text, re.MULTILINE)
        yield 1, "cmake", "\n".join(line for line, _ in code) + "\n", "usage.cmake"
        return
    for match in FENCE.finditer(text):
        language, code = match.groups()
        before = text[:match.start()].splitlines()
        name = FILE.fullmatch(code.split("\n", 1)[0]) or (before and FILE.fullmatch(before[-1]))
        yield len(before) + 1, language, code, name and name.group(1)


def write_examples(folder, documents):
    written = {}
    for document in documents:
        for _, _, code, name in blocks(pathlib.Path(document)):
            if name:
                written.setdefault(name, []).append(code)
    for name, parts in written.items():
        path = pathlib.Path(folder, name)
        if path.exists():
            sys.exit(f"{path} exists already")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("\n".join(parts), encoding="utf-8")


if __name__ == "__main__":
    write_examples(sys.argv[1], sys.argv[2:])
