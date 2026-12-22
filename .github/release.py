#!/usr/bin/env python3
"""Builds this skill's release files from this commit, the way Skill Lab's publish steps made them: the main skill
folder as <id>.zip and <id>-<version>.zip, its SKILL.md byte for byte as <repository>.md, and skill.json (id,
version, tag, file name, sha-256) for the free-skills pages. It also writes the release's title and notes from
.github/RELEASE-NOTES.md. It reads only this repository and sends nothing anywhere.

    python3 .github/release.py VERSION OUT_DIR     (GITHUB_REPOSITORY names the repository: owner/name)
"""
import hashlib
import json
import os
import sys
import zipfile
from pathlib import Path


def main(version: str, out: str) -> int:
    out = Path(out)
    assets = out / "assets"
    assets.mkdir(parents=True, exist_ok=True)
    folders = sorted(p.parent.name for p in Path(".").glob("*/SKILL.md") if not p.parent.name.startswith("."))
    main_folder = [f for f in folders if all(o == f or o.startswith(f + "-") for o in folders)]
    if len(main_folder) != 1:
        print(f"no single main skill folder among {folders}"); return 1
    sid = main_folder[0]
    repo = os.environ["GITHUB_REPOSITORY"].split("/", 1)[1]

    for name in (f"{sid}.zip", f"{sid}-{version}.zip"):
        with zipfile.ZipFile(assets / name, "w", zipfile.ZIP_DEFLATED) as z:
            for p in sorted(Path(sid).rglob("*")):
                if p.is_file():
                    info = zipfile.ZipInfo(p.as_posix(), date_time=(2026, 1, 1, 0, 0, 0))
                    info.compress_type = zipfile.ZIP_DEFLATED
                    info.external_attr = (p.stat().st_mode & 0o777) << 16
                    z.writestr(info, p.read_bytes())

    page = Path(sid, "SKILL.md").read_bytes()
    (assets / f"{repo}.md").write_bytes(page)
    meta = {"id": sid, "version": version, "tag": f"v{version}", "filename": f"{repo}.md",
            "sha256": hashlib.sha256(page).hexdigest()}
    (assets / "skill.json").write_text(json.dumps(meta) + "\n")

    lines = Path(".github/RELEASE-NOTES.md").read_text().splitlines()
    head = [i for i, l in enumerate(lines) if l.startswith("# ") and l.endswith(f" {version}")]
    if not head:
        print(f".github/RELEASE-NOTES.md has no section for {version}"); return 1
    end = next((i for i in range(head[0] + 1, len(lines)) if lines[i].startswith("# ")), len(lines))
    (out / "title.txt").write_text(lines[head[0]][2:] + "\n")
    (out / "notes.md").write_text("\n".join(lines[head[0] + 1:end]).strip() + "\n")
    print(f"{sid} {version}: " + ", ".join(sorted(p.name for p in assets.iterdir())))
    return 0


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:3]))
