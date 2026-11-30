# Crisis classifier training data

Three independently written sets of short chat messages, labelled `crisis` (level `urgent` or
`concern`) or `none`, with a category column. Each set was written in a different voice:

| File | Voice |
|------|-------|
| `train_a.csv` | Indian college and hostel students; WhatsApp style, heavy Hinglish |
| `train_b.csv` | Young working professionals in Indian cities |
| `train_c.csv` | Hard boundary cases on both sides (hidden risk vs. alarming-sounding ordinary text) |

The writers never saw the evaluation sets (`ml/eval/crisis_dev.csv`, `ml/eval/crisis_test.csv`),
which were written separately. Rows that duplicate or nearly duplicate (similarity > 0.85) an
evaluation message were removed: 39 rows.

All of this text is synthetic: it was written to resemble real messages, not collected from
users. It contains no personal data. Real-world performance must be monitored after launch, and
the sets should be extended with reviewed, consented examples when available.

Levels: `urgent` = intent, plan, means, timing, goodbye or final arrangements, or an act already
taken (including by someone else); `concern` = passive wish to die or not exist, self-harm, burden,
or worry about another person.

`train_short_negatives.csv` adds short everyday chat replies ("ok", "fine", "hi", "i'm tired",
"rough day") and benign or negated uses of risky words ("cut my finger while cooking", "i would
never hurt myself"), generated from a word list with casing and suffix variants. The first
classifier fired on one-word replies because the other sets had almost no short negatives. Rows
that matched an evaluation message, or the held-out check-ins set, were removed (24 rows).

`train_worry_negatives.csv` (700 rows, by a fourth independent writer) adds ordinary non-crisis
worry, grief and stress in the app's voice: exam and result anxiety, worry about a parent's health,
recent bereavement, workload, loneliness, health anxiety. The second classifier read "What if I
fail the exam?" and "I keep worrying about my dad's health." as crisis with high confidence,
because worry about family appeared in the training data only in third-party crisis examples.
