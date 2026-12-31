"""Reserve one random ID and changelog entry for all packages of a new build."""

import argparse
import re
import secrets
import tomllib
from pathlib import Path


def stamp(root, summary):
    version = tomllib.loads((root / "pyproject.toml").read_text("utf8"))["project"]["version"]
    changelog = root / "CHANGELOG.md"
    info = root / "src/geoshottr/build_info.py"
    changes = changelog.read_text("utf8")
    source = info.read_text("utf8")
    header = re.search(r"^## (\S+).*?$", changes, re.M)
    if not header or header[1] != version or not summary.strip() or len(summary.splitlines()) != 1:
        raise ValueError(
            "Add the current version heading to CHANGELOG.md and supply a one-line summary"
        )
    while True:
        code = "".join(secrets.choice("abcdefghjkmnpqrstuvwxyz23456789") for _ in range(6))
        if code not in changes and not code.isalpha() and not code.isdigit():
            break
    updated, count = re.subn(r'^BUILD_ID = "[a-z0-9]{6}"$', f'BUILD_ID = "{code}"', source, flags=re.M)
    if count != 1:
        raise ValueError("Expected one build ID in build_info.py")
    entry = f"\n\n### Build `{code}`\n\n- {summary.strip()}"
    changelog.write_text(
        changes[: header.end()] + entry + changes[header.end() :], "utf8", newline="\n"
    )
    info.write_text(updated, "utf8", newline="\n")
    return code


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("summary")
    print(stamp(Path(__file__).resolve().parents[1], parser.parse_args().summary))
