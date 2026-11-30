"""Builds app/data/content.json from the source lists below plus verified videos.

Original text (exercises, affirmations, jokes, the sleep story) is MindGuard's own.
Classical quotes come from public-domain translations and cite the work.
Videos come from app/data/videos.json; each was licence-checked at its source page.
Run: .venv/bin/python scripts/build_content.py
"""

import json
from pathlib import Path

DATA = Path(__file__).resolve().parent.parent / "app" / "data"
ORIGINAL = {"license": "Original (MindGuard)", "source_url": None, "attribution": "MindGuard", "url": None}


def item(id_, type_, title, body, tags, duration=None, **extra):
    d = {"id": id_, "type": type_, "title": title, "body": body, "tags": tags, "duration_sec": duration}
    d.update(ORIGINAL)
    d.update(extra)
    return d


EXERCISES = [
    item("ex-breathing", "exercise", "Two minutes of slow breathing",
         "Breathe in through your nose for 4 seconds, then out slowly for 6. Follow the circle for two minutes. "
         "If counting feels like work, just make each breath out a little longer than the breath in.",
         ["calm"], 120),
    item("ex-grounding", "exercise", "5-4-3-2-1 grounding",
         "Look around and name 5 things you can see, 4 things you can feel, 3 things you can hear, "
         "2 things you can smell and 1 thing you can taste. Go slowly; there is no wrong answer.",
         ["calm"], 180),
    item("ex-sleep", "exercise", "Wind down for sleep",
         "Dim the screen and put the phone face down after this. Breathe out slowly a few times. "
         "Tense your shoulders for five seconds, then let them drop. Do the same with your hands and your jaw. "
         "If a worry comes up, note it for tomorrow; it will still be there in the morning, and you can deal with it then.",
         ["sleep", "calm"], 300),
    item("ex-body-scan", "exercise", "Three-minute body scan",
         "Sit or lie comfortably. Move your attention slowly from the top of your head to your feet, "
         "noticing each area without trying to change it. When your mind wanders, come back to where you left off.",
         ["calm", "sleep"], 180),
    item("ex-cooldown", "exercise", "Cool down",
         "Breathe out slowly, longer than you breathe in, five times. If you can, step away and walk for five minutes "
         "before you reply to anyone or decide anything.",
         ["calm"], 300),
    item("ex-two-minute-start", "exercise", "The two-minute start",
         "Pick the smallest possible piece of the task (open the file, write one line, read one page) "
         "and do only that for two minutes. You are allowed to stop after two minutes. Often you will not want to.",
         ["motivation"], 120),
    item("ex-journal", "exercise", "Write it down",
         "Write three lines: what happened, how it felt, and one thing you need right now. "
         "Nobody else will read it.",
         ["calm"], 300),
    item("ex-reach-out", "exercise", "Reach out to someone",
         "Think of one person you feel safe with: a friend, a sibling, a parent, a mentor. "
         "Send them a short message, even just 'Can we talk later?'. You do not have to explain everything.",
         ["calm"], 120),
    item("ex-rest", "exercise", "Take a real break",
         "Step away from work or study for at least 20 minutes: eat something, drink water, get some daylight or rest. "
         "If the strain keeps building over days, talking to a counsellor or someone you trust can really help.",
         ["calm"], 1200),
]

SLEEP_STORY = [
    item("story-night-train", "story", "The slow night train",
         "You are on a slow train at night. The carriage is warm and quiet, and the seat is soft. Outside, small "
         "station lights pass by, one, then another, then a long stretch of dark fields. The wheels keep a steady "
         "rhythm. Nobody needs anything from you here. A conductor walks past and dims the lights a little more. "
         "Somewhere far away a dog barks once and is quiet. You notice your shoulders are lower than they were. The "
         "train will keep going all night, and you do not have to stay awake to make it arrive.",
         ["sleep", "calm"], 240),
]

AFFIRMATIONS = [
    "One task at a time is still progress.",
    "You do not have to finish today. You only have to start.",
    "Rest is part of the work, not a break from it.",
    "A bad day is a day, not a verdict.",
    "Small steps count, even when nobody sees them.",
    "You have handled hard weeks before.",
    "Done is kinder than perfect.",
    "It is okay to ask for help. That is how most things get done.",
    "Your worth is not your marks or your appraisal.",
    "Breathe out. Then pick the next small thing.",
    "Some days the win is getting through the day.",
    "You can be tired and still be doing well.",
    "Comparison steals energy you could spend on yourself.",
    "Progress is often quiet. Keep going.",
    "You are allowed to change the plan.",
    "Today's effort is enough for today.",
    "Hard things get smaller when you break them into pieces.",
    "A short walk can change the shape of a day.",
    "Mistakes mean you are trying.",
    "Be as patient with yourself as you would be with a friend.",
    "You do not need to feel motivated to begin.",
    "The deadline matters. So do you.",
    "Learning slowly is still learning.",
    "Every expert was once a beginner who kept going.",
    "Water, food, sleep: look after the basics first.",
    "You are more than this one exam.",
    "Let today be enough.",
    "You can come back to it after a break. It will wait.",
    "Asking a question is not a weakness. It is a shortcut.",
    "Slow down the breath, and the thoughts usually follow.",
]

CLASSICAL = [
    # Wording checked against the Wikisource text of Gummere's translation on 2026-11-30.
    item("quote-seneca-13", "quote", "Seneca",
         "There are more things, Lucilius, likely to frighten us than there are to crush us; "
         "we suffer more often in imagination than in reality.",
         ["motivation", "calm"],
         license="Public domain", attribution="Seneca, Moral Letters to Lucilius, Letter 13 (tr. R. M. Gummere, 1917)",
         source_url="https://en.wikisource.org/wiki/Moral_letters_to_Lucilius/Letter_13"),
]

JOKES = [
    ("College", "My lab partner and I agreed to split the work fifty-fifty. I did the experiment; he did the panicking."),
    ("College", "I told my notes we'd meet again before the exam. They said, 'You always say that.'"),
    ("College", "The library is so quiet I can hear my deadlines approaching."),
    ("College", "My study plan has three steps: make a study plan, colour-code the study plan, admire the study plan."),
    ("Office", "My laptop and I have a deal: it updates at the worst possible moment, and I pretend that was my plan."),
    ("Office", "I was going to organise my inbox, but it looked so peaceful in its chaos."),
    ("Office", "The meeting could have been an email. The email could have been a nod."),
    ("Office", "Someone asked me to think outside the box. I'm still looking for the box."),
    ("Pets", "My cat sat on my keyboard and sent a better reply than I had drafted."),
    ("Pets", "Dogs hear their name and run over joyfully. I hear mine in a meeting and freeze."),
    ("Pets", "My parrot learned the phone ringtone. Now nobody in the house answers anything."),
    ("Everyday", "I bought a plant to feel responsible. Now the plant and I check on each other."),
    ("Everyday", "I set an alarm called 'Go to bed'. It keeps going off while I'm still watching 'one more episode'."),
    ("Everyday", "Autocorrect changed 'on my way' to 'on my wax'. Technically, also true after this week."),
]


def build() -> list[dict]:
    items: list[dict] = []
    items += EXERCISES + SLEEP_STORY
    items += [item(f"quote-mg-{i:02d}", "quote", "MindGuard", text, ["motivation"]) for i, text in enumerate(AFFIRMATIONS, 1)]
    items += CLASSICAL
    items += [item(f"joke-{i:02d}", "joke", f"{topic} humour", text, ["comedy"]) for i, (topic, text) in enumerate(JOKES, 1)]
    videos_path = DATA / "videos.json"
    if videos_path.exists():
        items += json.loads(videos_path.read_text())
    ids = [i["id"] for i in items]
    assert len(ids) == len(set(ids)), "duplicate content ids"
    return items


if __name__ == "__main__":
    out = build()
    (DATA / "content.json").write_text(json.dumps({"items": out}, indent=2, ensure_ascii=False) + "\n")
    from collections import Counter
    print(len(out), "items", Counter(i["type"] for i in out))
