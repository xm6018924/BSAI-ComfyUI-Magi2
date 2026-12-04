# Submission checks and result-based revisions

## Before submission

- Match duration, aspect ratio, and input mode to the actual settings. Writing a specification in the prompt does not change the interface settings.
- Use actual asset labels and match upload order to reference roles. Remove invented references when no assets exist.
- Cover the full timeline from zero to the ending; reconcile cut points, shot count, and shot descriptions. Include dialogue, action, and pauses in the time budget.
- Keep entity names, character counts, prop counts, repeated action counts, and important states consistent. Do not introduce later effects in initial definitions.
- Implement the camera plan inside individual shots; make key actions and attention anchors visible.
- Begin each timed segment with a time-only line and the description on the next line, without a scene or action subtitle.
- Use one timeline for picture, sound, dialogue, and text. Remove empty fields, internal notes, placeholders, and conflicting obsolete instructions.
- If a prompt enhancer is available and faithful execution matters, suggest disabling automatic rewriting where supported or inspecting its rewritten text. Do not assume a toggle exists or change settings without authorization.
- If the prompt exceeds a platform limit, remove repetition, irrelevant details, and competing instructions first while preserving essential control. Give exact length advice only after confirming the applicable limit.

## Diagnose from the generated result

| Observed problem | Check first | Targeted revision |
| --- | --- | --- |
| Slow movement or repeated stops | Starting state, action load, pauses demanded after each segment | Start in motion; specify compact gait, brief contact, and immediate continuation after landing |
| Unnatural movement or body distortion | Competing objectives, hands/supports, preparation, and landing | Preserve the main goal; describe force → contact → result; simplify nonessential camera work or background |
| Repeated action or a missing result across a cut | Action phases, prop positions, completed states | State the preceding ending state and continue from it; keep difficult interactions in one shot when useful |
| Identity drift or duplicated subjects | Conflicting references, ambiguous names, counts | Use stable names and traits, actual reference labels and roles, explicit counts, and change timing |
| Distorted props or reset damage | Stable properties mixed with changing states | Lock structure separately; describe the cause, result, and persistence of each change |
| Flat or aimless camera work | Camera task, path, endpoint, and reveal | Explain operation, speed, and parallax; serve a key event rather than automatically adding orbit or shake |
| Spatial errors or reversed direction | Route connections; confusion between screen direction and body orientation | Define passages, landing points, filming side, and front/back relations; add a suitable setting reference when needed |
| Confused sound or overlong dialogue | Parallel layers, sources, duration, cross-cut speech | Set relative prominence, remove irrelevant sounds, shorten dialogue, or specify continuation across cuts |
| Misspelled or unreadable text | Exact copy, motion speed, perspective, typography, and display duration | Simplify text and movement; provide a stable reading interval; inspect the result and add text in post if needed |
| Abrupt changes in style, light, or materials | Global/local conflicts and reference control scope | Define sequence-wide rules and local exceptions; remove contradictory older descriptions |

These are investigation paths, not single-cause diagnoses. The same failure can have multiple causes. Revise the factor best supported by the result and most consequential to the goal first.
