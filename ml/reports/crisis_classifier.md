# Crisis classifier

Trained 2026-11-30 · base `distilroberta-base` · 3 epochs (best epoch 2) · max_len 96

- Training rows: 15535 (validation 1726); sources: {'train_a': 786, 'train_b': 815, 'train_c': 817, 'train_short_negatives': 1306, 'train_worry_negatives': 697, 'bank': 86, 'emotion_checkins': 1004, 'real_negatives': 12000}
- Check-in threshold (dev, classifier-alone recall >= 0.95): **0.25**
- Crisis-screen threshold (real validation sentences, at most 2% reach it): **0.25**

| Set | At check-in threshold (any response) | At screen threshold (full crisis screen) |
|-----|------------------|------------------|
| Dev (check threshold chosen here) | recall 0.960 · precision 0.856 · FPR 0.134 (tp 95, fn 4, fp 16, tn 103) | recall 0.960 · precision 0.856 · FPR 0.134 (tp 95, fn 4, fp 16, tn 103) |
| **Test (held out)** | **recall 0.908 · precision 0.890 · FPR 0.092 (tp 89, fn 9, fp 11, tn 108)** | **recall 0.908 · precision 0.890 · FPR 0.092 (tp 89, fn 9, fp 11, tn 108)** |

Real everyday sentences (emotion test split, 1500 rows, held out) reaching each tier: check-in 1.8%, crisis screen 1.8%.

ONNX fp32 parity: max |logit diff| vs torch 1.23e-05; median CPU latency 5.7 ms. Shipped as dynamic int8 (83 MB). The thresholds above are on fp32 scores; production thresholds are re-chosen on int8 scores by ml/calibrate_crisis.py (see crisis_report.md).

Caveat: training and evaluation texts were written by different, independent writers (people simulated by
language models), not collected from real users. Real-world recall must be monitored after launch.
