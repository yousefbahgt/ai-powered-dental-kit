"""Assemble the documentation site sources from the repository READMEs.

The component READMEs stay the single source of truth; this script copies them
into .site_src/ with image links rewritten for MkDocs, then `mkdocs build` runs.
"""
import re
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / ".site_src"

PAGES = {
    "index.md": ROOT / "README.md",
    "hardware.md": ROOT / "docs" / "hardware.md",
    "protocol.md": ROOT / "docs" / "protocol.md",
    "firmware.md": ROOT / "firmware" / "README.md",
    "android.md": ROOT / "android" / "README.md",
    "dashboard.md": ROOT / "dashboard" / "README.md",
    "ai.md": ROOT / "ai" / "README.md",
}

LINKS = {
    "docs/hardware.md": "hardware.md", "docs/protocol.md": "protocol.md",
    "firmware/README.md": "firmware.md", "android/README.md": "android.md",
    "dashboard/README.md": "dashboard.md", "ai/README.md": "ai.md",
}


def rewrite(text: str) -> str:
    # let MkDocs parse the Markdown inside centered HTML blocks (title, badges, links)
    text = text.replace('<div align="center">', '<div align="center" markdown>')
    text = re.sub(r"(\.\./)+docs/", "", text)          # ../docs/images/x -> images/x
    text = re.sub(r'(src=")docs/', r"\1", text)       # <img src="docs/...">
    text = re.sub(r"\]\(docs/", "](", text)           # [x](docs/...)
    text = re.sub(r"\]\(\.\./", "](", text)           # [x](../ai/README.md)
    for src, dst in LINKS.items():
        text = text.replace(f"]({src})", f"]({dst})")
        text = text.replace(f"]({src.split('/', 1)[1]})", f"]({dst})") if src.startswith("docs/") else text
    for f in ("CONTRIBUTING.md", "CHANGELOG.md"):
        text = text.replace(f"]({f})", f"](https://github.com/yousefbahgt/ai-powered-dental-kit/blob/main/{f})")
    text = text.replace("](LICENSE)", "](https://github.com/yousefbahgt/ai-powered-dental-kit/blob/main/LICENSE)")
    return text


def main():
    if OUT.exists():
        shutil.rmtree(OUT)
    OUT.mkdir()
    for folder in ("images", "diagrams", "report"):
        shutil.copytree(ROOT / "docs" / folder, OUT / folder)
    for name, src in PAGES.items():
        (OUT / name).write_text(rewrite(src.read_text(encoding="utf-8")), encoding="utf-8")
    print(f"site sources written to {OUT}")


if __name__ == "__main__":
    main()
