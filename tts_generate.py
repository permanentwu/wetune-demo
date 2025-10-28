#!/usr/bin/env python3
# tts_generate.py
# 使用 gTTS 将 narration.txt 转为 voice.mp3
# 依赖：pip install gTTS pydub

import argparse
from gtts import gTTS

parser = argparse.ArgumentParser()
parser.add_argument('--text-file', required=True, help='Path to narration text file')
parser.add_argument('--lang', default='zh-cn', help='Language for TTS (default zh-cn)')
parser.add_argument('--out', default='voice.mp3', help='Output audio file')
args = parser.parse_args()

with open(args.text_file, 'r', encoding='utf-8') as f:
    txt = f.read().strip()

if not txt:
    raise SystemExit("Error: narration text is empty")

tts = gTTS(txt, lang=args.lang)
tts.save(args.out)
print("Saved", args.out)