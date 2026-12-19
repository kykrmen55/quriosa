# Kaggle GPU job: train one SDXL LoRA with the 4 Tiny Explorers characters from the owner's reference sheets,
# then render test images. Inputs (embedded by kaggle_run.py): inputs/sheet1.webp, inputs/sheet2.webp, inputs/crops.json
import json, os, subprocess, sys, time
from pathlib import Path

def sh(cmd):
    print("$", cmd[:160], flush=True)
    subprocess.run(cmd, shell=True, check=True)

sh(f"{sys.executable} -m pip install -q git+https://github.com/huggingface/diffusers peft bitsandbytes accelerate transformers datasets")
# Kaggle's preinstalled torchao (0.10.0) makes peft's LoRA injection raise ImportError even though torchao
# itself is unused here - remove it so peft's availability check just returns False instead of crashing.
sh(f"{sys.executable} -m pip uninstall -y -q torchao")
sh("wget -q -O train_lora.py https://raw.githubusercontent.com/huggingface/diffusers/main/examples/text_to_image/train_text_to_image_lora_sdxl.py")

import torch
from PIL import Image, ImageOps
from transformers import Swin2SRForImageSuperResolution, Swin2SRImageProcessor

DESC = {
    "alex": "alextx boy, messy curly brown hair, big brown eyes, red hoodie over white t-shirt, dark grey cargo pants, red and white sneakers",
    "lily": "lilytx girl, long wavy brown hair, pink hair clip, big brown eyes, pink hoodie, light blue jeans, pink sneakers",
    "buddy": "buddytx corgi puppy, orange and white fur, big ears, red collar with gold paw tag",
    "robo": "robotx little robot, white and blue body, black screen face, glowing cyan smiling eyes, antennas",
}
STYLE = "3d cartoon character, pixar style, kids animation, bright colors"

sheets = {k: Image.open(f"inputs/{k}.webp").convert("RGB") for k in ("sheet1", "sheet2")}
crops = json.load(open("inputs/crops.json"))
proc = Swin2SRImageProcessor.from_pretrained("caidas/swin2SR-realworld-sr-x4-64-bsrgan-psnr")
sr = Swin2SRForImageSuperResolution.from_pretrained("caidas/swin2SR-realworld-sr-x4-64-bsrgan-psnr").half().cuda()

def upscale(im):
    with torch.no_grad():
        x = proc(im, return_tensors="pt").pixel_values.half().cuda()
        y = sr(pixel_values=x).reconstruction[0].float().clamp(0, 1).permute(1, 2, 0).cpu().numpy()
    out = Image.fromarray((y * 255).astype("uint8"))
    return out.crop((0, 0, im.width * 4, im.height * 4))

data = Path("data"); data.mkdir(exist_ok=True)
meta = []
for ch, lst in crops.items():
    for i, (s, box, pose) in enumerate(lst):
        im = upscale(sheets[s].crop(tuple(box)))
        side = max(im.size)
        bg = im.resize((1, 1)).getpixel((0, 0))  # average colour as padding
        sq = Image.new("RGB", (side, side), tuple(min(255, c + 30) for c in bg))
        sq.paste(im, ((side - im.width) // 2, (side - im.height) // 2))
        sq = sq.resize((1024, 1024), Image.LANCZOS)
        fn = f"{ch}_{i:02d}.png"
        sq.save(data / fn)
        meta.append({"file_name": fn, "text": f"{DESC[ch]}, {pose}, {STYLE}"})
with open(data / "metadata.jsonl", "w") as f:
    for m in meta:
        f.write(json.dumps(m) + "\n")
print(len(meta), "training images", flush=True)
del sr; torch.cuda.empty_cache()

STEPS = int(os.environ.get("STEPS", "1600"))
t = time.time()
sh("accelerate launch --mixed_precision=fp16 --num_processes=1 train_lora.py "
   "--pretrained_model_name_or_path=stabilityai/stable-diffusion-xl-base-1.0 "
   "--pretrained_vae_model_name_or_path=madebyollin/sdxl-vae-fp16-fix "
   "--train_data_dir=data --caption_column=text --resolution=1024 --random_flip "
   "--train_batch_size=1 --gradient_accumulation_steps=1 --gradient_checkpointing --use_8bit_adam "
   f"--max_train_steps={STEPS} --learning_rate=1e-4 --lr_scheduler=constant --lr_warmup_steps=0 "
   "--rank=32 --mixed_precision=fp16 --checkpointing_steps=100000 --output_dir=lora --seed=42 "
   "--dataloader_num_workers=2")
print("training took", round((time.time() - t) / 60), "min", flush=True)

from diffusers import StableDiffusionXLPipeline, AutoencoderKL
vae = AutoencoderKL.from_pretrained("madebyollin/sdxl-vae-fp16-fix", torch_dtype=torch.float16)
pipe = StableDiffusionXLPipeline.from_pretrained("stabilityai/stable-diffusion-xl-base-1.0", vae=vae,
                                                 torch_dtype=torch.float16, variant="fp16").to("cuda")
pipe.load_lora_weights("lora")
NEG = "photo, realistic, ugly, deformed, extra limbs, extra fingers, blurry, text, watermark, scary, dark"
tests = [
    f"{DESC['alex']}, jumping with joy, both arms up, full body, plain white background, {STYLE}",
    f"{DESC['lily']}, waving hello, full body, plain white background, {STYLE}",
    f"{DESC['buddy']}, running happily, tongue out, full body, plain white background, {STYLE}",
    f"{DESC['robo']}, waving, full body, plain white background, {STYLE}",
    f"{DESC['alex']} and {DESC['lily']} and {DESC['buddy']} standing in a magical forest with a treehouse, wide shot, {STYLE}",
    f"{DESC['robo']} and {DESC['buddy']} on the moon next to a red and white rocket, stars, wide shot, {STYLE}",
]
for i, p in enumerate(tests):
    w, h = (1344, 768) if i >= 4 else (832, 1216)
    img = pipe(prompt=p, negative_prompt=NEG, num_inference_steps=30, guidance_scale=6.5, width=w, height=h,
               generator=torch.Generator("cuda").manual_seed(7 + i)).images[0]
    img.save(f"test_{i}.png")
    print("test", i, flush=True)
os.system("rm -rf data train_lora.py")
