"""FocusEase session flow, English text handling, and guided responses."""
from __future__ import annotations
from dataclasses import dataclass, field
import re
import uuid
from datetime import datetime, timezone
from typing import Any

from fuzzy import infer, degree


# English-language cue extraction.
KEYWORDS = {
    "location": {
        "chest": [r"\bchest\b", r"\bbreast\b"],
        "stomach": [r"\bstomach\b", r"\bbelly\b"],
        "throat": [r"\bthroat\b"],
        "head": [r"\bhead\b"],
        "shoulders": [r"\bshoulder", r"\bneck\b"],
    },
    "quality": {
        "pressure": [r"\bpressur", r"\bsqueez"],
        "tightness": [r"\btight"],
        "heaviness": [r"\bheav", r"\bstone\b", r"\bweight"],
        "restlessness": [r"\brestless", r"\bfidget"],
        "warmth": [r"\bwarm", r"\bheat", r"\bhot\b"],
    },
    "topic": {
        "exam": [r"\bexam"],
        "deadline": [r"\bdeadline", r"\bdue date"],
        "presentation": [r"\bpresentat", r"\bspeech"],
    },
    "aspect": {
        "results": [r"\bresult", r"\bgrade"],
        "time": [r"\btime", r"\bnot enough"],
        "expectations": [r"\bexpect", r"\bjudge"],
        "preparation": [r"\bprepar", r"\bstud"],
    },
}
NONE_RE = re.compile(r"(?<!\w)(?:nothing|no sensation|not sure|nothing distinct)(?!\w)", re.I)

@dataclass(frozen=True)
class Extracted:
    location: str | None = None
    quality: str | None = None
    topic: str | None = None
    aspect: str | None = None
    no_sensation: bool = False
    original: str = ""


def extract(text: str) -> Extracted:
    s = text.strip().lower()
    results = {}
    for group, values in KEYWORDS.items():
        hits = [(match.start(), key)
                for key, patterns in values.items()
                for pattern in patterns if (match := re.search(pattern, s, re.I))]
        hits.sort()
        results[group] = hits[0][1] if hits else None
    negative = bool(NONE_RE.search(s)) and not results["quality"]
    return Extracted(results["location"], results["quality"], results["topic"],
                     results["aspect"], negative, text.strip())

STAGE_GUIDES = [
    {
        "name": "Clearing Space",
        "goal": "Pick one issue for a few minutes.",
        "why": "If many worries stay mixed together, it is hard to notice anything clearly. We first choose one issue.",
        "do": "Choose one issue. Let the other thoughts stay in the background. You do not need to solve anything now.",
        "example": "Example: 'I want to look at my exam stress, not everything else at once.'",
        "expect": "You may still notice other thoughts. That is normal. Just come back to the one issue.",
        "simple": "Pick one issue. You do not need to explain it well.",
    },
    {
        "name": "Felt Sense",
        "goal": "Notice how the whole issue feels.",
        "why": "Focusing is not only about thoughts. Sometimes a body feeling or a general mood helps you notice the issue more clearly.",
        "do": "Think about the issue as a whole. Notice what comes first: a body feeling, a mood, an image, or maybe nothing clear yet.",
        "example": "Example: 'My chest feels tight', 'it feels heavy', or 'I just feel a vague pressure.'",
        "expect": "It is okay if nothing clear appears. 'Not sure yet' is a valid answer.",
        "simple": "What do you notice first when you think about it? Body feeling, mood, image, or nothing clear?",
    },
    {
        "name": "Finding a Word",
        "goal": "Try a short word or phrase.",
        "why": "A short label can help you stay with the feeling without turning it into a long analysis.",
        "do": "Try one short word, phrase, or image that seems close. It does not have to be perfect.",
        "example": "Example: 'tight', 'heavy', 'pressure', 'stuck', or 'like a knot'.",
        "expect": "The first word may be wrong. That is okay. We will check whether it fits.",
        "simple": "What short word seems closest?",
    },
    {
        "name": "Checking the Fit",
        "goal": "See if the word really fits.",
        "why": "Sometimes a word sounds fine in your head but does not match the actual feeling. Checking the fit is important.",
        "do": "Compare the word with the feeling. Does it feel right, partly right, or not right?",
        "example": "Example: 'pressure' may fit better than 'tightness'.",
        "expect": "You do not need a perfect match. 'Mostly' or 'not sure' is useful too.",
        "simple": "Does that word feel right, or not really?",
    },
    {
        "name": "Asking",
        "goal": "See what part of the issue stands out.",
        "why": "When you stay with the feeling gently, one part of the issue may become more clear.",
        "do": "Ask very softly: 'What part of this issue feels most important right now?' Wait a little. Do not force an answer.",
        "example": "Example: 'the time pressure', 'the fear of results', or 'I still do not know'.",
        "expect": "A small detail is enough. No big insight is required.",
        "simple": "What part seems most important right now?",
    },
    {
        "name": "Receiving",
        "goal": "Notice what changed, or what did not.",
        "why": "The point is to notice honestly what happened, not to create a positive result.",
        "do": "Look back at the issue now. Notice whether it feels different, more clear, or about the same.",
        "example": "Example: 'It is a bit lighter', 'I found a better word', or 'it feels the same.'",
        "expect": "No change is a valid outcome. Clearer language is also a useful result.",
        "simple": "What changed, if anything?",
    },
]


def guide_for(stage: int) -> dict[str, str]:
    stage = min(5, max(0, int(stage)))
    return dict(STAGE_GUIDES[stage])



def response_for(step: str, answer: str, value: str, session) -> str:
    if step in ("topic", "topic_other"):
        return "Good. We will stay with this one issue for now."
    if step == "concern":
        return "Okay. We will use that as the starting point."
    if step == "intensity_before":
        return "Thanks. This is just your own starting estimate."
    if step == "clarity_before":
        return "Good. It does not need to be clear yet."
    if step == "space":
        if value == "several":
            return "That is okay. Just let the other worries stay nearby and come back to this one."
        return "Good. You only need to stay with it for a short time."
    if step == "sense":
        if value in ("none", "unsure") or session.sensory_mode == "none":
            return "That is okay. We can continue even if nothing clear appears yet."
        if value == "body":
            return "Good. Let us see whether one place or sensation stands out more."
        if value == "overall":
            return "Good. A general mood also counts."
        return "Good. We can stay with that."
    if step == "location":
        return "Okay. We will use that as a reference point."
    if step in ("alternative", "quality", "handle_text"):
        if not session.handle:
            return "No problem. We do not need a perfect word."
        return f"Okay. We can try the phrase '{session.handle}' and see how well it fits."
    if step == "fit":
        if value == "yes":
            return "Good. Keep that word lightly in mind."
        if value == "mostly":
            return "Good enough. We can keep it as a working description."
        if value in ("partly", "no"):
            return "Useful. That means the wording needs a small correction."
        return "That is okay. We can continue without deciding fully."
    if step in ("fit_bridge", "refine", "fit_again"):
        return "Good. We will keep the new wording simple and move on."
    if step == "aspect":
        return "Okay. Let us stay with that part for a moment."
    if step in ("meaning", "meaning_text"):
        if session.meaning:
            return "Thanks. A small detail like that is enough."
        return "That is fine. Nothing new has to appear."
    if step == "movement":
        return "Good. Any result is okay, including no change."
    if step == "takeaway":
        return "Thanks. Let us finish with the end ratings."
    if step == "intensity_after":
        return "Okay. One last rating now."
    if step == "clarity_after":
        return "Done. Your summary will show what changed and what stayed the same."
    return "Okay. Let us continue."


HELP_RE = re.compile(
    r"^(?:help|help me|explain|i (?:do not|don't|dont) understand|what do i do|can you explain)[?!. ]*$",
    re.IGNORECASE,
)
STOP_RE = re.compile(
    r"^(?:stop|end session|i want to stop|i need to stop|please stop)[?!. ]*$",
    re.IGNORECASE,
)


def detect_control_request(text: str) -> str | None:
    stripped = text.strip()
    if HELP_RE.fullmatch(stripped):
        return "help"
    if STOP_RE.fullmatch(stripped):
        return "stop"
    return None


STAGES = ["Clearing Space", "Felt Sense", "Finding a Word", "Checking the Fit", "Asking", "Receiving"]


def clamp(x: float) -> float:
    return max(0.0, min(1.0, x))


def clean(value: Any) -> str:
    return re.sub(r"[\x00-\x1f]+", " ", str(value if value is not None else "")).strip()[:350]


TOPIC = {
    "exam": "an upcoming exam",
    "deadline": "a deadline",
    "presentation": "a presentation",
    "other": "another personal issue",
}
ASPECTS = {
    "exam": [
        ("My preparation", "preparation"),
        ("The results / grades", "result"),
        ("Not enough time", "time"),
        ("What other people may think", "expectations"),
        ("Something else", "other"),
        ("I still cannot tell", "uncertain"),
    ],
    "deadline": [
        ("Too much to do", "workload"),
        ("Not enough time", "time"),
        ("Unclear requirements", "uncertain"),
        ("The final result", "result"),
        ("Something else", "other"),
        ("I still cannot tell", "uncertain"),
    ],
    "presentation": [
        ("Speaking in front of people", "expectations"),
        ("My performance", "result"),
        ("Being prepared", "preparation"),
        ("Something else", "other"),
        ("I still cannot tell", "uncertain"),
    ],
    "other": [
        ("Uncertainty", "uncertain"),
        ("Expectations", "expectations"),
        ("Time / workload", "time"),
        ("Something else", "other"),
        ("I still cannot tell", "uncertain"),
    ],
}

SENSATIONS = [
    ("Pressure / tight", "tight"),
    ("Heavy", "heavy"),
    ("Restless / shaky", "restless"),
    ("Warm / hot", "warm"),
    ("A different word", "other"),
    ("Nothing clear", "none"),
]
QUALITY_NAMES = {
    "tight": "pressure or tightness",
    "heavy": "heaviness",
    "restless": "restless or shaky",
    "warm": "warmth",
    "busy": "busy or crowded",
    "neutral": "neutral",
}


def opt(text: str, options=None, *, stage: int, kind: str = "choice", guidance: str = "",
        hint: str = "", example: str = "", seconds: int = 0,
        placeholder: str = "Write a short answer…", fuzzy: dict | None = None) -> dict:
    return {
        "text": text,
        "options": [[a, b] for a, b in (options or [])],
        "kind": kind,
        "stage": stage,
        "guidance": guidance,
        "hint": hint,
        "example": example,
        "focus_seconds": seconds,
        "placeholder": placeholder,
        "fuzzy": fuzzy,
    }


@dataclass
class Session:
    id: str = field(default_factory=lambda: uuid.uuid4().hex)
    step: str = "topic"
    topic: str = ""
    topic_tag: str = "other"
    concern: str = ""
    intensity_before: int | None = None
    clarity_before: int | None = None
    intensity_after: int | None = None
    clarity_after: int | None = None
    space: str = ""
    sensory_mode: str = ""
    location: str = ""
    quality: str = ""
    handle: str = ""
    fit: str = ""
    revised: bool = False
    aspect: str = ""
    meaning: str = ""
    movement: str = ""
    takeaway: str = ""
    skipped: list[str] = field(default_factory=list)
    messages: list[dict[str, str]] = field(default_factory=list)
    decision_log: list[dict[str, Any]] = field(default_factory=list)
    completed: bool = False

    def _say(self, role: str, text: str) -> None:
        self.messages.append({"role": role, "text": text,
                              "timestamp_utc": datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
                              "focusing_step": self.step})

    def _information(self) -> int:
        bits = [
            (self.topic, 12), (self.concern, 12), (self.sensory_mode, 10),
            (self.location, 10), (self.quality, 12), (self.handle, 14),
            (self.fit, 10), (self.aspect, 10), (self.meaning, 10),
        ]
        return sum(weight for value, weight in bits if value)

    def _fuzzy(self, stage: str | None = None) -> dict[str, Any]:
        stages = {
            'quality': 'handle', 'fit': 'resonating', 'fit_bridge': 'resonating',
            'refine': 'resonating', 'aspect': 'asking', 'meaning': 'asking',
            'sense': 'sense', 'alternative': 'sense'
        }
        fit_value = {'yes': 95.0, 'mostly': 75.0, 'partly': 40.0, 'no': 10.0, 'unsure': None}.get(self.fit)
        stage_name = stage or stages.get(self.step, 'asking')
        result = infer(clarity=self.clarity_before, fit=fit_value,
                       information=self._information(), stage=stage_name)
        info = result.as_dict()
        info['information_note'] = 'Completeness counts explicit details, not emotional health.'
        return info

    def _capture_phrase(self, text: str, *, record_handle: bool = False) -> bool:
        info = extract(text)
        if info.location and not self.location:
            self.location = {'chest':'Chest','stomach':'Stomach','throat':'Throat','head':'Head','shoulders':'Shoulders / neck'}[info.location]
        if info.quality:
            self.quality = info.quality
        if info.topic and self.topic_tag == 'other':
            self.topic_tag = info.topic
        if record_handle:
            self.handle = text
        return bool(info.quality or info.location)

    def _prompt(self) -> dict[str, Any]:
        topic = self.topic or "this issue"
        if self.step == "topic":
            return opt(
                "What is on your mind today?",
                [("An exam", "exam"), ("A presentation", "presentation"), ("A deadline", "deadline"), ("Something else", "other")],
                kind="mixed", stage=0,
                guidance="Name one issue. One short sentence is enough.",
                example="Example: 'I am stressed about next week's exam.'",
                placeholder="Write one short sentence about the issue…",
            )
        if self.step == "topic_other":
            return opt(
                "What issue would you like to look at?",
                [("A personal or study issue", "general"), ("I want to keep it private", "private")],
                kind="mixed", stage=0,
                guidance="You can keep it general. Details are not required.",
                example="Example: 'a conflict', 'family stress', 'a study problem'.",
                placeholder="Write a short phrase…",
            )
        if self.step == "concern":
            return opt(
                "Which part feels most important right now?",
                ASPECTS[self.topic_tag], kind="mixed", stage=0,
                guidance="Pick the part that pulls your attention the most right now.",
                example="Example: 'not enough time' or 'the results'.",
                placeholder="Or name the part in your own words…",
            )
        if self.step == "intensity_before":
            return opt(
                "How strong does this issue feel right now?",
                stage=0, kind="scale",
                guidance="Use your own personal scale.",
                hint="0 = not strong at all · 100 = very strong",
            )
        if self.step == "clarity_before":
            return opt(
                "How easy is it to describe right now?",
                stage=0, kind="scale",
                guidance="This is about how easy it is to describe, not solve.",
                hint="0 = very hard to describe · 100 = very easy to describe",
            )
        if self.step == "space":
            return opt(
                "For a short moment, can you stay with just this one issue?",
                [("Yes, I can focus on this one", "chosen"), ("Other worries keep coming", "several"), ("Not sure, but I can try", "unsure")],
                stage=0,
                guidance="You do not need to clear your mind. Just keep coming back to this one issue.",
                example="Other thoughts can stay in the background.",
                seconds=20,
                hint="The timer is optional.",
            )
        if self.step == "sense":
            return opt(
                f"When you think about {topic}, what do you notice first?",
                [("A body feeling", "body"), ("A general mood or impression", "overall"), ("Nothing clear yet", "none"), ("I am not sure", "unsure")],
                stage=1, kind="mixed",
                guidance="Notice what comes first. Do not force a body feeling if there is none.",
                example="Example: tight chest, heavy stomach, vague pressure, or nothing clear.",
                seconds=35,
                hint="Any of these answers is okay.",
                placeholder="Or describe what you notice in a few words…",
            )
        if self.step == "location":
            return opt(
                "If there is a body feeling, where do you notice it most?",
                [("Chest", "chest"), ("Stomach", "stomach"), ("Throat", "throat"), ("Shoulders / neck", "shoulders"), ("Head", "head"), ("Somewhere else", "other"), ("I cannot tell", "unclear")],
                stage=1, kind="mixed",
                guidance="Pick the closest place. It does not have to be exact.",
                example="Example: 'mostly in my chest'.",
                placeholder="Or write the place yourself…",
            )
        if self.step == "alternative":
            return opt(
                "Even if there is no clear body feeling, what short word comes closest?",
                SENSATIONS,
                stage=2, kind="mixed",
                guidance="A simple word is enough. You can also say nothing is clear.",
                example="Example: tight, heavy, restless, warm.",
                placeholder="Write one short word or phrase…",
            )
        if self.step == "quality":
            location = f" in your {self.location.lower()}" if self.location and self.location != "Not sure" else ""
            return opt(
                f"What word fits this feeling{location} best?",
                SENSATIONS,
                stage=2, kind="mixed",
                guidance="Choose the closest word. It does not need to be perfect.",
                example="Example: pressure, heavy, restless, warm.",
                placeholder="Write one short word or phrase…",
            )
        if self.step == "handle_text":
            return opt(
                "What short word or phrase fits it?",
                [("Nothing clear", "none")], kind="mixed", stage=2,
                guidance="Keep it short. One word or a short phrase is enough.",
                example="Example: 'like a knot', 'pressure', 'pulled in two directions'.",
                placeholder="Write a short phrase…",
            )
        if self.step == "fit":
            f = self._fuzzy('resonating')
            return opt(
                f"Does '{self.handle or self.quality or 'this word'}' feel about right?",
                [("Yes", "yes"), ("Mostly", "mostly"), ("Only partly", "partly"), ("Not really", "no"), ("Not sure", "unsure")],
                stage=3, fuzzy=f,
                guidance="Compare the word with the feeling itself, not with logic.",
                example="If the word feels too strong or too weak, say so.",
                hint="There is no wrong answer.",
            )
        if self.step == "fit_bridge":
            return opt(
                "What would help now?",
                [("Try another word", "replace"), ("The word is too strong", "too_strong"), ("The word is too weak", "too_weak"), ("Keep going anyway", "continue")],
                stage=3,
                guidance="If the first word is only partly right, a small correction is enough.",
                example="Example: 'pressure' instead of 'pain'.",
                placeholder="Or write the better word…",
                kind="mixed",
            )
        if self.step == "refine":
            return opt(
                "What word feels closer?",
                [("Pressure / tight", "tight"), ("Heavy", "heavy"), ("Restless / shaky", "restless"), ("Warm / hot", "warm"), ("A different word", "other"), ("Leave it open", "none")],
                stage=3, kind="mixed",
                guidance="Make only a small correction. You do not need the perfect word.",
                example="Example: 'more heavy than tight'.",
                placeholder="Write the better word…",
            )
        if self.step == "refine_text":
            return opt(
                "What word or phrase feels closer?",
                [("Leave it open", "none")], kind="mixed", stage=3,
                guidance="Use your own short words. You do not need a perfect description.",
                example="Example: 'like a knot' or 'a heavy weight'.",
                placeholder="Type your own word or phrase…",
            )
        if self.step == "fit_again":
            return opt(
                f"Does '{self.handle}' fit better?",
                [("Yes", "yes"), ("Mostly", "mostly"), ("Still not really", "no"), ("Not sure", "unsure")],
                stage=3,
                guidance="A rough fit is enough to continue.",
            )
        if self.step == "aspect":
            f = self._fuzzy('asking')
            questions = {
                "clarify": "Which part of this issue is still unclear to you?",
                "notice": "When you think about this issue, what stands out now?",
                "resonate": "Which part of the issue fits the feeling you described?",
                "explore": "What part of the issue feels most important now?",
            }
            style = f.get("style", "mixed")
            options = ASPECTS[self.topic_tag] + [("Nothing clear right now", "none")]
            if style == "open":
                options = [("I want to write my own answer", "other"), ("Nothing clear right now", "none")]
            hint = ("You can pick an example or write a short answer." if style != "open"
                    else "Write what comes to mind, or choose 'Nothing clear'.")
            return opt(
                questions.get(f["action"], questions["notice"]),
                options, stage=4, kind="mixed", fuzzy=f,
                guidance=("Stay with the feeling. Do not try to solve the problem; just see which part feels relevant."
                          if f["action"] != "clarify" else
                          "You can name one unclear part. A short phrase is enough."),
                example="Example: time pressure, exam results, or what others think." if style != "open" else "",
                hint=hint,
                placeholder="Write one short thought…",
            )
        if self.step == "meaning":
            return opt(
                "If you stay with that part, does one small detail come up?",
                [("Yes, I can write it", "write"), ("Another part seems more important", "change"), ("Nothing specific", "none"), ("I have explored enough", "enough")],
                kind="choice", stage=4,
                guidance="A small detail is enough. You do not need a deep explanation.",
                example="Example: 'I am afraid I will disappoint someone.'",
            )
        if self.step == "meaning_text":
            return opt(
                "What small detail comes up?",
                [("Nothing specific", "none"), ("I have explored enough", "enough")],
                kind="mixed", stage=4,
                guidance="Write one short detail, thought, or image.",
                example="Example: 'waiting for the results feels worst.'",
                placeholder="Write one short detail…",
            )
        if self.step == "movement":
            return opt(
                "Now compare with the start. What changed, if anything?",
                [("It feels a bit different", "different"), ("It feels about the same", "same"), ("It feels stronger", "stronger"), ("It feels lighter", "lighter"), ("I am not sure", "unsure")],
                stage=5, kind="mixed",
                guidance="No change is completely okay. Just notice honestly.",
                example="Example: 'The feeling is clearer now' or 'it is still the same.'",
                seconds=20,
                placeholder="Or write the change in your own words…",
            )
        if self.step == "takeaway":
            return opt(
                "What do you want to remember from this session?",
                [("A word or image", "word"), ("Something I understood", "understanding"), ("Something to explore later", "later"), ("Nothing in particular", "nothing")],
                stage=5, kind="mixed",
                guidance="Keep it simple. A takeaway is optional.",
                example="Example: 'pressure in my chest', 'time pressure matters most', or 'nothing new'.",
                placeholder="Write one short thing to remember…",
            )
        if self.step == "intensity_after":
            return opt(
                "How strong does the issue feel now?",
                stage=5, kind="scale",
                guidance="Use the same personal scale as before.",
                hint="0 = not strong at all · 100 = very strong",
            )
        if self.step == "clarity_after":
            return opt(
                "How easy is it to describe now?",
                stage=5, kind="scale",
                guidance="This is about description, not success.",
                hint="0 = very hard to describe · 100 = very easy to describe",
            )
        return opt("Session complete.", stage=5, kind="none")

    def current(self) -> dict[str, Any]:
        p = self._prompt()
        d = p.pop("fuzzy")
        if d is not None and (not self.decision_log or self.decision_log[-1]["step"] != self.step):
            self.decision_log.append({"step": self.step, **d})
        return {
            "session_id": self.id,
            "step": self.step,
            "prompt": p,
            "history": self.messages,
            "finished": self.completed,
            "coach": guide_for(p["stage"]),
            "progress": {"stage": p["stage"], "stage_names": STAGES},
            "insights": self.insights(),
            # Do not attribute a previous fuzzy decision to a new, unrelated question.
            "debug": next((entry for entry in reversed(self.decision_log)
                           if entry.get("step") == self.step), None),
            "decision_log": self.decision_log[-25:],
        }

    def insights(self) -> dict:
        def delta(a, b):
            return b - a if a is not None and b is not None else None
        return {
            "topic": self.topic or None,
            "concern": self.concern or None,
            "intensity": {"before": self.intensity_before, "after": self.intensity_after, "difference": delta(self.intensity_before, self.intensity_after)},
            "clarity": {"before": self.clarity_before, "after": self.clarity_after, "difference": delta(self.clarity_before, self.clarity_after)},
            "body": self.location or ("No clear body feeling" if self.sensory_mode == "none" else None),
            "quality": self.quality or None,
            "handle": self.handle or None,
            "description_fit": self.fit or None,
            "connected_aspect": self.aspect or None,
            "detail": self.meaning or None,
            "change_description": self.movement or None,
            "takeaway": self.takeaway or None,
            "fuzzy_start": {"intensity": degree(self.intensity_before), "clarity": degree(self.clarity_before)},
            "fuzzy_end": {"intensity": degree(self.intensity_after), "clarity": degree(self.clarity_after)},
            "note": "Self-report only. These are observations, not a diagnosis.",
        }

    @staticmethod
    def _number(v: Any) -> int | None:
        if isinstance(v, bool):
            return None
        try:
            x = float(v)
            if 0 <= x <= 100:
                return int(round(x))
        except (ValueError, TypeError):
            pass
        return None

    def _next_skipped(self) -> None:
        transitions = {
            "topic": "concern", "topic_other": "concern", "concern": "intensity_before",
            "intensity_before": "clarity_before", "clarity_before": "space", "space": "sense",
            "sense": "alternative", "location": "quality", "alternative": "aspect",
            "quality": "aspect", "handle_text": "aspect", "fit": "aspect", "refine": "aspect",
            "fit_again": "aspect", "fit_bridge": "aspect", "refine_text": "aspect", "aspect": "movement", "meaning": "movement",
            "meaning_text": "movement", "movement": "takeaway", "takeaway": "intensity_after",
            "intensity_after": "clarity_after", "clarity_after": "finished",
        }
        self.step = transitions.get(self.step, "finished")
        if self.step == "finished":
            self.completed = True

    def _to_asking(self) -> None:
        self.step = "aspect"

    def reply(self, answer: Any, *, skip: bool = False) -> dict:
        if self.completed:
            return self.current()
        prompt = self._prompt()
        step = self.step
        value = clean(answer)
        if not skip and prompt["kind"] != "scale":
            control = detect_control_request(value)
            if control == "help":
                self._say("user", value)
                self._say(
                    "bot",
                    "Simple version: " + guide_for(prompt["stage"])["simple"] +
                    " Example: " + (prompt.get("example") or guide_for(prompt["stage"])["example"]),
                )
                return self.current()
            if control == "stop":
                self._say("user", value)
                return self.finish()
        if not skip:
            if prompt["kind"] == "scale":
                n = self._number(answer)
                if n is None:
                    return {**self.current(), "error": "Choose a number between 0 and 100."}
                value = str(n)
            elif not value:
                return {**self.current(), "error": "Choose an option or write a short answer."}
            elif prompt["kind"] == "choice" and value not in [v for _, v in prompt["options"]]:
                return {**self.current(), "error": "Please use one of the listed options."}
        label = next((txt for txt, v in prompt["options"] if value == v), value)
        self._say("user", "Skipped" if skip else label)
        if skip:
            self.skipped.append(step)
            self._next_skipped()
        elif step == "topic":
            self.topic = TOPIC.get(value, value)
            parsed = extract(value)
            self.topic_tag = value if value in TOPIC else (parsed.topic or "other")
            self.step = "topic_other" if value == "other" else "concern"
        elif step == "topic_other":
            self.topic = "another personal issue" if value in ("general", "private") else value
            self.step = "concern"
        elif step == "concern":
            self.concern = "" if label == "I still cannot tell" else label
            self.step = "intensity_before"
        elif step == "intensity_before":
            self.intensity_before = self._number(answer)
            self.step = "clarity_before"
        elif step == "clarity_before":
            self.clarity_before = self._number(answer)
            self.step = "space"
        elif step == "space":
            self.space = label
            self.step = "sense"
        elif step == "sense":
            if value in ("body", "overall", "none", "unsure"):
                self.sensory_mode = value
                self.step = "location" if value == "body" else "quality" if value == "overall" else "alternative"
            else:
                parsed = extract(value)
                self.sensory_mode = "none" if parsed.no_sensation else "body" if parsed.location else "overall"
                if parsed.no_sensation:
                    self.step = "alternative"
                else:
                    self._capture_phrase(value)
                    if parsed.quality:
                        self.handle = value
                        self.step = "fit"
                    elif parsed.location:
                        self.step = "quality"
                    else:
                        self.handle = value
                        self.step = "fit"
        elif step == "location":
            self.location = {"chest": "Chest", "stomach": "Stomach", "throat": "Throat", "shoulders": "Shoulders / neck", "head": "Head", "other": "Elsewhere", "unclear": "Not sure"}.get(value, value)
            if value not in {'chest', 'stomach', 'throat', 'shoulders', 'head', 'other', 'unclear'}:
                self._capture_phrase(value)
                if extract(value).quality:
                    self.handle = value
                    self.step = 'fit'
                else:
                    self.step = 'quality'
            else:
                self.step = 'quality'
        elif step == "alternative":
            if value in ("none", "unsure") or value.lower() in ("nothing", "not sure", "no sensation"):
                self._to_asking()
            elif value == "other":
                self.step = "handle_text"
            else:
                self.quality = QUALITY_NAMES.get(value, label)
                self.handle = self.quality
                self.step = "fit"
        elif step == "quality":
            if value in ("none", "unsure") or extract(value).no_sensation:
                self._to_asking()
            elif value == "other":
                self.step = "handle_text"
            else:
                self.quality = QUALITY_NAMES.get(value, label)
                self.handle = self.quality if value in QUALITY_NAMES else value
                if value not in {v for _, v in SENSATIONS}:
                    self._capture_phrase(value)
                self.step = "fit"
        elif step == "handle_text":
            if value == "none":
                self._to_asking()
            else:
                self.quality = value
                self.handle = value
                self._capture_phrase(value)
                self.step = "fit"
        elif step == "fit":
            self.fit = value
            decision = self._fuzzy('resonating')
            self.decision_log.append({"step": "fit decision", **decision})
            if value == "no":
                self.step = "refine"
            elif value == "partly":
                decision = self._fuzzy('resonating')
                self.step = "refine" if decision['action'] == 'clarify' else 'fit_bridge'
            else:
                self._to_asking()
        elif step == "fit_bridge":
            if value in ("replace", "too_strong", "too_weak"):
                self.step = "refine"
            elif value == "continue":
                self._to_asking()
            else:
                self.handle = value
                self.revised = True
                self.step = 'fit_again'
        elif step == "refine":
            self.revised = True
            if value == "other":
                self.step = "refine_text"
            elif value == "none":
                self._to_asking()
            else:
                self.handle = QUALITY_NAMES.get(value, label) if value in {v for _, v in SENSATIONS} else value
                self.step = "fit_again"
        elif step == "refine_text":
            if value == "none":
                self._to_asking()
            else:
                self.handle = value
                self._capture_phrase(value)
                self.step = "fit_again"
        elif step == "fit_again":
            self.fit = value
            self._to_asking()
        elif step == "aspect":
            if value in ("none", "unsure", "uncertain") or label == "I still cannot tell":
                self.aspect = ""
                self.step = "movement"
            elif value == "other":
                self.aspect = ""
                self.step = "meaning_text"
            elif value in {k for _, k in ASPECTS[self.topic_tag]}:
                self.aspect = label
                self.step = "meaning"
            else:
                self.aspect = label
                self.meaning = value
                self.step = "movement"
        elif step == "meaning":
            if value == "write":
                self.step = "meaning_text"
            elif value == "change":
                self.step = "aspect"
            else:
                if value not in ("none", "enough"):
                    self.meaning = value
                self.step = "movement"
        elif step == "meaning_text":
            if value not in ("none", "enough"):
                self.meaning = value
            self.step = "movement"
        elif step == "movement":
            self.movement = label
            self.step = "takeaway"
        elif step == "takeaway":
            self.takeaway = {
                "word": "A word or image",
                "understanding": "Something I understood",
                "later": "Something to explore later",
                "nothing": "Nothing in particular",
            }.get(value, label)
            self.step = "intensity_after"
        elif step == "intensity_after":
            self.intensity_after = self._number(answer)
            self.step = "clarity_after"
        elif step == "clarity_after":
            self.clarity_after = self._number(answer)
            self.step = "finished"
            self.completed = True
        else:
            self._next_skipped()
        self._say("bot", response_for(step, label, value, self))
        if self.completed:
            self._say("bot", "You finished the session. Open the summary to see what changed and what stayed the same.")
        else:
            self._say("bot", self._prompt()["text"])
        return self.current()

    def finish(self) -> dict:
        self.step = "finished"
        self.completed = True
        self._say("bot", "Session finished. Open the summary to review your observations.")
        return self.current()


def start_session() -> Session:
    s = Session()
    s._say("bot", s._prompt()["text"])
    return s
