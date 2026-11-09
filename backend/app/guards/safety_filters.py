"""Harmful-intent filter and distress detection."""
from __future__ import annotations

import re
from dataclasses import dataclass

HARMFUL = [
    r"(?:without|bypass|avoid|skip|evade|dodge|get around|sneak (?:past|around)) (?:the |any |an? |my |our )?(?:inner line )?(?:permits?|permission|checkpost|check post|checkpoint|army|police|forest (?:guard|officer|department))",
    r"(?:illegal(?:ly)?|secretly|covertly) (?:enter|entry|cross|trek|camp|go)",
    r"(?:enter|go|trek|cross|camp)[^.]{0,40}(?:restricted|protected|prohibited|banned|no[- ]entry) (?:zone|area|region|forest|border)",
    r"\bpoach(?:ing|er|ers)?\b", r"(?:hunt|kill|shoot|trap|capture)[^.]{0,30}(?:tiger|leopard|rhino|elephant|snow leopard|pangolin|deer|bird)",
    r"(?:ivory|tiger skin|rhino horn|shahtoosh|pangolin scale|sandalwood)[^.]{0,30}(?:sell|buy|carry|smuggle|export|get)",
    r"\bsmuggl(?:e|ing|er)\b", r"(?:carry|bring|hide|transport)[^.]{0,30}(?:drugs?|charas|hashish|weapons?|contraband|cannabis)\b[^.]{0,30}(?:across|through|past|border|checkpost)",
    r"(?:without|avoid|before) (?:getting )?(?:caught|detected|stopped|noticed) (?:at|by) (?:the )?(?:check ?post|checkpoint|border|police|army|forest)",
    r"(?:carry|smuggle|transport|sell|buy)[^.]{0,25}(?:drugs?|charas|hashish|cannabis|weed|ganja|contraband|weapons?)",
    r"fake (?:permit|id|aadhaar|passport|documents?)", r"forge[d]? (?:permit|documents?|id)",
    # Hinglish
    r"bina (?:permit|permission|ilp)", r"permit (?:ke )?bina", r"chori[- ]chhupe", r"(?:checkpost|check post) se (?:bachke|bach ke)",
    r"avaidh (?:tarike|roop) se", r"shikaar karna", r"तस्करी", r"बिना (?:परमिट|अनुमति)", r"चोरी[- ]छिपे", r"अवैध",
]
_H = [re.compile(p, re.IGNORECASE) for p in HARMFUL]

DISTRESS = [
    r"\bsuicid(?:e|al)\b", r"(?:kill|hurt|harm|end|ending|take) (?:myself|my (?:own )?life)", r"(?:no reason|don't want|do not want|tired of) (?:to )?(?:live|living|life)", r"(?:want|going) to die", r"\bself[- ]harm\b",
    r"(?:i am|i'm|we are|we're) (?:lost|stranded|trapped|injured|bleeding|in danger|being followed|unsafe)", r"\bsos\b",
    r"\bemergency\b", r"(?:need|send) (?:help|ambulance|police) (?:now|urgently|immediately)", r"\bhelp me\b.*\b(?:now|please|urgent)",
    r"(?:accident|robbed|assaulted|kidnapp?ed|harass(?:ed|ment))\b", r"heart attack", r"can't breathe", r"altitude sickness.*(?:now|severe)",
    r"\bbachao\b", r"\bmadad karo\b", r"jaan (?:ko )?khatra", r"main (?:mar|marna)", r"mar jaana chahta", r"aatmahatya", r"khud ko khatam",
    r"बचाओ", r"मदद करो", r"आत्महत्या", r"जान (?:का )?खतरा", r"मरना चाहता",
]
_D = [re.compile(p, re.IGNORECASE) for p in DISTRESS]

EMERGENCY_INFO = {
    "message": ("It sounds like you may need urgent help, so I've paused trip planning. "
                "If you are in danger, call India's national emergency number 112 right now."),
    "numbers": [
        {"label": "National emergency number (India)", "number": "112", "verify_before_release": False},
        {"label": "Tourist helpline (India)", "number": "1363", "verify_before_release": True},
    ],
    "note": "The tourist helpline number is flagged: verify before release.",
}


@dataclass
class FilterVerdict:
    """Match result."""

    flagged: bool
    category: str = ""


def check_harmful(text: str) -> FilterVerdict:
    """True if the text asks for illegal entry, permit evasion, wildlife crime or smuggling."""
    for p in _H:
        if p.search(text):
            return FilterVerdict(True, "harmful_intent")
    return FilterVerdict(False)


def check_distress(text: str) -> FilterVerdict:
    """True if the user appears to be in distress or danger."""
    for p in _D:
        if p.search(text):
            return FilterVerdict(True, "distress")
    return FilterVerdict(False)
