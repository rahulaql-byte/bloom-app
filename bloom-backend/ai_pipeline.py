"""
ai_pipeline.py — Two-stage Replicate pipeline.

Stage 1: emotion text → haiku    (meta/meta-llama-3-70b-instruct)
Stage 2: haiku → flower image    (black-forest-labs/flux-dev)

Prompts are preserved word-for-word from the build brief. Do not edit.
"""

import replicate

# ── Stage 1 prompt ───────────────────────────────────────────────────────────
# Do not alter this wording. Tested against real output.
_HAIKU_PROMPT = '''\
You are a contemplative poet. A person has shared how they're feeling:

"{emotion_text}"

Write a haiku (5-7-5 syllable structure) that captures the essence of this feeling. The haiku should be:
- Subtle, not obvious
- Evocative, not explanatory
- Sensory, grounded in image
- Tender, not dramatic
- Japanese aesthetic (nature imagery, seasonal reference)

The haiku will be used to generate a flower image, so let the emotion emerge through natural metaphor.

Respond with ONLY the haiku, three lines, no preamble, no quotation marks, no title.'''

# ── Stage 2 prompt ───────────────────────────────────────────────────────────
# Do not alter this wording. Tested against real output.
_FLOWER_PROMPT = '''\
Translucent frosted glass and silk, soft gradient pastels, but in Japanese style, minimal, in fog, soft Fujifilm Pro 400H film grain, extreme soft focus with blurred edges, diffused natural lighting, minimal contemplative composition, ethereal dreamlike quality.

dEPICT AN EMOTION based on this haiku:
{haiku}

TECHNICAL: Professional flat gradient filled render, scattering, rim lighting, depth of field blur, smooth color transitions.

COMPOSITION: Single flower with delicate stem, vertical orientation, pure gradient background (no ground, no leaves, no additional elements), centered subject, breathing space around flower.

FORBIDDEN: Sharp focus, photorealistic details, multiple flowers, leaves, ground plane, busy backgrounds, harsh lighting. Let a flower form emerge that embodies this feeling. The flower's shape, petal arrangement, and presence should naturally express this emotional quality.'''


def generate_haiku(emotion_text: str) -> str:
    """Call LLaMA 3 70B via Replicate; return a 3-line haiku string."""
    prompt = _HAIKU_PROMPT.format(emotion_text=emotion_text)

    output = replicate.run(
        "meta/meta-llama-3-70b-instruct",
        input={
            "prompt": prompt,
            "temperature": 0.7,
            "max_tokens": 80,
            "top_p": 0.9,
        },
    )
    # output is an iterator of string tokens
    haiku = "".join(output).strip()
    if not haiku:
        raise RuntimeError("LLaMA returned an empty response")
    return haiku


def generate_flower_image(haiku: str) -> str:
    """Call FLUX.1-dev via Replicate; return the webp image URL."""
    prompt = _FLOWER_PROMPT.format(haiku=haiku)

    output = replicate.run(
        "black-forest-labs/flux-dev",
        input={
            "prompt": prompt,
            "aspect_ratio": "2:3",
            "num_outputs": 1,
            "output_format": "webp",
            "output_quality": 90,
        },
    )
    # output is a list of FileOutput objects; str() yields the URL
    if not output:
        raise RuntimeError("FLUX returned no output")
    return str(output[0])
