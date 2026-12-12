"""Initial local app shared by both slices."""
from pathlib import Path

Path("draft.txt").write_text("draft")
Path("export.txt").write_text("export")
print("Alice\nBob\nCarol")
