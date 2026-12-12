"""Input-only state machine. No product imports or quote-based grouping."""

from dataclasses import dataclass
from random import Random

C = "constraints"
T = "acceptance_criteria"
BOTH = (C, T)
Q = ("Rows?", "Pages?", "내보내기?", "Export?", "文字列？")
A, B = "10 rows", "25 rows"
NEL = "a\x85b"


@dataclass(frozen=True)
class Reply:
    q: int
    answer: str
    sections: tuple[str, ...] = BOTH


def key(q, section):
    return f"{section}.q{q}"


def oracle(trace):
    # Each turn creates one event. A slot points to its last decision.
    current = {}
    history = []
    for turn, reply in enumerate(trace, 1):
        decisions = {}
        for section in reply.sections:
            slot = (section, key(reply.q, section) + ".requester")
            prior = current.get(slot)
            revision = 1
            if prior:
                prior["status"] = "weak"
                revision += prior["revision"]
            current[slot] = decisions[slot] = {
                "revision": revision,
                "round_number": turn,
                "status": "confirmed",
            }
        history.append((Q[reply.q], reply.answer, decisions))
    return history


def rows(*answers):
    return tuple(Reply(0, a) for a in answers)


CASES = {
    "control": rows(A, B),
    "duplicate": rows(A, A),
    "return": rows(A, B, A),
    "other": (Reply(0, A), Reply(1, A)),
    "partial": (Reply(0, A), Reply(0, B, (C,)), Reply(0, A, (T,))),
    "reverse": (Reply(1, A, (T,)), Reply(0, B, (C,))),
    "withdraw": (Reply(2, "CSV 추가"), Reply(2, "CSV 철회")),
    "restore": (Reply(3, "Include CSV"), Reply(3, "Withdraw CSV"), Reply(3, "Include CSV")),
    "languages": (Reply(2, "CSV"), Reply(3, "CSV"), Reply(2, "CSV 철회")),
    "unicode": tuple(Reply(4, a) for a in ("é", "e\u0301", "한글👩‍💻", "é")),
    "separator": (Reply(0, "a\u2028b", (C,)),),
    "space": (Reply(0, "a b", (C,)),),
    "nel": (Reply(0, NEL, (C,)),),
}


def generate(seed=412, count=24):
    rng = Random(seed)
    for _ in range(count):
        yield tuple(
            Reply(
                rng.randrange(len(Q)),
                rng.choice((A, B, A, "철회", "é", "e\u0301", NEL)),
                rng.choice(((C,), (T,), BOTH)),
            )
            for _ in range(rng.randint(3, 7))
        )
