import json, urllib.request, os

GEN = r"C:\BSAI\ComfyUI-BSAI_pro_v36_lig\WanGP\comfy_magi2_generated.json"
with open(GEN, "r", encoding="utf-8") as f:
    cfg = json.load(f)

prompt = cfg["prompt"]
print(f"prompt 字符数: {len(prompt)}  换行数: {prompt.count(chr(10))}")
print("首行:", prompt.split("\n")[0][:80])

payload = {
    "prompt": {
        "2": {
            "class_type": "BSAI_Magi2_Preview",
            "inputs": {
                "prompt": prompt,
                "resolution": "896x512",
                "steps": 100,
                "seed": 42,
                "wanGP_dir": "",
                "free_vram_first": True,
                "video_length": 125,
                "guidance": 5.0,
                "audio_guidance": 7.0,
                "flow_shift": 7.0,
                "output_dir": "",
                "profile": 4,
            },
        },
        "3": {
            "class_type": "BSAI_Magi2_Refiner",
            "inputs": {
                "preview_video_in": ["2", 1],
                "preview_video": "",
                "prompt": prompt,
                "wanGP_dir": "",
                "free_vram_first": True,
                "steps": 5,
                "seed": 42,
                "resolution": "1920x1088",
                "guidance": 2.0,
                "flow_shift": 5.0,
                "output_dir": "",
                "profile": 4,
            },
        },
        "4": {
            "class_type": "SaveVideo",
            "inputs": {
                "video": ["3", 0],
                "filename_prefix": "magi2/magi2_story",
                "format": "auto",
                "codec": "auto",
            },
        },
    },
    "client_id": "magi2-formal-render",
}

body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
req = urllib.request.Request(
    "http://127.0.0.1:8181/prompt",
    data=body,
    headers={"Content-Type": "application/json"},
    method="POST",
)
try:
    with urllib.request.urlopen(req, timeout=60) as r:
        resp = json.loads(r.read().decode("utf-8"))
    print("\n提交成功:")
    print(json.dumps(resp, ensure_ascii=False, indent=2))
    pid = resp.get("prompt_id")
    if pid:
        with open(os.path.join(os.environ["TEMP"], "magi2_formal_pid.txt"), "w") as f:
            f.write(pid)
        print(f"\nprompt_id = {pid}")
except urllib.error.HTTPError as e:
    print("\nHTTP 错误:", e.code)
    print(e.read().decode("utf-8", "replace")[:3000])
