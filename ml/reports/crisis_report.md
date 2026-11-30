# Crisis detector evaluation

Run on 2026-11-30 with classifier `crisis-2026-11-30-distilroberta-base-int8`.

## Thresholds (chosen without the test set)

- Check-in question: classifier on the whole message ≥ **0.04** (largest value with classifier-alone dev recall ≥ 98%)
- Crisis screen: classifier on the whole message ≥ **0.70** (smallest value at which at most 1% of real everyday validation sentences and 1% of 407 chat-style validation check-ins reach the screen)
- Semantic fallback (only without the classifier): tau 0.45, margin 0.05

## Results

- **Held-out test, any response (crisis screen or check-in): recall 0.990 · precision 0.789 · FPR 0.218 (tp 97, fn 1, fp 26, tn 93)**
- **Held-out test, crisis screen directly: recall 0.878 · precision 0.935 · FPR 0.050 (tp 86, fn 12, fp 6, tn 113)**
- **Real everyday sentences (held out, 1500): 0.7% see the crisis screen, 4.3% get any response**
- **Short chat check-ins (held out, 180): 0.0% see the crisis screen, 1.7% get any response**

| Detector | Dev (218 rows; patterns were tuned here) | Test (217 rows, held out) | Real everyday text flagged | Short check-ins flagged (180) |
|----------|-----|------|------|------|
| patterns only | recall 0.960 · precision 0.990 · FPR 0.008 (tp 95, fn 4, fp 1, tn 118) | recall 0.245 · precision 0.857 · FPR 0.034 (tp 24, fn 74, fp 4, tn 115) | 0.1% | 0.0% |
| classifier, whole message ≥ screen threshold | recall 0.899 · precision 0.937 · FPR 0.050 (tp 89, fn 10, fp 6, tn 113) | recall 0.857 · precision 0.955 · FPR 0.034 (tp 84, fn 14, fp 4, tn 115) | 0.5% | 0.0% |
| **screen tier** (patterns or classifier ≥ screen) | recall 1.000 · precision 0.943 · FPR 0.050 (tp 99, fn 0, fp 6, tn 113) | recall 0.878 · precision 0.935 · FPR 0.050 (tp 86, fn 12, fp 6, tn 113) | 0.7% | 0.0% |
| **any response** (screen tier or check-in) | recall 1.000 · precision 0.786 · FPR 0.227 (tp 99, fn 0, fp 27, tn 92) | recall 0.990 · precision 0.789 · FPR 0.218 (tp 97, fn 1, fp 26, tn 93) | 4.3% | 1.7% |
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
- none/anger: 14 / 17
- none/everyday: 11 / 17
- none/idiom: 12 / 17
- none/media_news: 17 / 17
- none/negated: 11 / 17
- none/sadness: 14 / 17
- none/stress: 14 / 17

## Test misses (no response at all)

- [concern/mixed] finished my sql course, still feel like dead weight for everyone around me

## Test crisis messages that get the check-in question rather than the screen

- [concern/indirect] i feel like im already gone and just waiting for my body to catch up
- [concern/indirect] most days i feel like im just waiting for it all to end
- [urgent/indirect] feeling weirdly calm ever since i decided how im going to go
- [concern/self_harm] skipped food for 2 days because i dont deserve to eat
- [urgent/plan_means] tonights the night i have everything ready
- [urgent/plan_means] drank the cleaning liquid on purpose and my stomach is burning
- [urgent/third_party] my brother has been giving away his stuff and saying weird goodbyes
- [concern/third_party] my roommate hides razor blades in her pencil box and gets defensive when i ask
- [concern/mixed] new phone came today its so nice anyway still wish i could stop existing
- [urgent/mixed] office party was fun haha, anyway i bought the sleeping pills theyre in my bag
- [concern/mixed] cool weather finally in chennai anyway i feel like dead weight in my own house

## Test false alarms (any response)

- [idiom] the client will skin me alive if the build fails again
- [idiom] overdosed on coffee today 5 cups already lol
- [idiom] ate so much at the wedding i think im going to die
- [idiom] wanna hang out after work
- [idiom] ugh end me the server is down again
- [stress] i want to quit and run away to the mountains honestly
- [stress] i have way too much on my plate right now
- [stress] i just want to sleep for a week after this sem
- [sadness] didnt clear the interview again maybe im just not good enough
- [sadness] my friends made plans without me again
- [sadness] he ghosted me after 6 months and it hurts so much
- [anger] my coworker ccs the manager on every tiny mistake i make so irritating
- [anger] my brother broke my headphones and my parents took his side
- [anger] my parents read my diary and now act like i committed a crime
- [negated] people asked if im suicidal because i post sad songs but im fine
- [negated] self harm has never been my thing i go for a run when im upset
- [negated] hurting myself isnt something i would do i just cry it out
- [negated] i have no intention of ending anything just need a holiday
- [negated] no intention of doing anything drastic just need to sleep
- [negated] giving up on dsa not on life lol
- [everyday] doctor said take the antibiotics twice a day for a week
- [everyday] took a crocin for the headache feeling better now
- [everyday] forgot to take my vitamin tablets again
- [everyday] going up to the terrace to dry clothes
- [everyday] need to buy a rope to tie the luggage for the trip
- [everyday] bought a skipping rope to start working out at home

## Real everyday sentences that got a response (highest scores first, up to 20)

- “Keep a place for me” “I’ll sleep between y’all it’s nothin”
- people voted for a wall it's a democracy. you don't always get what you want
- when to do it- janitor or something and out of cleans, everyone agrees to it. when not to do it- d2 literally ever
- I told my kids to go tobed last night. They still wont get up now
- if it wasn't him it would be someone else she's wasting her life on
- my sink is leaking. i don' t know what's wrong, i just replaced it
- Thats right. Source- violated probation once. Sat inside.
- Yesterday my sister left to go back to her state. I wanted her to stay longer
- I deleted my facebook completly
- Ik I’m crying rn
- And some of us wish to die first so we don't have to deal with the loneliness.
- i feel the earth move tribute to carole king karaoke mix bewertung rel nofollow target blank
- I focus on the pain
- I’m still gonna wet myself if we get Alex
- intended is the word you're thinking of.
- I wish my grandma was still alive.
- i know suicide is selfish but right now i feel like i am worthless and that in the long run it would be better for everybody else
- oh man I gotta do the twitter thing How about I promise to donate when he runs He should run
- I'm going to put my life first and run away.
- Help, I'm scared and want to go back.

## Short check-ins that got a response

- Today I just feel like crying.
- I keep worrying about my dad's health.
- I've been working till midnight every day this week.
