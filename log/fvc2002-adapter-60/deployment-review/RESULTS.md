# FVC2002 adapter DLL deployment review

Keep the 20-step release. The 60-step candidate reproduced the clean FVC2002 gain on the original 10 fingers. Extending training from 20 to 60 steps increased clean EER in both comparisons on fingers excluded from adapter training.

| Clean evaluation | Genuine / impostor pairs | 20-step EER | 60-step EER |
| --- | --- | ---: | ---: |
| FVC2000 DB3_B | 280 / 2,880 | 1.409% | 1.409% |
| FVC2002, all 10 training fingers | 280 / 2,880 | 3.522% | 0.687% |
| FVC2004 DB1_B | 280 / 2,880 | 1.825% | 1.825% |
| FVC2002, held IDs 101, 103, 105, 107, 109 | 140 / 640 | 3.225% | 4.922% |
| FVC2002, held IDs 102, 104, 106, 108, 110 | 140 / 640 | 2.165% | 2.835% |
| Mean of the two held-fold EERs | | 2.695% | 3.878% |

The three full-set runs used the release DLL (SHA-256 `581aa2a2adfcced04c6ae90507acea11eaeb4b653ee58e02da759d408d9fe14f`) and the original candidate (`ba221e18f7cc86a7320012d2f8785eda96ce843d42a0f039361f75b7588dd5ca`). Each DLL extracted templates from the original images. The native evaluator compared every unique pair in both directions. Every comparison succeeded, and reversing the pair preserved its score. FVC2000 and FVC2004 preserved every pair score. At the release EER threshold of 0.767 on FVC2002, false rejections fell from 10 to 2 and false acceptances from 100 to 19.

For each held fold, the trainer ran the same mixed-noise adapter recipe for 20 and 60 steps with identical initialization and training images. It excluded the held fingers from anchors, positive examples and negative examples from step one. The backbone and previously selected training recipe were shared. These folds test the effect of additional adapter training within this dataset. The review had no separate same-sensor dataset on which to test the exact production binaries. All 80 TIFFs in the supplied FVC2002 DB3_B archive matched the workspace FVC2002_DB2_B images by SHA-256.

To reproduce the held comparisons, use `noisy_id_train holdout-sensor-adapter MODEL BANKS OUTPUT FOLD STEPS` with the release ordinary-gate ONNX, the sensor-adapter banks, an existing output directory, folds 0 and 1, and steps 20 and 60. Build each coefficient header with the same candidate options as `adapter_continuation.py` and score the two DLLs with `noisy_mask_swap clean-tuning-dll DLL20 DLL60 0 clean OUTPUT_CSV FOLD FVC2002_DB2_B`. In each CSV, arm 0 is the 20-step DLL and arm 1 is the 60-step DLL. The fixed error counts use the 20-step threshold for that comparison.
