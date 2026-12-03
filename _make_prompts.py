# -*- coding: utf-8 -*-
"""把两个 30 秒脚本切成 10 秒片段，生成 6 条 Magi2 prompt。"""
import json, os

OUT = r"C:\BSAI\ComfyUI-BSAI_pro_v36_lig\ComfyUI\custom_nodes\BSAI-ComfyUI-Magi2\_prompts_batch.json"

STYLE_A = (
    "Photorealistic 3D racing commercial. Black low-key lighting, cyber neon tunnel, "
    "red-green complementary lighting, volumetric fog, wet-ground reflections, ray tracing, "
    "long-exposure light trails, radial motion blur, chromatic aberration, glitch flash frames. "
    "STRICT SUBJECT LOCK: exactly one race car with ivory white, vermilion red and deep purple livery, "
    "mechanical suspension, bronze brake calipers, center-lock wheels, cooling vents, "
    "carbon-fiber front and rear wings and diffuser; exactly one driver in a matching ivory white, "
    "vermilion red and deep purple racing suit, full-face helmet with gold visor, gloves, racing shoes. "
    "No other car, no other driver, no spectators, no temporary props in any shot. "
    "AUDIO: tense cinematic BGM rising with the action rhythm, engine roar, tire screech, wind rush, "
    "mechanical servo clicks, glitch stutter bursts synced to the flash frames."
)

STYLE_B = (
    "Photorealistic winter city chase, premium action-film cinematography, natural winter afternoon "
    "near sunset, 4K HDR richness, cold-blue snow, wet black tire tracks, warm gold reflections on glass "
    "facades. STRICT SUBJECT LOCK: one adult woman, dark grey pattern-free logo-free slim long-sleeve cropped "
    "athletic top with crew neck and hem above the waistline, mid-blue high-waist slim full-length jeans with no rips, "
    "white-grey low-top sneakers, black snug knee pads, black elbow pads, black full-finger gloves, "
    "no coat, no backpack, no scarf, no sunglasses. She rides one silver-grey wide-body snowboard with black base "
    "and slightly upturned nose, two black bindings, regular stance with left foot forward, and two compact "
    "metallic-grey rocket boosters with dark rearward nozzles mounted symmetrically at the tail. "
    "Full normal speed, no slow motion, no speed ramps. The environment never freezes: vehicles keep moving, "
    "wheels keep turning, pedestrians react and step back, snow mist drifts on inertia. "
    "AUDIO: no music, no narration. Continuous edge scrape on snow, tire roar, wind, approaching sirens, "
    "short breathing, heavy landing thuds, snow spray hiss."
)

A = [
    # ---------- A1: 0-10s ----------
    ("A1_race_00_10", STYLE_A + " SHOT LIST for this 10 second clip, in order: "
     "1) 0.0-2.3s dark infinite studio, symmetrical top-down view from front-above at 50-70mm, "
     "camera slowly pulls back and rises, the race car sits centered and perfectly still, cyan-white rim light "
     "gradually ignites along the nose, suspension and front wing while the background stays deep black. "
     "2) 2.3-2.7s near-vertical top view at 24-35mm, camera drops fast and rotates clockwise, car now diagonal, "
     "wet grainy reflections sweep across the body, hard cut mid-action. "
     "3) 2.7-3.3s low-side macro at 85-100mm, camera whips at high speed from the front wing to the front wheel "
     "and closes in, focus locks on the center-lock wheel, brake disc and bronze caliper, background blurs out. "
     "4) 3.3-4.3s directly rear symmetrical low angle at 35-50mm, camera pulls back slowly as rear wing, suspension "
     "and diffuser are revealed layer by layer, cyan-white highlights intercut with negative, overexposed and "
     "black-frame glitch flickers. "
     "5) 4.3-4.7s neon high-speed tunnel, 24-28mm ground-level rear chase, camera follows at high speed as the car "
     "accelerates, red taillights reflect on the wet road, strong motion blur on the rear, camera shakes intensely. "
     "6) 4.7-5.1s 14-18mm POV rushing along the central vanishing point with slight roll, red and green beams stretch "
     "into long trails, volumetric fog parts to both sides, a light-trail match cut completes the transition, "
     "camera shakes intensely. "
     "7) 5.1-6.1s 50-70mm low side view tracking parallel to the car at high speed, car stays centered, tires spin "
     "furiously, neon background streaks horizontally, residual color trails at the start. "
     "8) 6.1-6.3s the car's side shows continuous red-green inversion, outline ghosting and overexposed flash frames, "
     "image twitches for about 5 frames, a glitch flash-cut drives into the close-up. "
     "9) 6.3-8.3s 70-100mm body close-up, camera slides slowly from rear to front along the sidepod and pushes in, "
     "cooling vents, service panels, rivets and carbon-fiber texture pass in sequence, colored highlights flow "
     "across the paint, camera shakes intensely. "
     "10) 8.3-8.6s the car silhouette, white backlight, red taillights and dark garage flash in succession, black "
     "frames alternate with overexposed frames, a glitch flash-cut drives into the pit garage. "
     "11) 8.6-10.0s wide master of the wet-floor pit garage at 28-35mm, camera slowly pushes in and arcs right, "
     "car sits center-left, overhead lights form a frame, red signal lights and wet-floor reflections stretch far."),

    # ---------- A2: 10-20s ----------
    ("A2_race_10_20", STYLE_A + " SHOT LIST for this 10 second clip, in order: "
     "1) 0.0-1.6s continue the wide master of the wet-floor pit garage at 28-35mm, camera keeps pushing in and "
     "arcing right around the car, overhead lights form a harsh frame, red signal lights glow, wet-floor "
     "reflections stretch continuously beneath the car. "
     "2) 1.6-2.0s 85-100mm close-up of the start lights, camera pushes in slightly, two rows of red lights ignite "
     "one by one then cut out instantly, hard cut on blackout. "
     "3) 2.0-2.7s 70-85mm shallow-depth close-up, camera tracks across the driver's helmet and pushes in slowly, "
     "red, cyan and green neon slide across the gold visor, a green flare wipes the lens to complete an occlusion cut. "
     "4) 2.7-4.4s 20-24mm ultra-low frontal view, camera retreats at high speed ahead of the car, the car closes in "
     "along the central axis, front wing and tires stay symmetrical, tunnel light walls burst backward, "
     "camera shakes intensely. "
     "5) 4.4-5.4s 35-50mm high rear three-quarter view, camera tracks parallel with a slight clockwise roll, the car "
     "slashes diagonally across the frame, background light walls stretch into horizontal red-green bands. "
     "6) 5.4-8.0s 50-85mm tight on the car, camera slides from the front side along the body to the cockpit and orbits "
     "to the driver's side, body reflections shift green to red to blue, driver holds a locked driving posture, "
     "camera shakes intensely. "
     "7) 8.0-9.3s 14-18mm cockpit POV, camera races forward with the car, the Halo forms an overhead frame, road and "
     "neon light walls rush at the lens, high-frequency chassis vibration and slight yaw, camera shakes intensely. "
     "8) 9.3-10.0s 16-20mm onboard side view, camera hugs the sidepod charging forward with a Dutch-angle roll, the "
     "car fills the lower right, light walls whip past on the left, camera shakes intensely."),

    # ---------- A3: 20-30s ----------
    ("A3_race_20_30", STYLE_A + " SHOT LIST for this 10 second clip, in order: "
     "1) 0.0-0.5s 85-100mm pedal macro, camera pushes in slightly and rack-focuses, the driver's right foot snaps "
     "the throttle down, mechanical linkages move in sync, car vibration feeds into the frame. "
     "2) 0.5-1.1s 70-100mm digital dash close-up, camera pushes up and right, speed numbers climb continuously from "
     "260 to 323, the green frame and red alert bar tremble with the vibration. "
     "3) 1.1-2.9s 50-70mm high oblique-down tracking, camera moves parallel to the car at high speed slightly ahead, "
     "the car tears along the track, signboards and structures repeatedly sweep the foreground as continuous wipe "
     "transitions, camera shakes intensely. "
     "4) 2.9-7.0s 24-35mm continuous long take with no cut midway, camera pushes from the full front of the car toward "
     "the cockpit then orbits clockwise to the right side of the driver's helmet, the car races at high speed, neon "
     "reflections rotate across the gold visor, speed and shake rise gradually. "
     "5) 7.0-8.0s 14mm fisheye feel, camera spins fast around the Halo and driver, whips out and pulls back, light "
     "bands form a vortex, single black frames, overexposed white frames and radial blur intersperse, the car's front "
     "briefly returns at the end. "
     "6) 8.0-10.0s teal particle background, the title text \"MAGI-2 is launching soon\" appears centered, camera "
     "pushes in slowly with a slight drift, a horizontal lens flare sweeps across the title, glow, chromatic "
     "aberration and electronic flicker gradually converge."),
]

B = [
    # ---------- B1: 0-10s ----------
    ("B1_chase_00_10", STYLE_B + " SHOT LIST for this 10 second clip, five continuous shots of 2 seconds each, "
     "cut only on the action with no dissolve and no flash: "
     "1) 0.0-2.0s ultra-low-angle front-quarter close shot about 20 cm off the ground, the woman is already at top "
     "speed skimming a snow groove beside a bus wheel, at 0.3s the board nose slices through crumbled snow, at 0.8s "
     "the bus's right wheel throws a sheet of slush and she flexes her knees to steady the board, at 1.3s she begins "
     "carving left, the tail whipping out a long thin ribbon of snow; the bus wheel recedes fast in the near field, a "
     "distant yellow taxi anchors the next position. "
     "2) 2.0-4.0s high oblique-down wide shot tracked from floor height, she continues the same left carve between the "
     "bus and a taxi nosing slowly outward, the gap narrows, at 2.6s she drops her shoulder and tucks her elbows to "
     "sweep past the hood on a continuous arc, a pedestrian about to step off the curb pulls his foot back, at 3.6s "
     "she straightens and begins turning her head back; a traffic-light pole sweeps the foreground fast without "
     "covering the key dodge. "
     "3) 4.0-6.0s tight front-quarter medium close-up tracking shot, she finishes the head-turn with her face in sharp "
     "focus, two police cars press over the snow grooves behind with light bars flashing on wet bodywork, at 4.6s her "
     "brow tightens and she snaps her gaze forward, at 5.0s both knees drop and her torso pitches forward, from 5.2 to "
     "5.6s the twin tail boosters fire one synchronized short burst then shut off, hair and fabric pull rearward and "
     "the tail churns up thick snow mist. "
     "4) 6.0-8.0s axle-height side wide shot tracking laterally, she charges a compact roadside snowbank while a small "
     "car slowly crosses the intersection ahead, at 6.8s she compresses both legs, at 7.1s the slope launches the board "
     "off the ground, she tucks her knees and lifts the base over the car's roof with hips stable and arms opening for "
     "control, by 8.0s she has passed mid-roof and begun descending; the car hood sweeps the foreground but never "
     "blocks the airborne phase. "
     "5) 8.0-10.0s low frontal medium-wide with the camera retreating fast, at 8.3s the board touches down and her "
     "knees, hips and waist compress together, the deck flexes and rebounds and loose snow blasts out to both sides, at "
     "8.9s her eyes swing to the market entrance, at 9.2s she begins carving right with the tail dragging a continuous "
     "arc of snow, the car driver behind looks up at her."),

    # ---------- B2: 10-20s ----------
    ("B2_chase_10_20", STYLE_B + " SHOT LIST for this 10 second clip, five continuous shots of 2 seconds each, "
     "cut only on the action: "
     "1) 10.0-12.0s high oblique-down extreme wide moving along the route, she completes the right turn into the market "
     "entrance, a vendor pulls his cart in beside the stall on the left while pedestrians stop to clear the snow lane "
     "on the right, she reads a short bank formed by the plow pile and takes off at 10.5s clearing a low open-top "
     "stall counter, gloves and knees touch nothing, paper bags flutter in the airflow, at 11.6s she drops into the "
     "empty snow lane behind the stall and flexes to absorb, immediately eyeing the low scaffolding ahead. "
     "2) 12.0-14.0s head-on low-angle medium shot retreating fast, she presses her body lower with chest near her "
     "thighs and arms tucked, from 12.7 to 13.1s she passes at high speed beneath the crossbeam which sweeps just over "
     "her head with clear clearance, her face briefly at frame center tense and focused, at 13.3s she starts rising "
     "while pre-carving to load the corner ahead. "
     "3) 14.0-16.0s low full-body shot outside the railing using truck left plus pan right, she holds the skid burning "
     "speed in a long snow trail then carves around the street corner with the tail sweeping a fan of snow, at 14.7s "
     "her left hand briefly braces the railing corner post without carrying the turning load, at 15.1s shoulder, hips "
     "and nose align onto the new street in order, at 15.6s the skid ends and she accelerates out along the board length. "
     "4) 16.0-18.0s top-down extreme wide tracking fast forward, she enters a narrow market side alley, a bicycle rolls "
     "slowly out from the right while a cart of cardboard boxes is pulled in on the left, she carves continuously "
     "through the gap already forming between them, at 17.2s a slow snowplow shoves thick snow to block the side branch "
     "and she instantly abandons it for the straight lane, behind the alley mouth the two police cars are forced to "
     "slow by a delivery van and the narrow lane. "
     "5) 18.0-20.0s frontal telephoto medium-wide with the camera dollying back along the bank shoulder, she hits the "
     "open stretch where three small cars are parked side by side behind a large compacted snowbank with a clearly "
     "empty snow landing strip beyond, she scans bank top, roofs then landing zone in order, at 18.6 to 19.1s the twin "
     "tail boosters fire in sync then shut off with thick snow curling backward, at 19.4s the board charges up the bank "
     "and the slope lifts her body as her legs compress for takeoff."),

    # ---------- B3: 20-30s ----------
    ("B3_chase_20_30", STYLE_B + " SHOT LIST for this 10 second clip, five continuous shots of 2 seconds each, "
     "cut only on the action: "
     "1) 20.0-22.0s side-high long shot tracking laterally, she keeps charging and at 20.4s leaves the bank top in a "
     "parabola over the three parked cars with the board tucked beneath her and nose slightly above tail, over the "
     "rooftops her hips and legs make small posture adjustments without tumbling or changing course, at 21.7s she looks "
     "to the landing zone and begins extending her legs, at 22.0s the board is close to the strip; rooftops pass "
     "quickly in real time, a near lamp post sweeps the frame edge, the police cars have just emerged from the alley far behind. "
     "2) 22.0-24.0s ultra-low front-quarter full-body with the camera retreating to catch the landing, at 22.1s the "
     "board lands tail first then the whole base loads, knees and waist compress hard, the deck flexes and rebounds and "
     "snow blasts out both sides, a brief controlled skid sways her shoulder then she drives her weight back down, at "
     "22.9s she looks to the building corner and at 23.2s cuts into the side street on a continuous arc, by 23.7s she "
     "is fully gone behind the corner leaving only the arced snow track and spreading snow curtain. "
     "3) 24.0-26.0s low extreme wide beside the snowbank, the two police cars enter from behind already braking, the "
     "first completes its braking stretch before the bank and the second stops staggered behind it with real braking "
     "pitch but full control and no collision, at 24.8s both are stopped and the first officer pushes his door open, one "
     "foot sinking into snow, gripping the door to rise as the second car's door opens after; her arced snow track runs "
     "from behind the bank toward the empty corner and the light bars illuminate unsettled snow grains. "
     "4) 26.0-28.0s two-shot medium, the first officer keeps looking up the empty street with shoulder and trouser cuff "
     "wet with snowmelt, shaking his head slowly, from 26.4 to 27.4s he says clearly in English on camera: \"She's too "
     "fast.\" The second officer catching his breath at the rear car follows the snow track with his eyes then leans on "
     "the car and gives up the chase; only this one English line, no other dialogue, no subtitles. "
     "5) 28.0-30.0s close side-rear medium tracking shot that gradually slows into a wide, she still glides fast along "
     "the snow-covered street behind the buildings on existing momentum with boosters off, at 28.2s she glances back "
     "briefly to confirm no pursuit, at 28.7s she looks forward again with shoulders relaxing without slowing and the "
     "board carves lightly along the wheel tracks skirting a parked snow-removal rig, at 29.3s she enters the depth of "
     "the sunset-lit street with gold reflections sweeping the glass facades and her snow mist backlit, at 30.0s she is "
     "still advancing in the distance and the shot ends directly with no freeze frame and no fade."),
]

items = []
for name, p in A + B:
    items.append({
        "name": name,
        "prompt": p,
        "video_length": 125,
        "steps": 100,
        "seed": 42,
        "resolution": "896x512",
        "refiner_resolution": "1920x1088",
    })

with open(OUT, "w", encoding="utf-8") as f:
    json.dump(items, f, ensure_ascii=False, indent=2)

print(f"生成 {len(items)} 条 prompt -> {OUT}")
for it in items:
    print(f"  {it['name']:<20} {len(it['prompt']):>5} 字符")
