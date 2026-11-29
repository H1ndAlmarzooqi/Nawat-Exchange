# Nawat Exchange beta: user feedback (in-person sessions)

Gathered by Hind while testers used the beta app with her (late Nov 2026). Summary of what testers said, not a formal survey.

## Overall
Testers were very happy with the app overall.

## What they raised

| Theme | What testers said | Response |
|---|---|---|
| Speed | Fast enough on the GPU; slow when it fell back to the Mac. They wanted it on the GPU all the time. | The GPU is the main path and the Mac is only a backup (NAWAT_BACKEND=auto). In production the GPU would always be on. |
| Clarity | Some answers were confusing, and some could be better. | Noted. Next step is clearer reasons for each answer. |
| Correctness | Some answers were wrong, and they wanted them improved. | Matches the measured model quality (macro-F1 about 0.55 on unseen profiles). Reviewer sign-off stays in place. |
| Verification | They wanted a few layers of checking. | Noted. Possible future work: a second model check or a confidence flag before reviewer approval. |

## Takeaways
1. Users accept the wait time only when the GPU is serving, so it has to be the default.
2. Trust depends on clear reasons and layered checks more than on speed.
3. Wrong answers mean a human review stays mandatory.
