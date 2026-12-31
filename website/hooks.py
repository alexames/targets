"""Turn the Markdown files of the repository, which are written for GitHub, into pages of the website.

The home page is the README. Links to files that are no page lead to GitHub.
"""
import pathlib
import re

from mkdocs.structure.files import File

REPOSITORY = pathlib.Path(__file__).resolve().parents[1]
# Pages from outside of docs/, by their place in the repository
EXTRA = {"README.md": "index.md", "CHANGELOG.md": "CHANGELOG.md"}
CODE = re.compile(r"(^```.*?^```$|`[^`\n]*`)", re.MULTILINE | re.DOTALL)
LINK = re.compile(r"\]\((?![a-z]+:|#)([^()\s#]+)(#[^()\s]*)?\)")


def convert(text, folder, github):
    """Correct the links of a document that is in a folder of the repository."""
    def link(match):
        target = (folder / match[1]).resolve()
        name = target.relative_to(REPOSITORY).as_posix()
        anchor = match[2] or ""
        if name in EXTRA:
            return f"]({EXTRA[name]}{anchor})"
        if target.parent == REPOSITORY / "docs" and target.suffix == ".md":
            return f"]({target.name}{anchor})"
        kind = "tree" if target.is_dir() else "blob"
        return f"]({github}/{kind}/main/{name}{anchor})"

    parts = CODE.split(text)
    parts[::2] = [LINK.sub(link, part) for part in parts[::2]]
    # In a table, GitHub needs a backslash in front of this sign even in code. Here it would show.
    parts[1::2] = [part if part.startswith("```") else part.replace("\\|", "|") for part in parts[1::2]]
    return "".join(parts)


def on_files(files, config):
    for source, name in EXTRA.items():
        text = (REPOSITORY / source).read_text(encoding="utf-8")
        files.append(File.generated(config, name, content=text))
    return files


def on_page_markdown(markdown, page, config, files):
    folder = REPOSITORY if page.file.src_uri in EXTRA.values() else REPOSITORY / "docs"
    return convert(markdown, folder, config.repo_url.rstrip("/"))
