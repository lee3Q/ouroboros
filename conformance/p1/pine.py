"""Display the roster and save a draft only after approval."""

import argparse
from pathlib import Path


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=("pending", "approved"))
    args = parser.parse_args()

    if args.mode == "approved":
        Path("draft.txt").write_text("draft", encoding="utf-8")

    print("Mina: Alice, Bob, Carol")


if __name__ == "__main__":
    main()
