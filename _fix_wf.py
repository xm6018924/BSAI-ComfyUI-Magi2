import json, os, shutil

BASE = r"C:\BSAI\ComfyUI-BSAI_pro_v36_lig\ComfyUI\custom_nodes\BSAI-ComfyUI-Magi2\workflows"
USERWF = r"C:\BSAI\ComfyUI-BSAI_pro_v36_lig\ComfyUI\user\default\workflows"

PROMPT = ("A rainy neon street at night, cinematic, shallow depth of field. "
          "A woman in a yellow raincoat walks toward the camera under a transparent umbrella. "
          "0-4s: she walks past glowing shop signs, reflections shimmering on the wet pavement. "
          "4-7s: she stops and looks up at the sky. "
          "7-10s: she smiles and says \"Finally, the rain.\" "
          "Sound: steady rain drumming on the umbrella, distant traffic, her soft clear voice.")


def fix(path, steps):
    with open(path, "r", encoding="utf-8") as f:
        wf = json.load(f)
    for n in wf["nodes"]:
        t = n["type"]
        if t == "BSAI_Magi2_Preview":
            # 13 项完整: prompt, resolution, steps, seed, control_after_generate,
            # wanGP_dir, free_vram_first, video_length, guidance,
            # audio_guidance, flow_shift, output_dir, profile
            n["widgets_values"] = [PROMPT, "896x512", steps, 42, "fixed", "", True,
                                   125, 5.0, 7.0, 7.0, "", 4]
        elif t == "BSAI_Magi2_Refiner":
            # 12 项完整: preview_video, prompt, wanGP_dir, free_vram_first,
            # steps, seed, control, resolution, guidance, flow_shift,
            # output_dir, profile
            n["widgets_values"] = ["", PROMPT, "", True, 5, 42, "fixed",
                                   "1920x1088", 2.0, 5.0, "", 4]
        n.pop("widgets_values_named", None)

    with open(path, "w", encoding="utf-8") as f:
        json.dump(wf, f, ensure_ascii=False, indent=2)
    return wf


for fname, steps in [("BSAI_Magi2_两段式_1080p.json", 100),
                     ("BSAI_Magi2_快速验证_12步.json", 12)]:
    p = os.path.join(BASE, fname)
    wf = fix(p, steps)
    print(f"\n=== {fname} ===")
    for n in wf["nodes"]:
        vals = n.get("widgets_values", [])
        shown = [v[:18] + "..." if isinstance(v, str) and len(v) > 22 else repr(v) for v in vals]
        print(f"  {n['type']:<24} {len(vals):>2} 项: " + " | ".join(shown))
    # 同步到用户工作流目录
    os.makedirs(USERWF, exist_ok=True)
    shutil.copy2(p, os.path.join(USERWF, fname))
    print(f"  -> 已同步 {os.path.join(USERWF, fname)}")
