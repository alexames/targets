"""Stand in for flatc and protoc, as far as the enumerations and imports of this project go."""
import os
import re
import sys


def main(arguments):
    folders, output, services, prefix, path = [], "", "", "", ""
    while arguments:
        argument = arguments.pop(0)
        if argument == "-I":
            folders.append(arguments.pop(0))
        elif argument == "-o":
            output = arguments.pop(0)
        elif argument == "--include-prefix":
            prefix = arguments.pop(0) + "/"
        elif argument.startswith("--cpp_out="):
            output = argument.partition("=")[2]
        elif argument.startswith("--grpc_out="):
            services = argument.partition("=")[2]
        elif argument.startswith("--plugin=") and not os.path.exists(argument.split("=")[2]):
            sys.exit(f"There is no {argument}")
        elif not argument.startswith("-"):
            path = argument
    with open(path, encoding="utf-8") as file:
        text = file.read()

    proto = path.endswith(".proto")
    suffix = ".pb.h" if proto else "_generated.h"
    header = "#pragma once\n"
    if proto and " optional " in text and "--experimental_allow_proto3_optional" not in sys.argv:
        sys.exit(f"{path}: This file contains proto3 optional fields, but the flag is not set")
    for name in re.findall(r'^(?:include|import) "([^"]+)";', text, re.MULTILINE):
        if name == "google/protobuf/timestamp.proto":
            continue  # protoc brings it.
        if not any(os.path.exists(f"{folder}/{name}") for folder in (os.path.dirname(path), *folders)):
            sys.exit(f"error: unable to locate include file: {name}, from {path}")
        if not name.startswith("google/"):
            header += f'#include "{prefix}{os.path.splitext(name)[0]}{suffix}"\n'
    scope = re.search(r"^(?:namespace|package) (\w+);", text, re.MULTILINE)
    if scope:
        header += f"namespace {scope[1]} {{\n"
    for name, values in re.findall(r"enum (\w+)[^{]*{ ([^}]*) }", text):
        values = values.replace(";", ",")
        kind = "enum" if proto else "enum class"
        if not proto and "--scoped-enums" not in sys.argv:
            kind, values = "enum", re.sub(r"(\w+)(?=,|$| =)", rf"{name}_\1", values.strip())
        header += f"{kind} {name} : int {{ {values} }};\n"
    if scope:
        header += "}\n"

    stem = os.path.splitext(os.path.basename(path))[0]
    if proto:
        roots = [folder for folder in folders if path.startswith(folder + "/")]
        if not roots:
            sys.exit(f"{path}: File does not reside within any path specified using -I")
        stem = os.path.splitext(path[len(roots[0]) + 1:])[0]
        os.makedirs(os.path.dirname(f"{output}/{stem}"), exist_ok=True)
        with open(f"{output}/{stem}.pb.cc", "w", encoding="utf-8") as file:
            file.write(f'#include "{stem}.pb.h"\n')
        if services:
            with open(f"{services}/{stem}.grpc.pb.cc", "w", encoding="utf-8") as file:
                file.write(f'#include "{stem}.grpc.pb.h"\n')
            with open(f"{services}/{stem}.grpc.pb.h", "w", encoding="utf-8") as file:
                file.write(f'#pragma once\n#include "{stem}.pb.h"\nnamespace {scope[1]} {{\n')
                for name in re.findall(r"^service (\w+)", text, re.MULTILINE):
                    file.write(f"struct {name} {{ static const char* service_full_name() "
                               f"{{ return \"{scope[1]}.{name}\"; }} }};\n")
                file.write("}\n")
    elif "-b" in sys.argv:
        suffix, header = ".bfbs", " ".join(sys.argv[1:])
    with open(f"{output}/{stem}{suffix}", "w", encoding="utf-8") as file:
        file.write(header)


main(sys.argv[1:])
