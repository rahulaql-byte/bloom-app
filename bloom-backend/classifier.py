"""
classifier.py — local keyword emotion classifier (no extra API call).
Scores emotion_text + haiku against 8 categories; defaults to 'contentment'.
"""

EMOTION_KEYWORDS: dict[str, list[str]] = {
    "joy": [
        "joy", "joyful", "happy", "happiness", "delight", "elated", "glad",
        "pleased", "cheerful", "bright", "warm", "sunshine", "smile", "laugh",
        "glee", "bliss", "radiant", "morning", "spring", "celebrate", "light",
    ],
    "sadness": [
        "sad", "sadness", "grief", "sorrow", "tears", "weep", "cry", "loss",
        "miss", "mourning", "melancholy", "heartbreak", "pain", "hurt", "empty",
        "hollow", "alone", "dark", "heavy", "broken", "ache", "longing",
    ],
    "tenderness": [
        "tender", "gentle", "soft", "love", "loving", "affection", "care",
        "warmth", "cherish", "dear", "sweet", "delicate", "nurture",
        "compassion", "kindness", "embrace", "held",
    ],
    "loneliness": [
        "lonely", "loneliness", "alone", "isolated", "solitude", "apart",
        "disconnected", "forgotten", "invisible", "distant", "withdrawn",
        "quiet", "silence", "nobody", "empty room",
    ],
    "fear": [
        "fear", "afraid", "scared", "terrified", "dread", "terror", "panic",
        "nervous", "worry", "threat", "danger", "uncertain", "vulnerable",
        "uneasy", "shaking", "tremble",
    ],
    "anger": [
        "angry", "anger", "rage", "furious", "frustrated", "irritated",
        "resentment", "bitter", "hostile", "mad", "outrage", "betrayed",
        "injustice", "boiling", "seething",
    ],
    "contentment": [
        "content", "contentment", "peace", "peaceful", "serene", "calm",
        "still", "quiet", "satisfied", "grateful", "thankful", "enough",
        "whole", "complete", "settled", "steady", "okay",
    ],
    "anxiety": [
        "anxious", "anxiety", "stress", "stressed", "overwhelmed", "pressure",
        "tense", "restless", "worried", "uneasy", "unsettled", "racing",
        "spiral", "what if", "spinning",
    ],
}


def classify_emotion(text: str) -> str:
    """Return the emotion category with the most keyword hits, or 'contentment'."""
    text_lower = text.lower()
    scores: dict[str, int] = {e: 0 for e in EMOTION_KEYWORDS}

    for emotion, keywords in EMOTION_KEYWORDS.items():
        for keyword in keywords:
            if keyword in text_lower:
                scores[emotion] += 1

    best = max(scores, key=scores.get)  # type: ignore[arg-type]
    return best if scores[best] > 0 else "contentment"
