"""Kaggle GPU job: render the Tiny Explorers scene-art library once, using the trained LoRA.

Inputs (via kaggle_run.py --files): pytorch_lora_weights.safetensors from the train_lora.py run's
lora/ directory. Generates full "scene" illustrations - characters already composited into a world,
exactly the format that worked well in the LoRA test (test_4/test_5 in the training run): no
cutout/segmentation step needed.

Output: library/*.png + library/manifest.json (list of {"file","tags"}), downloaded straight into
channels/kids/branding/library/ by the caller.
"""
import itertools
import json
import os
import subprocess
import sys
from pathlib import Path

subprocess.run(f"{sys.executable} -m pip install -q diffusers transformers accelerate safetensors peft", shell=True, check=True)
# Kaggle's preinstalled torchao (0.10.0) makes peft's LoRA injection raise ImportError even though torchao
# itself is unused here - remove it so peft's availability check just returns False instead of crashing.
subprocess.run(f"{sys.executable} -m pip uninstall -y -q torchao", shell=True, check=True)
import torch
from diffusers import AutoencoderKL, StableDiffusionXLPipeline

DESC = {
    "alex": "alextx boy, messy curly brown hair, big brown eyes, red hoodie over white t-shirt, dark grey cargo pants, red and white sneakers",
    "lily": "lilytx girl, long wavy brown hair, pink hair clip, big brown eyes, pink hoodie, light blue jeans, pink sneakers",
    "buddy": "buddytx corgi puppy, orange and white fur, big ears, red collar with gold paw tag",
    "robo": "robotx little robot, white and blue body, black screen face, glowing cyan smiling eyes, antennas",
}
STYLE = "3d cartoon character, pixar style, kids animation, bright colors"
NEG = "photo, realistic, ugly, deformed, extra limbs, extra fingers, blurry, text, watermark, logo, scary, dark, collage, multiple panels"

WORLDS = {
    "forest": "a sunny magical forest with giant trees and a treehouse",
    "castle": "a colorful fairytale castle on a green hill",
    "space": "the moon's surface with stars, planets and a red rocket",
    "dinoland": "a lush prehistoric valley with a volcano in the distance",
    "candy": "a candy land with lollipop trees and a pink castle",
}
MOODS = ["happy and laughing", "curious, looking around", "surprised, mouth open", "a little worried",
         "sleepy, yawning", "excited, jumping"]

vae = AutoencoderKL.from_pretrained("madebyollin/sdxl-vae-fp16-fix", torch_dtype=torch.float16)
pipe = StableDiffusionXLPipeline.from_pretrained("stabilityai/stable-diffusion-xl-base-1.0", vae=vae,
                                                 torch_dtype=torch.float16, variant="fp16").to("cuda")
pipe.load_lora_weights("inputs", weight_name="pytorch_lora_weights.safetensors")

Path("library").mkdir(exist_ok=True)
manifest = []
seed = 0


def gen(prompt, tags, w=1344, h=768):
    global seed
    seed += 1
    img = pipe(prompt=prompt, negative_prompt=NEG, num_inference_steps=30, guidance_scale=6.5, width=w, height=h,
               generator=torch.Generator("cuda").manual_seed(seed)).images[0]
    fn = f"{'_'.join(tags)}_{seed:03d}.png"
    img.save(Path("library") / fn)
    manifest.append({"file": fn, "tags": tags})
    print(fn, flush=True)


CHAR_SETS = [["alex"], ["lily"], ["buddy"], ["robo"], ["alex", "lily"], ["alex", "buddy"], ["lily", "robo"],
             ["alex", "lily", "buddy", "robo"]]

for world, world_desc in WORLDS.items():
    for chars in CHAR_SETS:
        for mood in MOODS[:3] if len(chars) > 1 else MOODS:  # fewer per group shot, budget-conscious
            who = " and ".join(DESC[c] for c in chars)
            prompt = f"{who}, {mood}, in {world_desc}, wide shot, {STYLE}"
            gen(prompt, chars + [world, mood.split(",")[0].split()[0]])

json.dump(manifest, open("library/manifest.json", "w"), ensure_ascii=False, indent=1)
print(len(manifest), "scenes generated", flush=True)
