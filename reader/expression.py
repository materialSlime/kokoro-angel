"""Local, best-effort expression cues for spoken prose and dialogue."""
import re

# Explicit section headings override heuristic cues until the next heading.
SECTION_MOODS = {
    'calm & detached': 'neutral',
    'nostalgia & melancholy': 'sad',
    'joy & excitement': 'happy',
    'irritation & exhaustion': 'angry',
    'dread & anxiety': 'concerned',
    'sad': 'sad',
    'sadness': 'sad',
    'surprise': 'surprised',
    'surprised': 'surprised',
    'anger': 'angry',
    'angry': 'angry',
}
SECTION_HEADING = re.compile(r'^\s*\[([^\[\]\n]+)\]\s*$', re.I)


def section_mood(line):
    match = SECTION_HEADING.fullmatch(line)
    if not match:
        return None
    return SECTION_MOODS.get(' '.join(match.group(1).lower().split()))

CONCERN = re.compile(r"\b(?:sorry|sad|worried|concern(?:ed|ing)?|problem|issue|error|errors|failed|failure|broken|unfortunately|unavailable|unable|trouble|difficult|hurt|frustrat(?:ed|ing)|cannot|can't|couldn't|won't)\b", re.I)
SAD = re.compile(r"\b(?:sad(?:ness|ly)?|melanchol(?:y|ic)|grief|griev(?:e|ing)|heartbroken|sorrow(?:ful)?|mourn(?:ing|ed)?|lonely)\b", re.I)
ANGRY = re.compile(r"\b(?:angry|anger|furious|irritat(?:ed|ion|ing)|annoy(?:ed|ing|ance)|frustrat(?:ed|ing|ion))\b", re.I)
SURPRISED = re.compile(r"\b(?:surpris(?:e|ed|ing)|startl(?:e|ed)|astonish(?:ed|ing|ment)|unexpected(?:ly)?)\b", re.I)
HAPPY = re.compile(r"\b(?:glad|happy|wonderful|great|excellent|lovely|fantastic|congratulations|thank(?:s|\s+you)?|welcome|pleased|excited|beautiful|delighted|enjoy|appreciate)\b", re.I)
QUESTION = re.compile(r"\b(?:what|why|how|who|where|when|which|wonder|curious)\b", re.I)
NEGATED_HAPPY = re.compile(r"\b(?:not|never|isn't|wasn't)\s+(?:very\s+|really\s+)?(?:happy|glad|great|pleased|excited)\b", re.I)
NO_PROBLEM = re.compile(r"\b(?:no|zero|without)\s+(?:errors?|issues?|problems?)\b", re.I)
TENDER = re.compile(r"\b(?:tender(?:ly|ness)?|affection(?:ate|ately)?|cuddle[ds]?|embrac(?:e[ds]?|ing)|kiss(?:es|ed|ing)?|lov(?:e|ed|ing|ingly)|cherish(?:ed|es)?|held (?:her|him|them|me) close|soft(?:ly)?|gentl(?:e|y)|warmth|comfort(?:ed|ing)?|reassur(?:e[ds]?|ing))\b", re.I)
PLAYFUL = re.compile(r"\b(?:teas(?:e[ds]?|ing|ingly)|playful(?:ly)?|mischievous(?:ly)?|flirt(?:s|ed|ing|atious)?|grin(?:s|ned|ning)?|smirk(?:s|ed|ing)?|wink(?:s|ed|ing)?|laugh(?:s|ed|ing)?|chuckl(?:e[ds]?|ing)|gigg(?:le[ds]?|ling)|jok(?:e[ds]?|ing))\b", re.I)
LONGING = re.compile(r"\b(?:desir(?:e[ds]?|ing)|yearn(?:s|ed|ing)?|long(?:ed|ing) for|crav(?:e[ds]?|ing)|passion(?:ate|ately)?|intimat(?:e|ely|acy)|shiver(?:s|ed|ing)?|trembl(?:e[ds]?|ing)|breathless|whisper(?:s|ed|ing)?|caress(?:es|ed|ing)?|lingering touch|racing heart|drew (?:her|him|them|me) closer)\b", re.I)


def expression_for(text):
    if ANGRY.search(text):
        return 'angry'
    if SAD.search(text):
        return 'sad'
    if SURPRISED.search(text):
        return 'surprised'
    if NEGATED_HAPPY.search(text) or CONCERN.search(NO_PROBLEM.sub('', text)):
        return 'concerned'
    # More specific narrative cues take priority over generic positive words.
    if PLAYFUL.search(text):
        return 'playful'
    if LONGING.search(text):
        return 'longing'
    if TENDER.search(text):
        return 'tender'
    if HAPPY.search(text):
        return 'happy'
    if '?' in text or QUESTION.search(text):
        return 'curious'
    return 'neutral'


def expression_with_context(text, previous, neutral_count):
    """Keep the current mood briefly through neutral narration."""
    current = expression_for(text)
    if current == 'neutral' and previous != 'neutral' and neutral_count < 2:
        return previous, neutral_count + 1
    return current, 0
