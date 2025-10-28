#!/usr/bin/env python3
# build_segments.py
# 将每张 slide PNG 与对应的旁白片段对齐，生成多个短视频段，然后合并
# 依赖：ffmpeg, pip install pydub

import os
import json
import argparse
import subprocess
from pydub import AudioSegment

parser = argparse.ArgumentParser()
parser.add_argument('--png-dir', required=True, help='Directory containing slide PNGs')
parser.add_argument('--timing', required=True, help='JSON timing file (list of {"file":"slide01.png","duration":10})')
parser.add_argument('--audio', required=True, help='Full narration audio file (e.g. voice.mp3)')
parser.add_argument('--outdir', required=True, help='Output directory for segments and final files')
args = parser.parse_args()

os.makedirs(args.outdir, exist_ok=True)
segdir = os.path.join(args.outdir, 'segments')
os.makedirs(segdir, exist_ok=True)
png_dir = args.png_dir

with open(args.timing, 'r', encoding='utf-8') as f:
    timing = json.load(f)

audio = AudioSegment.from_file(args.audio)
pos_ms = 0

for idx, item in enumerate(timing, start=1):
    png_name = item.get('file')
    if not png_name:
        raise SystemExit(f"Timing item {idx} missing 'file' field")
    png_path = os.path.join(png_dir, png_name)
    if not os.path.isfile(png_path):
        raise SystemExit(f"PNG not found: {png_path}")

    duration = float(item.get('duration', 10))
    seg_audio_ms = int(duration * 1000)
    seg_audio = audio[pos_ms:pos_ms + seg_audio_ms]
    seg_audio_path = os.path.join(segdir, f'segment_{idx:02d}.mp3')
    seg_audio.export(seg_audio_path, format='mp3')

    out_video = os.path.join(segdir, f'segment_{idx:02d}.mp4')
    cmd = [
        'ffmpeg', '-y',
        '-loop', '1', '-i', png_path,
        '-i', seg_audio_path,
        '-c:v', 'libx264', '-tune', 'stillimage',
        '-c:a', 'aac', '-b:a', '128k',
        '-pix_fmt', 'yuv420p',
        '-shortest',
        '-vf', 'scale=1920:1080',
        '-t', str(duration),
        out_video
    ]
    print("Running:", " ".join(cmd))
    subprocess.check_call(cmd)
    pos_ms += seg_audio_ms

# create inputs.txt for concat
inputs_txt = os.path.join(args.outdir, 'inputs.txt')
with open(inputs_txt, 'w', encoding='utf-8') as f:
    for idx in range(1, len(timing) + 1):
        f.write(f"file 'segments/segment_{idx:02d}.mp4'\n")

print("Segments created in", segdir)
print("Concat list written to", inputs_txt)