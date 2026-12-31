"""Two things the model can be asked after a run has convicted a solution.

Both are asked for explicitly, by a person, one button each, and both cost exactly one
model call - so both are built here and nowhere else, with the prompt in one place:

  * a **hint**: a few sentences on the assumption the code made and where to look. No
    code. It cannot be checked, so it is shown as an opinion, not as a finding.
  * a **fix**: a corrected program, which is *never* shown until the harness has run it
    against the same suite and cleared it. A fix that fails is retried once with the
    failure fed back, and then refused with the reason. Unverified code is not shown.

Nothing here decides anything: the verification is `engine.run_check`, the same one a
submitted solution goes through, and `judgekit/submission.py` reads the code the same
way it reads a paste.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

HINT_RULES = (
    "Write at most four sentences. Say which assumption in the code this input breaks and "
    "what to look at; do not write code, do not restate the problem, do not praise or "
    "apologise. Plain text, no markdown."
)

FIX_RULES = (
    "Return the whole corrected file, as one fenced code block and nothing else. Keep the "
    "same language and the same shape as the submission (a class with the same method and "
    "signature, or the same program), so it can be run the way this one was. Standard "
    "library only. It has to be correct for every valid input, not only this one."
)


@dataclass
class Failure:
    """What one convicted run established, as the prompt needs it."""

    problem: str
    statement: str
    language: str
    code: str
    counterexample: str
    expected: str
    got: str
    kind: str = ""
    tests_run: int = 0

    def block(self):
        return "\n".join([
            "PROBLEM: %s" % self.problem,
            "",
            "STATEMENT",
            self.statement.strip()[:4000],
            "",
            "THE SMALLEST INPUT THAT BREAKS THE SUBMISSION",
            self.counterexample.strip(),
            "",
            "EXPECTED: %s" % self.expected.strip(),
            "GOT     : %s" % self.got.strip(),
            "",
            "THE SUBMISSION (%s)" % self.language,
            "```",
            self.code.rstrip(),
            "```",
        ])


def hint_prompt(failure):
    return "\n".join([
        "A stress test found an input on which this submission is wrong. Explain the bug "
        "to the person who wrote it.",
        "",
        failure.block(),
        "",
        "RULES",
        HINT_RULES,
    ])


def fix_prompt(failure, previous=None):
    parts = [
        "This submission is wrong on at least one valid input. Write a corrected version.",
        "",
        failure.block(),
    ]
    if previous is not None:
        parts += [
            "",
            "YOUR PREVIOUS ATTEMPT WAS REJECTED",
            previous.strip()[:2000],
            "",
            "Fix the cause. Return the whole file again, not a diff.",
        ]
    parts += ["", "RULES", FIX_RULES]
    return "\n".join(parts)


# ------------------------------------------------------------------- the reply
FENCE = re.compile(r"```([A-Za-z0-9_+-]*)[ \t]*\n(.*?)```", re.S)


def extract_code(text, language="c++"):
    """The program in a model's reply, or "" when the reply holds no code block.

    One fenced block is the contract. Several: the longest, because a model that
    explains itself first tends to fence the explanation too. None: the reply is not a
    program and is refused rather than run.
    """
    blocks = [(lang, body) for lang, body in FENCE.findall(text or "")]
    if not blocks:
        return ""
    wanted = [body for lang, body in blocks
              if _matches(lang, language)]
    body = max(wanted or [body for _, body in blocks], key=len)
    return body.strip("\n") + "\n" if body.strip() else ""


def _matches(fence_language, language):
    fence_language = (fence_language or "").lower()
    if not fence_language:
        return False
    if language.startswith("c"):
        return fence_language in ("cpp", "c++", "cc", "cxx", "c")
    return fence_language in ("py", "python", "python3")


def suffix_for(language):
    return ".py" if language == "python" else ".cpp"
