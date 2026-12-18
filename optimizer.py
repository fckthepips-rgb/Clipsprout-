"""Rule-based caption checks and writing ideas.

This is deliberately not presented as AI and uses no trend or view data.
The checks look only at caption text; the ideas come from the templates below.
"""
import random
import re
import unicodedata

SERVICES = {
    "analysis": {
        "label": "Free Video Analysis",
        "summary": "Checks your caption against 8 writing guidelines and lists what to fix.",
        "needs_topic": False,
    },
    "captions": {
        "label": "Caption Generator",
        "summary": "Caption and description drafts in the tone you pick.",
        "needs_topic": True,
    },
    "hashtags": {
        "label": "Hashtag Recommendations",
        "summary": "Up to 5 relevant hashtags, TikTok's per-post limit.",
        "needs_topic": True,
    },
    "optimization": {
        "label": "Content Optimization",
        "summary": "The full set: caption check, rewrite, hooks, hashtags and filming tips.",
        "needs_topic": True,
    },
}

TONES = {
    "casual": "Casual",
    "funny": "Funny",
    "educational": "Educational",
    "inspirational": "Inspirational",
}

MAX_HASHTAGS = 5

CAPTIONS = {
    "casual": [
        "Trying something with {t} today. Thoughts?",
        "{T}, but keep it simple. Would you try this?",
        "A little {t} moment from today 🌿 Rate it 1 to 10.",
        "{T}: how do you do yours? Tell me below.",
        "Spent some time on {t}. What should I try next?",
    ],
    "funny": [
        "{T}: expectation vs. reality 😅 Which one are you?",
        "Nobody asked, but here is my take on {t}.",
        "POV: {t} humbled you again 😂 Tell me it is not just me.",
        "I said this would be easy. Then came {t}.",
        "Send this to the friend who takes {t} way too seriously 🤣",
    ],
    "educational": [
        "{T} explained quickly. Save this for later.",
        "Things to know about {t}. Which one was new to you?",
        "Stop guessing with {t}. Here is what to check first.",
        "A beginner's guide to {t} 📌 What should part 2 cover?",
        "A common {t} mistake to avoid. Have you made it?",
    ],
    "inspirational": [
        "Start {t} before you feel ready. What is stopping you?",
        "Small steps with {t} still count 💚 Share your progress below.",
        "Your sign to give {t} a try. Save this.",
        "Progress over perfect: {t} edition. Where are you now?",
        "Day one of {t} beats someday. Are you in?",
    ],
}

HOOKS = [
    "Wait for the end of this {t} video",
    "Nobody told me this about {t}",
    "Before you try {t}, watch this",
    "Here is what {t} really looks like",
    "Be honest: are you doing {t} right?",
    "I tried {t} so you can see what happens",
    "The part of {t} people usually skip",
]

DESCRIPTIONS = [
    "{T} from start to finish. Watch to the end, then tell me what you would do differently.",
    "Curious about {t}? This one is for you. Comment your question and I may answer it in the next video.",
    "A quick look at {t}: what worked, what did not, and what I would try next.",
]

VIDEO_TIPS = [
    "Put the most interesting moment in the first 2 to 3 seconds, before any introduction.",
    "Add on-screen text that says what the video is about, for people watching with sound off.",
    "Film vertically (9:16) with light on your subject, not behind it.",
    "Cut pauses and repeated parts. Keep the video only as long as the idea needs.",
    "Reply to early comments. A good question can become your next video.",
    "After a day or two, open your TikTok analytics and see where viewers stop watching.",
]

CATEGORIES = [
    (("food", "cook", "cooking", "recipe", "recipes", "bake", "baking", "coffee", "milk tea",
      "dessert", "snack", "kitchen", "meal", "chicken", "adobo", "ulam"), ("foodtok", "homecooking")),
    (("makeup", "skincare", "hair", "nails", "beauty"), ("beautytok", "beautytips")),
    (("workout", "gym", "fitness", "exercise", "running", "yoga"), ("fitnesstok", "workout")),
    (("game", "games", "gaming", "minecraft", "roblox", "valorant", "mobile legends"), ("gamingtok", "gaming")),
    (("phone", "tech", "laptop", "pc", "coding", "app", "software", "gadget"), ("techtok", "techtips")),
    (("outfit", "ootd", "fashion", "clothes", "thrift", "shoes"), ("fashiontok", "ootd")),
    (("pet", "pets", "dog", "dogs", "cat", "cats", "puppy", "kitten"), ("pettok", "petsoftiktok")),
    (("travel", "trip", "beach", "tour", "hiking"), ("traveltok", "travelideas")),
    (("study", "school", "exam", "student", "math", "science"), ("studytok", "studytips")),
    (("song", "music", "dance", "singing", "guitar", "piano"), ("musictok", "performance")),
    (("business", "selling", "shop", "marketing", "negosyo"), ("smallbusiness", "businesstok")),
    (("art", "drawing", "painting"), ("arttok", "artist")),
    (("diy", "craft", "crafts", "crochet"), ("diytok", "crafttok")),
]

TONE_TAGS = {
    "casual": "dailyvlog",
    "funny": "funnyvideos",
    "educational": "learnontiktok",
    "inspirational": "motivation",
}

FILLER_TAGS = {
    "fyp", "foryou", "foryoupage", "fypage", "fypシ", "viral", "viralvideo", "trending",
    "xyzbca", "parati", "followme", "likeforlike", "fy",
}

STOP_WORDS = {"the", "and", "for", "with", "how", "you", "your", "are", "from", "this", "that", "my", "our"}

HASHTAG = re.compile(r"#([^\s#@.,!?;:()\[\]\"']+)")
MENTION = re.compile(r"@[\w.]+")
HOOK_START = re.compile(
    r"^(how|why|what|pov|watch|wait|stop|this|here|did|do|have|can|who|when|nobody|before|\d)\b|^\d",
    re.IGNORECASE,
)
CALL_TO_ACTION = re.compile(
    r"\b(comment|share|follow|vote|let me know|tell (me|us)|save (this|it|for)|send (this|it)|"
    r"rate (it|this|my)|try (this|it))\b",
    re.IGNORECASE,
)


def split_caption(caption):
    """Return (description without tags and mentions, list of hashtags)."""
    tags = HASHTAG.findall(caption)
    text = MENTION.sub("", HASHTAG.sub("", caption))
    return " ".join(text.split()), tags


def check_caption(caption):
    """Run eight plain writing checks. Not a prediction of views."""
    text, tags = split_caption(caption)
    lower_tags = [tag.lower() for tag in tags]
    filler = sorted({"#" + tag for tag in lower_tags if tag in FILLER_TAGS})
    letters = [ch for ch in text if ch.isalpha() and (ch.isupper() or ch.islower())]
    shouting = len(letters) >= 8 and sum(ch.isupper() for ch in letters) / len(letters) > 0.6

    checks = [
        ("Says what the video is about", len(text.split()) >= 3,
         "Add a short sentence describing the video, not only hashtags."),
        ("Opens with words, not a tag", bool(text) and not caption.lstrip().startswith(("#", "@")),
         "Move hashtags and mentions to the end and lead with a sentence."),
        ("Has a hook", bool(HOOK_START.search(text)) or "?" in text[:100],
         "Open with a question or a reason to keep watching."),
        ("Invites a response", "?" in text or bool(CALL_TO_ACTION.search(text)),
         "Ask viewers a question or give them one simple thing to do."),
        (f"Uses 3 to {MAX_HASHTAGS} hashtags", 3 <= len(tags) <= MAX_HASHTAGS,
         f"You have {len(tags)}. Aim for 3 to {MAX_HASHTAGS}; TikTok allows at most {MAX_HASHTAGS} per post."),
        ("Avoids filler hashtags", not filler,
         f"Replace {', '.join(filler)} with tags that describe the video." if filler else ""),
        ("Short enough to scan", len(text) <= 150,
         "Trim the text before the hashtags to 150 characters or fewer."),
        ("Not written in all capitals", not shouting,
         "Use normal sentence case. Keep capitals for one word at most."),
    ]
    items = [{"label": label, "passed": passed, "fix": "" if passed else fix} for label, passed, fix in checks]
    return {
        "passed": sum(item["passed"] for item in items),
        "total": len(items),
        "items": items,
        "hashtag_count": len(tags),
        "character_count": len(caption),
    }


def slug(value):
    """Turn text into a hashtag body: letters, marks and digits only."""
    return "".join(ch for ch in value.lower() if unicodedata.category(ch)[0] in "LMN")


def hashtag_ideas(topic, tone, caption=""):
    """Return at most MAX_HASHTAGS recommended tags plus a few alternates."""
    words = [slug(word) for word in topic.split()]
    spaced_topic = " " + " ".join(words) + " "
    category_tags = []
    for keywords, tags in CATEGORIES:
        if any(f" {keyword} " in spaced_topic for keyword in keywords):
            category_tags.extend(tags)

    full = slug(topic)
    topic_tags = [full] if 2 <= len(full) <= 30 else []
    word_tags = [word for word in words if len(word) >= 3 and word not in STOP_WORDS]
    own_tags = [tag.lower() for tag in split_caption(caption)[1] if tag.lower() not in FILLER_TAGS]

    ordered = []
    for tag in topic_tags + category_tags[:2] + word_tags + own_tags + category_tags[2:]:
        if tag and tag not in ordered:
            ordered.append(tag)
    if len(ordered) < 3 and TONE_TAGS[tone] not in ordered:
        ordered.append(TONE_TAGS[tone])

    return {
        "recommended": ["#" + tag for tag in ordered[:MAX_HASHTAGS]],
        "alternates": ["#" + tag for tag in ordered[MAX_HASHTAGS:MAX_HASHTAGS + 5]],
    }


def _fill(template, topic):
    return template.format(t=topic, T=topic[:1].upper() + topic[1:])


def caption_ideas(topic, tone, rng):
    return [_fill(t, topic) for t in rng.sample(CAPTIONS[tone], 4)]


def hook_ideas(topic, rng):
    return [_fill(t, topic) for t in rng.sample(HOOKS, 5)]


def description_ideas(topic):
    return [_fill(t, topic) for t in DESCRIPTIONS]


def rewrite_caption(caption, topic, hashtags, fallback):
    """Keep the creator's own words, add a question if needed, fix the tags."""
    text = split_caption(caption)[0]
    if len(text.split()) < 3:
        text = fallback
    if "?" not in text and not CALL_TO_ACTION.search(text):
        if text and text[-1].isalnum():
            text += "."
        text += " What do you think?"
    return (text + " " + " ".join(hashtags)).strip()


def build_sections(service, topic, tone, caption, rng=None):
    """Build the result sections for one service."""
    rng = rng or random.SystemRandom()
    sections = {}

    if service in ("analysis", "optimization") and caption:
        sections["checks"] = check_caption(caption)

    if service == "analysis":
        sections["video_tips"] = rng.sample(VIDEO_TIPS, 3)
    elif service == "captions":
        sections["captions"] = caption_ideas(topic, tone, rng)
        sections["descriptions"] = description_ideas(topic)
    elif service == "hashtags":
        sections["hashtags"] = hashtag_ideas(topic, tone, caption)
    elif service == "optimization":
        tags = hashtag_ideas(topic, tone, caption)
        ideas = caption_ideas(topic, tone, rng)
        sections["rewrite"] = rewrite_caption(caption, topic, tags["recommended"], ideas[0])
        sections["hooks"] = hook_ideas(topic, rng)
        sections["captions"] = ideas
        sections["descriptions"] = description_ideas(topic)
        sections["hashtags"] = tags
        sections["video_tips"] = VIDEO_TIPS
    return sections
