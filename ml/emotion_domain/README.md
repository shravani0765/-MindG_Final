# Emotion domain-adaptation data

Short daily check-ins in the app's own voice, labelled with the six emotion classes, used by
`ml/finetune_domain.py` to adapt the released emotion model. The public corpora it was trained on
(Reddit comments, tweets, dialogues) contain almost no neutral first-person daily updates, so
`normal` check-ins were mostly misread (check-in F1 0.30).

| File | Voice |
|------|-------|
| `checkins_a.csv` | Indian college and hostel students |
| `checkins_b.csv` | Young working professionals in Indian cities |

Two independent writers produced them, about 120 per label each, without seeing
`ml/eval/checkins.csv`. Rows with similarity above 0.8 to any held-out check-in were removed, which
caught the example sentences quoted in the writers' briefs. The text is synthetic and contains no
personal data.
