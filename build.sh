#!/bin/sh
# Build the finished video and the judge's still sheet from the parts
# render.py and audio.py made. Deterministic: same inputs, same outputs.
set -e
cd "$(dirname "$0")"

ffmpeg -v error -y -i frames.mp4 -i audio.wav \
  -map 0:v -map 1:a -c:v copy -c:a aac -b:a 160k -shortest video.mp4

D=$(ffprobe -v error -show_entries format=duration -of csv=p=0 video.mp4)
for i in 0 1 2 3 4 5 6 7; do
  T=$(awk -v i=$i -v d="$D" 'BEGIN { printf "%.3f", (i + 0.5) * d / 8 }')
  ffmpeg -v error -y -ss "$T" -i video.mp4 -frames:v 1 \
    -vf "scale=248:441:force_original_aspect_ratio=decrease,pad=248:441:(ow-iw)/2:(oh-ih)/2:black" still-$i.png
done
ffmpeg -v error -y -i still-%d.png -vf "tile=4x2:padding=4:color=black" \
  -frames:v 1 -q:v 3 keyframes.jpg
rm -f still-*.png

ffprobe -v error -show_entries format=duration -show_entries stream=codec_name,width,height -of default=noprint_wrappers=1 video.mp4
ls -la video.mp4 keyframes.jpg
