# Kaggle GPU test: SDXL + IP-Adapter Plus, character from the owner's reference -> new poses on white background
import subprocess, sys, time
subprocess.run([sys.executable, "-m", "pip", "install", "-q", "diffusers>=0.31", "transformers", "accelerate"], check=True)
import torch
from diffusers import StableDiffusionXLPipeline
from diffusers.utils import load_image
from transformers import CLIPVisionModelWithProjection

enc = CLIPVisionModelWithProjection.from_pretrained("h94/IP-Adapter", subfolder="models/image_encoder",
                                                    torch_dtype=torch.float16)
pipe = StableDiffusionXLPipeline.from_pretrained("stabilityai/stable-diffusion-xl-base-1.0", image_encoder=enc,
                                                 torch_dtype=torch.float16, variant="fp16").to("cuda")
pipe.load_ip_adapter("h94/IP-Adapter", subfolder="sdxl_models", weight_name="ip-adapter-plus_sdxl_vit-h.safetensors")
pipe.set_ip_adapter_scale(0.6)
NEG = "photo, realistic, ugly, deformed, extra limbs, blurry, text, watermark, scary"
STY = "3d animated movie character, pixar style render, cute chibi proportions, big expressive eyes, soft lighting, vibrant colors, full body, plain white background"
jobs = [
    ("alex", "a cheerful boy with messy curly brown hair, red hoodie over white t-shirt, dark grey cargo pants, red and white sneakers, jumping with joy, arms up"),
    ("alex", "a cheerful boy with messy curly brown hair, red hoodie over white t-shirt, dark grey cargo pants, red and white sneakers, waving hello, big smile"),
    ("lily", "a happy girl with long wavy brown hair and pink hair clip, pink hoodie, light blue jeans, pink sneakers, pointing forward excitedly"),
    ("buddy", "a cute orange and white corgi puppy with red collar and gold tag, running happily, tongue out"),
    ("robo", "a small cute white and blue robot with black screen face and glowing cyan happy eyes, waving"),
]
for i, (ref, prompt) in enumerate(jobs):
    t = time.time()
    img = pipe(prompt=f"{prompt}, {STY}", negative_prompt=NEG, ip_adapter_image=load_image(f"inputs/{ref}.png"),
               num_inference_steps=30, guidance_scale=6.0, width=832, height=1216,
               generator=torch.Generator("cuda").manual_seed(100 + i)).images[0]
    img.save(f"t{i}_{ref}.png")
    print(i, ref, round(time.time() - t, 1), "s", flush=True)
