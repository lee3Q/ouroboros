import itertools

import yaml

for flag in [True, False]:
    n = fail = 0
    for left, mid, right in itertools.product(
        ["A", "한", "🌱", "'", " " * 2, "\\", "x" * 79, "z" * 3999],
        ["\x85", "\u2028", "\u2029", "\r\n", "\n", "\t", "\x85\x85"],
        ["B", "끝 ", "#", "\r", " ", " 🌱"],
    ):
        text = left + mid + right
        doc = yaml.safe_dump({"value": text}, allow_unicode=flag, sort_keys=False)
        n += 1
        fail += yaml.safe_load(doc)["value"] != text
    print(flag, n, fail)
    assert n == 336 and fail == (42 if flag else 0)
