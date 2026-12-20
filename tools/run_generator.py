"""Run one build action with a private working tree and explicit inputs."""
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
from collections import defaultdict


def run(root, out_dir, params):
    fields = defaultdict(list)
    for item in params:
        key, value = item.split("=", 1)
        fields[key].append(value)
    mapping = {}

    def stage(path):
        path = Path(os.path.abspath(path))
        if path not in mapping:
            for base in sorted(mapping, key=lambda p: len(p.parts), reverse=True):
                if base in path.parents:
                    mapping[path] = mapping[base] / path.relative_to(base)
                    break
            else:
                mapping[path] = root / str(len(mapping)) / path.name
        return mapping[path]

    for key in ("source", "binary"):
        stage(fields[key][0]).mkdir(parents=True, exist_ok=True)
    cwd = stage(Path.cwd())
    cwd.mkdir(parents=True, exist_ok=True)
    stage(out_dir).mkdir(parents=True, exist_ok=True)
    inputs = set()
    for path in fields["input"]:
        dest = stage(path)
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path, dest)
        inputs.add(dest)
    outputs = {}
    for path in fields["output"]:
        dest = Path(out_dir) / path
        if Path(fields["binary"][0]).resolve() not in dest.resolve().parents:
            sys.exit(f"targets_codegen output must stay under CMAKE_BINARY_DIR: {dest}")
        local = stage(dest)
        local.parent.mkdir(parents=True, exist_ok=True)
        if local in inputs:
            sys.exit(f"targets_codegen: output overwrites input {dest}")
        outputs[local] = dest

    # Rewrite the original argument vector once, including embedded -Dname=paths.
    replacements = {name: str(dst) for src, dst in mapping.items()
                    for name in (str(src), src.as_posix())}
    pattern = re.compile("|".join(map(re.escape, sorted(replacements, key=len, reverse=True)))
                         + r"(?=[/\\]|$)")
    args = [pattern.sub(lambda m: Path(replacements[m.group()]).as_posix(), arg)
            for arg in fields["arg"]]
    tool = fields["tool"][0]
    temp = root / "tmp"
    temp.mkdir()
    env = {k: os.environ[k] for k in ("SystemRoot", "WINDIR", "COMSPEC") if k in os.environ}
    env.update(PATH=os.path.dirname(tool) + os.pathsep + os.defpath, TZ="UTC", LC_ALL="C",
               TMP=str(temp), TEMP=str(temp), TMPDIR=str(temp), PYTHONDONTWRITEBYTECODE="1")
    for setting in fields["env"]:
        name, value = setting.split("=", 1)
        env[name] = value
    subprocess.run([tool, *args], cwd=cwd, env=env, check=True)
    for file in root.rglob("*"):
        if file.is_file() and temp not in file.parents and file not in inputs and file not in outputs:
            sys.exit(f"targets_codegen: undeclared output {file.relative_to(root)}")
    for local, dest in outputs.items():
        if not local.is_file() or local.is_symlink():
            sys.exit(f"targets_codegen: generator did not produce {dest}")
    for local, dest in outputs.items():
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(local, dest)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="targets-", dir=sys.argv[1]) as scratch:
        run(Path(scratch), sys.argv[1], sys.argv[2:])
