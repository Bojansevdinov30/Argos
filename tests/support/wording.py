"""The words a verdict would use, which ADR-0001 keeps out of everything Argos says.

Argos reports Risk Indicators, never corruption, fraud or violations. The patterns
match each word's stem, so inflected forms (корупциски, измами, fraudulent) count too.
Albanian is included so its catalogue is guarded from the first translated string.
"""

import re

VERDICT_WORDS = re.compile(
    r"\b(?:"
    r"corrupt\w*|fraud\w*|violat\w*"  # English: corruption, fraudulent, violation
    # Macedonian: корупција; измама, превара; прекршок, кршење, повреда (на законот)
    r"|корупц\w*|корумп\w*|измам\w*|превар\w*|прекрш\w*|кршењ\w*|повред\w*"
    r"|korrup\w*|mashtr\w*|shkel\w*"  # Albanian: korrupsion, mashtrim, shkelje
    r")",
    re.IGNORECASE,
)


def verdict_words(text: str) -> list[str]:
    return VERDICT_WORDS.findall(text)
