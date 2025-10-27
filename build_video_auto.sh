#!/usr/bin/env bash
# build_video_auto.sh
# One-shot build script to generate demo video on GitHub Actions or locally.
set -e
BASEDIR=$(cd $(dirname "$0"); pwd)
OUTDIR=${BASEDIR}/video_build
SLIDEDIR=${BASEDIR}/slides
AUDIO=${OUTDIR}/voice.mp3
FINAL=${OUTDIR}/WeTune_demo_final.mp4
DURATION_CONFIG=${BASEDIR}/slides_timing.json
mkdir -p "${OUTDIR}/png" "${OUTDIR}/segments"

echo "[*] Convert SVG -> PNG (1920x1080)"
for f in "${SLIDEDIR}"/slide*.svg; do
  base=$(basename "$f" .svg)
  outpng="${OUTDIR}/png/${base}.png"
  if command -v rsvg-convert >/dev/null 2>&1; then
    rsvg-convert -w 1920 -h 1080 "$f" -o "${outpng}"
  else
    convert -background white -resize 1920x1080 "$f" "${outpng}"
  fi
  echo "  -> ${outpng}"
done

echo "[*] Generate TTS audio (gTTS)"
python3 "${BASEDIR}/tts_generate.py" --text-file "${BASEDIR}/narration.txt" --out "${AUDIO}"

echo "[*] Build segments (png + audio slices) ..."
python3 "${BASEDIR}/build_segments.py" --png-dir "${OUTDIR}/png" --timing "${DURATION_CONFIG}" --audio "${AUDIO}" --outdir "${OUTDIR}"

echo "[*] Concatenate segments"
printf "file '%s'
" "${OUTDIR}/segments/segment_"*.mp4 > "${OUTDIR}/inputs.txt"
ffmpeg -y -f concat -safe 0 -i "${OUTDIR}/inputs.txt" -c copy "${FINAL}"

echo "[*] Compress to target size if needed (CRF adjustable)"
ffmpeg -y -i "${FINAL}" -c:v libx264 -preset slow -crf 24 -c:a aac -b:a 128k "${OUTDIR}/final_compressed.mp4"

echo "[*] Completed. Outputs:"
ls -lh "${OUTDIR}"/*.mp4
