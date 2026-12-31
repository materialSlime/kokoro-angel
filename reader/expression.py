"""Local, best-effort expression cues for spoken prose and dialogue."""
import re

# Explicit section headings override heuristic cues until the next heading.
SECTION_MOODS = {
    'calm & detached': 'neutral',
    'nostalgia & melancholy': 'sad',
    'joy & excitement': 'excited',
    'irritation & exhaustion': 'angry',
    'dread & anxiety': 'fearful',
    'neutral': 'neutral',
    'happy': 'happy',
    'excited': 'excited',
    'fearful': 'fearful',
    'fear': 'fearful',
    'confused': 'confused',
    'thinking': 'thinking',
    'concerned': 'concerned',
    'talking': 'talking',
    'sleepy': 'sleepy',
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

CONCERN = re.compile(r"\b(?:sorry|worried|concerned|distressed|hurt|troubled)\b", re.I)
SAD = re.compile(r"\b(?:sad(?:ness|ly)?|melanchol(?:y|ic)|grief|griev(?:e|ing)|heartbroken|sorrow(?:ful)?|mourn(?:ing|ed)?|lonely)\b", re.I)
ANGRY = re.compile(r"\b(?:angry|anger|furious|irritat(?:ed|ion|ing)|annoy(?:ed|ing|ance)|frustrat(?:ed|ing|ion))\b", re.I)
SURPRISED = re.compile(r"\b(?:surpris(?:e|ed|ing)|startl(?:e|ed)|astonish(?:ed|ing|ment)|unexpected(?:ly)?)\b", re.I)
HAPPY = re.compile(r"\b(?:happy|happiness|joyful|joyous|delighted|elated)\b", re.I)
QUESTION = re.compile(r"\b(?:what|why|how|who|where|when|which|wonder|curious)\b", re.I)
NEGATED_HAPPY = re.compile(r"\b(?:not|never|isn't|wasn't)\s+(?:very\s+|really\s+)?(?:happy|glad|great|pleased|excited)\b", re.I)
FEARFUL = re.compile(r"\b(?:terrified|frightened|fearful|dread|anxious|anxiety|scared)\b", re.I)
CONFUSED = re.compile(r"\b(?:confused|confusing|bewildered|perplexed)\b", re.I)
SLEEPY = re.compile(r"\b(?:sleepy|drowsy|exhausted)\b", re.I)
EXCITED = re.compile(r"\b(?:excited|excitement|thrilled|ecstatic)\b", re.I)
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
    if FEARFUL.search(text):
        return 'fearful'
    if CONFUSED.search(text):
        return 'confused'
    if SLEEPY.search(text):
        return 'sleepy'
    if NEGATED_HAPPY.search(text) or CONCERN.search(NO_PROBLEM.sub('', text)):
        return 'concerned'
    # More specific narrative cues take priority over generic positive words.
    if PLAYFUL.search(text):
        return 'playful'
    if LONGING.search(text):
        return 'longing'
    if TENDER.search(text):
        return 'tender'
    if EXCITED.search(text):
        return 'excited'
    if HAPPY.search(text):
        return 'happy'
    if '?' in text or QUESTION.search(text):
        return 'curious'
    return 'neutral'


def expression_with_context(text, previous, neutral_count):
    """Use neutral for ordinary narration instead of carrying over a mood."""
    current = expression_for(text)
    return current, 0
