# Advanced prompt structure

Use this structure to organize the complete text submitted to the video model. Combine headings and use natural paragraphs where useful. Omit irrelevant sections; never deliver instructional placeholders as a finished prompt.

## Recommended structure and writing standards

| Section | Information to make explicit | Purpose |
| --- | --- | --- |
| Reference assets and locks | Actual labels, subjects, purpose, preserved and editable dimensions; first/last frames versus ordinary references; editing footage versus regenerating; audio reuse versus voice reference | Prevent unwanted inheritance of backgrounds, poses, clothing, or sound |
| Overall concept and specifications | Subjects, setting, initial state, change, result, duration, aspect ratio, and shot format | Establish the whole video's goal before deciding how to shoot it |
| Action priorities | Essential movement quality, center of mass, gait, propulsion, ground contact, interactions, and transitions | Turn "agile," "powerful," or "skilled" into an executable process |
| Subjects and space | Stable names and traits, counts, structures, routes, relative positions, and changing states | Maintain identity, spatial continuity, and physical coherence |
| Camera plan | Operation and operator/platform, viewing priorities, shot sizes, pacing curve, clarity, and optical behavior | Give each shot a coherent camera logic |
| Shots or time segments | Start/end times, opening state, purpose, composition, camera, subject movement, triggers, results, and transitions | Implement global decisions as visible events |
| Sound events | Type, source, interval, character, synchronization, relative prominence, exact dialogue, and speakers | Make sound correspond to the action |
| Visible text, when needed | Exact wording, interval, screen position or surface, typographic hierarchy, entry/exit, and attachment | Specify how text appears and stays readable |
| Global visuals | Medium, style, light sources, palette, materials, depth of field, blur, grain, and exposure | Maintain the visual direction while allowing explicit local changes |
| Key constraints | Counts, repetitions, essential states, cut points, preserved dimensions, and necessary exclusions | Protect the core design with a small set of clear locks |

## Allocate time and manage complexity

Allocate time for events, reactions, necessary dialogue, and results before choosing the shot count. Give each shot one main action objective. A compound activity such as parkour can have internal phases without making the character stop after every obstacle.

Timecodes must cover the entire duration continuously from zero. Count each actual cut once and keep the cut points consistent with the shot count. Sound can overlap picture segments, but picture segments should not have unexplained gaps or overlaps.

Decimal-second event timing is sufficient for most work. If a task needs a frame-specific freeze, establish the frame rate and convert it rather than casually requesting "exactly three frames." Fine timing expresses intent, not guaranteed model precision.

When handoffs, liquids, crowds, complex backgrounds, and multidirectional camera work compete, simplify nonessential elements first. Shorten overlong dialogue or specify how it continues across cuts instead of forcing it into an impossible interval. An ending may remain in motion, settle naturally, or freeze according to the task; do not require a static final second by default.

## Separate stable definitions from changing states

Define stable appearances in the subject section and current states in the shots. A small internal state table can help:

| Time/shot | Position and orientation | Holding/contact | Change already completed | Next shot inherits |
| --- | --- | --- | --- | --- |
| Before a handoff | A outside the counter; B on the right | B presents the same object in both hands | No ownership transfer yet | A starts receiving it |
| After the handoff | Positions and action axis unchanged | A secures the object before B releases | A now holds it | A places it on the counter |

Show this table only when useful or requested. Check stable names alongside counts, damage, open/closed state, orientation, prop destinations, and persistent results.

## Turn camera planning into visible images

- **Who operates it, and from where:** handheld operator, stabilized rig, vehicle mount, FPV, dolly, crane, or virtual camera. Specify height, position relative to the subject, and stabilization. Platforms usually remain off screen.
- **Where attention goes:** the subject, target object, contact point, or result. Specify how attention transfers while preserving both environmental scale and readable action.
- **Why framing changes:** establish space, show full-body movement, or emphasize an expression or object. Camera travel, zoom, and focus changes each need a purpose.
- **How pacing develops:** coordinate subject and camera speeds, passing foreground, shot duration, editing, sound, and playback speed. A strong move needs a meaningful peak or reveal; a stable shot can still contain intense action.

For a live-action feel, describe how an event causes an operating reaction and recovery rather than applying uniform shake. Optical effects need a triggering light source, conditions, extent, and areas to keep clear. Equipment names do not replace visible descriptions.

## Two layouts

### Default: natural-language sections

The following is a writing skeleton, not a finished prompt. Replace its guidance with actual content and remove irrelevant sections. In both modes, timecode lines contain only the interval, without shot subtitles.

```text
[Reference assets]
Actual references and their roles; locks, permitted changes, and priorities.

[Core concept]
Duration, aspect ratio, shot format; who does what, where, and how it ends.

[Action performance and priorities]
How subjects generate force, move, interact, and complete actions.

[Subjects and space]
Stable names, appearances, counts, setting, route, and relative positions.

[Camera plan]
Operation, viewing priorities, shot sizes, pacing, optical and operating behavior.

[Shot progression]
0.0–3.0 seconds
Opening state; camera; action phases and internal timing; local sound/text; result.

3.0–6.0 seconds
Cut to new framing; inherited state; camera; action and result; transition.

[Sound and text]
Continuous ambience; key sound effects and dialogue intervals; exact text and display plan.

[Global visuals]
Lighting, style, palette, materials, and image treatment.

[Key constraints]
Counts, repetitions, cuts, identity and state locks, and necessary exclusions.
```

### Optional: structured plain text with field names

When the creator requests a technical layout or repeatedly iterates on the same structure, map information as follows:

| Field group | Content |
| --- | --- |
| global_caption | Overall concept, specifications, visuals, sound, and continuity overview |
| reference_bank | Subject, setting, and prop definitions; actual reference labels and control scope |
| shot_timeline | Time intervals, descriptions, camera work, subject motion, and inherited states |
| audio_event_timeline | Timed ambience, effects, music, and dialogue with sources |
| visible_text | Exact wording, intervals, and positions |
| generation_requirements | Counts, repetitions, cut points, and necessary constraints |

This is an optional organizational mapping, not an API request format. Do not require a particular colon spacing, fixed pipe separators, English-only prompts, a specific opening phrase for every shot, or the repetition of every appearance detail. The final text must remain readable, self-contained, and consistent. API parameters are a separate layer from prompt layout.
