import argparse
import json
import pathlib

parser = argparse.ArgumentParser()
parser.add_argument("--data", type=pathlib.Path)
parser.add_argument("--template", type=pathlib.Path)
parser.add_argument("output", type=pathlib.Path)
args = parser.parse_args()
args.output.write_text(args.template.read_text().format(**json.loads(args.data.read_text())))
