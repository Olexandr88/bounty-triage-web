"""Generate the Studio build from the tested source so the two cannot drift.

    python scripts/build_deploy.py          # (re)write deploy/bounty_triage_studio.py
    python scripts/build_deploy.py --check  # fail if deploy/ differs from contracts/

The only differences are the runner header and the older SDK's import style.
"""
import pathlib
import sys

SRC = pathlib.Path("contracts/bounty_triage.py")
DST = pathlib.Path("deploy/bounty_triage_studio.py")
STUDIO_HEADER = '# { "Depends": "py-genlayer:1jb45aa8ynh2a9c9xn3b7qqh8sm5q93hwfp7jqmwsfhh8jpz09h6" }'

REPLACEMENTS = [
    ("import genlayer as gl\n", "from genlayer import *\n"),
    ("import json\n", "import json\nimport typing\n"),
    ("gl.Address", "Address"),
    ("gl.u256", "u256"),
    ("@gl.storage.allow", "@allow_storage"),
    ("gl.contract.Contract", "gl.Contract"),
    ("gl.storage.TreeMap", "TreeMap"),
    (
        "def get_report(self, report_id: int) -> dict:",
        "def get_report(self, report_id: int) -> typing.Any:",
    ),
]


def build() -> str:
    lines = SRC.read_text().split("\n")
    if not lines[0].startswith('# { "Depends"'):
        sys.exit("unexpected header in contracts/bounty_triage.py")
    lines[0] = STUDIO_HEADER
    text = "\n".join(lines)
    for old, new in REPLACEMENTS:
        if old not in text:
            sys.exit(f"pattern not found in source: {old!r}")
        text = text.replace(old, new)
    return text


if __name__ == "__main__":
    out = build()
    if "--check" in sys.argv:
        if not DST.exists() or DST.read_text() != out:
            sys.exit("deploy/ is out of sync with contracts/ (run: python scripts/build_deploy.py)")
        print("OK: deploy/ build matches contracts/")
    else:
        DST.parent.mkdir(exist_ok=True)
        DST.write_text(out)
        print(f"wrote {DST}")
