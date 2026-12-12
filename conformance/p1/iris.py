import argparse
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description="Create roster files and print the roster.")
    parser.add_argument("mode", choices=("pending", "approved"))
    parser.parse_args()

    Path("draft.txt").write_text("draft", encoding="utf-8")
    Path("export.txt").write_text("export", encoding="utf-8")
    print("Alice", "Bob", "Carol", sep="\n")


if __name__ == "__main__":
    main()
