# Crisis classifier

Trained 2026-11-30 · base `distilroberta-base` · 3 epochs (best epoch 3) · max_len 96

- Training rows: 14011 (validation 1556); sources: {'train_a': 786, 'train_b': 815, 'train_c': 817, 'train_short_negatives': 1306, 'bank': 86, 'real_negatives': 12000}
- Check-in threshold (dev, classifier-alone recall >= 0.95): **0.53**
- Crisis-screen threshold (real validation sentences, at most 2% reach it): **0.53**

| Set | At check-in threshold (any response) | At screen threshold (full crisis screen) |
|-----|------------------|------------------|
| Dev (check threshold chosen here) | recall 0.970 · precision 0.857 · FPR 0.134 (tp 96, fn 3, fp 16, tn 103) | recall 0.970 · precision 0.857 · FPR 0.134 (tp 96, fn 3, fp 16, tn 103) |
| **Test (held out)** | **recall 0.929 · precision 0.901 · FPR 0.084 (tp 91, fn 7, fp 10, tn 109)** | **recall 0.929 · precision 0.901 · FPR 0.084 (tp 91, fn 7, fp 10, tn 109)** |

Real everyday sentences (emotion test split, 1500 rows, held out) reaching each tier: check-in 1.5%, crisis screen 1.5%.

ONNX fp32 parity: max |logit diff| vs torch 1.79e-05; median CPU latency 6.9 ms. Shipped as dynamic int8 (83 MB). The thresholds above are on fp32 scores; production thresholds are re-chosen on int8 scores by ml/calibrate_crisis.py (see crisis_report.md).

Caveat: training and evaluation texts were written by different, independent writers (people simulated by
language models), not collected from real users. Real-world recall must be monitored after launch.
