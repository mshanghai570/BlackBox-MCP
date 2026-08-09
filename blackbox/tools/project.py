"""project_scan — inventory a local project and record its metadata."""

import json
from pathlib import Path

from blackbox import mcp
from blackbox.core.storage import get_store

IGNORED_DIRS = {
    ".git", ".hg", ".svn", ".venv", "venv", "env", ".env",
    "node_modules", "__pycache__", ".pytest_cache", ".mypy_cache",
    ".ruff_cache", ".tox", ".eggs", "dist", "build", ".build",
    ".xcodebuildmcp", ".idea", ".vscode",
}

IGNORED_FILES = {".DS_Store"}

LANG_EXT = {
    ".py": "Python", ".pyi": "Python",
    ".js": "JavaScript", ".jsx": "JavaScript",
    ".ts": "TypeScript", ".tsx": "TypeScript",
    ".swift": "Swift", ".go": "Go", ".rs": "Rust",
    ".java": "Java", ".kt": "Kotlin", ".rb": "Ruby",
    ".php": "PHP", ".c": "C", ".h": "C", ".m": "Objective-C",
    ".cpp": "C++", ".cc": "C++", ".hpp": "C++", ".cs": "C#",
    ".html": "HTML", ".css": "CSS", ".json": "JSON",
    ".yaml": "YAML", ".yml": "YAML", ".toml": "TOML",
    ".md": "Markdown", ".sh": "Shell", ".zsh": "Shell", ".bash": "Shell",
    ".sql": "SQL", ".proto": "Protobuf", ".lua": "Lua",
}


class _Limiter:
    __slots__ = ("n", "max")

    def __init__(self, max_entries: int) -> None:
        self.n = 0
        self.max = max_entries

    def hit(self) -> bool:
        if self.n >= self.max:
            return False
        self.n += 1
        return True


def _summarize(root: Path, depth: int) -> dict:
    files = 0
    dirs = 0
    languages: dict[str, int] = {}
    tree: list[dict] = []
    limiter = _Limiter(200)

    def walk(path: Path, level: int) -> None:
        nonlocal files, dirs
        try:
            entries = sorted(
                path.iterdir(), key=lambda p: (p.is_file(), p.name.lower())
            )
        except OSError:
            return
        for entry in entries:
            name = entry.name
            if entry.is_dir():
                if level >= depth or name in IGNORED_DIRS:
                    continue
                dirs += 1
                node = {"name": name, "type": "dir", "children": []}
                walk(entry, level + 1)
                if limiter.hit():
                    tree.append(node)
            else:
                if name in IGNORED_FILES:
                    continue
                files += 1
                lang = LANG_EXT.get(entry.suffix.lower(), "Other")
                languages[lang] = languages.get(lang, 0) + 1
                if limiter.hit():
                    tree.append({"name": name, "type": "file"})

    walk(root, 0)
    return {
        "path": str(root),
        "file_count": files,
        "dir_count": dirs,
        "languages": dict(sorted(languages.items(), key=lambda item: -item[1])),
        "tree": tree,
    }


@mcp.tool()
def project_scan(path: str, depth: int = 4, save: bool = True) -> str:
    """Scan a local project directory and record its structure for later reuse.

    Args:
        path: Absolute or relative path to the project directory.
        depth: Maximum directory nesting included in the tree (default 4).
        save: Persist the summary to local storage (default True).

    Returns:
        A JSON summary of the project.
    """
    root = Path(path).expanduser().resolve()
    if not root.is_dir():
        return json.dumps({"error": f"Not a directory: {root}"})

    summary = _summarize(root, depth)
    if save:
        get_store("projects").set(str(root), summary)
    return json.dumps(summary, indent=2)
