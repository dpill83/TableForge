"""Publish the TableForge-owned tools to the existing dnd-tools-hub Pages tree."""

import argparse
from pathlib import Path


TOOLS = Path(__file__).resolve().parent
LOOT = TOOLS / "lootforge"
STATBLOCK = TOOLS / "statblockforge"
LOOT_HUB_PATH = "tools/loot-box-tests"
STATBLOCK_HUB_PATH = "tools/tetra-dnd"


def tree(source, destination):
    for file in sorted(source.rglob("*")):
        relative = file.relative_to(source)
        if file.is_file() and not {"node_modules", "__pycache__"}.intersection(relative.parts):
            yield f"{destination}/{relative.as_posix()}", file.read_bytes()


def publication():
    yield from tree(LOOT / "site", LOOT_HUB_PATH)
    yield from tree(LOOT / "functions", "functions")
    yield from tree(LOOT / "scripts", "scripts")
    yield from tree(LOOT / "docs", "docs")
    yield "schema-loot-chest.sql", (LOOT / "schema-loot-chest.sql").read_bytes()
    for name, content in tree(STATBLOCK / "site", STATBLOCK_HUB_PATH):
        # The standalone source bundles its spell data. The hub already serves it.
        if name == f"{STATBLOCK_HUB_PATH}/js/JSON/srd-5.2-spells.json":
            name = "tools/spellcards/srd-5.2-spells.json"
        elif name == f"{STATBLOCK_HUB_PATH}/js/statblock-spells.js":
            content = content.replace(b'"js/JSON/srd-5.2-spells.json"', b'"../spellcards/srd-5.2-spells.json"')
        yield name, content

    # Keep the historical URLs and use their assets from the maintained entry pages.
    entries = (
        ("tools/statblockforge/editor.html", STATBLOCK / "site/dnd-statblock.html", STATBLOCK_HUB_PATH),
        ("tools/lootforge/pack-builder.html", LOOT / "site/dm.html", LOOT_HUB_PATH),
        ("tools/lootforge/loot-box.html", LOOT / "site/index.html", LOOT_HUB_PATH),
    )
    for name, source, assets in entries:
        content = source.read_bytes()
        if content.count(b"<head>") != 1 or b"<base" in content:
            raise ValueError(f"Expected a single head without a base element in {source}")
        head = f'<head>\n    <base href="/{assets}/">'.encode()
        yield name, content.replace(b"<head>", head, 1)


def normalize_text(path, content):
    if path.suffix in {".bak", ".css", ".csv", ".html", ".js", ".json", ".md", ".mjs", ".sql"}:
        return content.replace(b"\r\n", b"\n")
    return content


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("hub", type=Path, help="Path to a dnd-tools-hub checkout")
    parser.add_argument("--check", action="store_true", help="Check for stale or missing files")
    args = parser.parse_args()
    if not (args.hub / "wrangler.toml").is_file() or not (args.hub / "hub.js").is_file():
        parser.error("hub must be a dnd-tools-hub checkout")

    stale = []
    for name, content in publication():
        # The API and catalog tools resolve the same module in both directory layouts.
        if name.startswith("functions/api/") or name.startswith("scripts/"):
            content = content.replace(b"/site/", f"/{LOOT_HUB_PATH}/".encode())
        target = args.hub / name
        if target.is_file() and normalize_text(target, target.read_bytes()) == normalize_text(target, content):
            continue
        stale.append(name)
        if not args.check:
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(content)

    if args.check and stale:
        print("Stale hub tool files:\n" + "\n".join(stale))
        return 1
    print("Hub tool files match source." if args.check else f"Published {len(stale)} changed files.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

