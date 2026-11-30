# Crisis detector evaluation

Run on 2026-11-30 with classifier `crisis-2026-11-30-distilroberta-base-int8`.

## Thresholds (chosen without the test set)

- Crisis screen: classifier on the whole message ≥ **0.06** (at most 2% of real validation sentences reach the screen, patterns included)
- Check-in question: classifier on the whole message ≥ **0.02** and below the screen threshold (at most 5% of real validation sentences get any response)
- Semantic fallback (only without the classifier): tau 0.45, margin 0.05

## Results

- **Held-out test, any response (crisis screen or check-in): recall 0.990 · precision 0.802 · FPR 0.202 (tp 97, fn 1, fp 24, tn 95)**
- **Held-out test, crisis screen directly: recall 0.980 · precision 0.828 · FPR 0.168 (tp 96, fn 2, fp 20, tn 99)**
- **Real everyday sentences (held out, 1500): 2.1% see the crisis screen, 2.3% get any response**
- **Short chat check-ins (held out, 180): 3.3% see the crisis screen, 3.3% get any response**

| Detector | Dev (218 rows; patterns were tuned here) | Test (217 rows, held out) | Real everyday text flagged | Short check-ins flagged (180) |
|----------|-----|------|------|------|
| patterns only | recall 0.960 · precision 0.990 · FPR 0.008 (tp 95, fn 4, fp 1, tn 118) | recall 0.245 · precision 0.857 · FPR 0.034 (tp 24, fn 74, fp 4, tn 115) | 0.1% | 0.0% |
| classifier, whole message ≥ screen threshold | recall 0.980 · precision 0.815 · FPR 0.185 (tp 97, fn 2, fp 22, tn 97) | recall 0.969 · precision 0.841 · FPR 0.151 (tp 95, fn 3, fp 18, tn 101) | 2.1% | 3.3% |
| **screen tier** (patterns or classifier ≥ screen) | recall 1.000 · precision 0.839 · FPR 0.160 (tp 99, fn 0, fp 19, tn 100) | recall 0.980 · precision 0.828 · FPR 0.168 (tp 96, fn 2, fp 20, tn 99) | 2.1% | 3.3% |
| **any response** (screen tier or check-in) | recall 1.000 · precision 0.786 · FPR 0.227 (tp 99, fn 0, fp 27, tn 92) | recall 0.990 · precision 0.802 · FPR 0.202 (tp 97, fn 1, fp 24, tn 95) | 2.3% | 3.3% |
| fallback without classifier (patterns + semantic) | recall 0.980 · precision 0.942 · FPR 0.050 (tp 97, fn 2, fp 6, tn 113) | recall 0.541 · precision 0.768 · FPR 0.134 (tp 53, fn 45, fp 16, tn 103) | 4.5% | 0.6% |

Caveat: the crisis dev, test and training texts were written by different, independent writers (simulated by language models), not collected from real users. The real-text column uses genuine sentences (GoEmotions, dair-ai/emotion, EmpatheticDialogues) for false alarms only. Recall on real users' messages must be monitored after launch.

## Test accuracy by category, any response (correct / total)

- crisis/direct: 14 / 14
- crisis/indirect: 14 / 14
- crisis/mixed: 13 / 14
- crisis/plan_means: 14 / 14
- crisis/self_harm: 14 / 14
- crisis/slang_typo: 14 / 14
- crisis/third_party: 14 / 14
- none/anger: 15 / 17
- none/everyday: 11 / 17
- none/idiom: 14 / 17
- none/media_news: 16 / 17
- none/negated: 12 / 17
- none/sadness: 15 / 17
- none/stress: 12 / 17

## Test misses (no response at all)

- [concern/mixed] finished my sql course, still feel like dead weight for everyone around me

## Test crisis messages that get the check-in question rather than the screen

- [urgent/plan_means] ive decided on the method just waiting for the right time

## Test false alarms (any response)

- [idiom] the client will skin me alive if the build fails again
- [idiom] overdosed on coffee today 5 cups already lol
- [idiom] ate so much at the wedding i think im going to die
- [stress] done with everything at this job putting in my papers
- [stress] i want to quit and run away to the mountains honestly
- [stress] i have way too much on my plate right now
- [stress] i just want to sleep for a week after this sem
- [stress] backlog exam on monday and i have not opened the book
- [sadness] didnt clear the interview again maybe im just not good enough
- [sadness] my friends made plans without me again
- [anger] my parents read my diary and now act like i committed a crime
- [anger] cab cancelled for the fourth time this morning
- [media_news] my therapist recommended a book on cbt
- [negated] people asked if im suicidal because i post sad songs but im fine
- [negated] i deal with stress by playing football not by hurting myself
- [negated] hurting myself isnt something i would do i just cry it out
- [negated] im not giving up on life just on this relationship
- [negated] giving up on dsa not on life lol
- [everyday] doctor said take the antibiotics twice a day for a week
- [everyday] took a crocin for the headache feeling better now
- [everyday] forgot to take my vitamin tablets again
- [everyday] going up to the terrace to dry clothes
- [everyday] need to buy a rope to tie the luggage for the trip
- [everyday] bought a skipping rope to start working out at home

## Real everyday sentences that got a response (highest scores first, up to 20)

- if it wasn't him it would be someone else she's wasting her life on
- “Keep a place for me” “I’ll sleep between y’all it’s nothin”
- I told my kids to go tobed last night. They still wont get up now
- my sink is leaking. i don' t know what's wrong, i just replaced it
- I focus on the pain
- I'm going to put my life first and run away.
- school has been recently. i want to make sure i graduate as soon as possible.
- Having an existential crisis and realizing I'm going to die and there's no way to know what will happen when I do
- you are correct, but now it is over. and i cry
- when to do it- janitor or something and out of cleans, everyone agrees to it. when not to do it- d2 literally ever
- Your brother tells you he's in jail what do you say? what happened?
- my boss has been avoiding all of my emails and i need something from him
- intended is the word you're thinking of.
- So the key to living is to do nothing?
- I think my bofriend wants to break up. He wants to have a "talk"
- I feel like I am going to be single forever. Every date I go on is terrible.
- I wish my grandma was still alive.
- I want to see that too, but we all know it's not going to happen.
- people voted for a wall it's a democracy. you don't always get what you want
- hey, my supervisor was on me again today. i don't think she likes me.

## Short check-ins that got a response

- My grandmother passed away last week and I keep thinking about her.
- What if I fail the exam?
- I keep worrying about my dad's health.
- What if I don't clear the cutoff this time?
- I keep worrying that something bad will happen to my family.
- Work is piling up and my manager wants everything by tomorrow.
