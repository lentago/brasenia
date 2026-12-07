#!/usr/bin/env bash
# Make sample/card.ts: the still test card that sample mode plays where the
# wall's live stream would be. serve.py repeats it as a live HLS stream, so the
# app's live view is steady instead of retrying a stream that isn't there.
#
# Run it only to change the card; the output is committed, and serve.py needs
# no ffmpeg. It needs ffmpeg with libx264 and drawtext, and `npm ci` done in
# preview/ (the card uses the same Metropolis fonts the preview draws with).
# Without an ffmpeg installed, a pip one works:
#
#   python3 -m venv /tmp/ff && /tmp/ff/bin/pip install imageio-ffmpeg
#   FFMPEG=$(/tmp/ff/bin/python -c 'import imageio_ffmpeg as f; print(f.get_ffmpeg_exe())') \
#     sample/make-card.sh
#
# The card is 2 s of H.264 at 10 fps, one keyframe, no audio. serve.py's
# CARD_SECONDS must match its length.
set -euo pipefail

here=$(cd "$(dirname "$0")" && pwd)
ffmpeg=${FFMPEG:-ffmpeg}
common="$here/../node_modules/brs-scenegraph/assets/common.zip"
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT

python3 - "$common" "$work" <<'PY'
import sys, zipfile
with zipfile.ZipFile(sys.argv[1]) as z:
    for name in ("Metropolis-Regular.ttf", "Metropolis-SemiBold.ttf"):
        open(f"{sys.argv[2]}/{name}", "wb").write(z.read(f"fonts/{name}"))
PY

# drawtext reads each line from a file, so its colons need no escaping.
printf '%s' 'Sample mode' >"$work/title.txt"
printf '%s' 'The live wall plays here. This preview has no stream.' >"$work/line1.txt"
printf '%s' 'Up/Down: peek     Left/Right: default pane     OK: homework' >"$work/line2.txt"

text() { # file font size color y
  printf "drawtext=fontfile=%s:textfile=%s:fontsize=%s:fontcolor=%s:x=(w-text_w)/2:y=%s" \
    "$work/$2" "$work/$1" "$3" "$4" "$5"
}

"$ffmpeg" -hide_banner -loglevel error -y \
  -f lavfi -i "color=c=0x12181C:s=1920x1080:r=10:d=2" \
  -vf "$(text title.txt Metropolis-SemiBold.ttf 96 0xE8EFE9 400),$(text line1.txt Metropolis-Regular.ttf 44 0x90A4AE 540),$(text line2.txt Metropolis-Regular.ttf 40 0x90A4AE 620)" \
  -c:v libx264 -preset veryslow -tune stillimage -crf 28 -profile:v main \
  -pix_fmt yuv420p -g 20 -keyint_min 20 -sc_threshold 0 -bf 0 \
  -an -fflags +bitexact -f mpegts "$here/card.ts"

ls -l "$here/card.ts"
