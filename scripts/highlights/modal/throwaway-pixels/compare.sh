#!/bin/bash
# THROWAWAY, NOT FOR MAIN. How far are the pictures of this machine's ffmpeg from the pictures that another machine made of the same made-up film?
# h.mp4: a made-up HLG test film with the strongest colours (testsrc2, 1920x1080). h2.mp4: the same with weak colours, nearer to a real film.
# ref*.gz: the first picture as another machine (ffmpeg 9.1, Arm) gave it.
# usage: compare.sh <empty work folder> <a name for the lines>      (the ffmpeg that is first on the PATH)
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"; mkdir -p "$1"; cd "$1" || exit 1
echo "PIXELS $2: $(ffmpeg -version | head -1 | cut -c1-60)"
FF="ffmpeg -v error -nostdin -y -filter_threads 4"
T="zscale=tin=arib-std-b67:min=bt2020nc:pin=bt2020:rin=tv:t=linear:npl=100,format=gbrpf32le,zscale=p=bt709,tonemap=tonemap=hable:desat=0,zscale=t=bt709:m=bt709:r=tv"
$FF -i "$HERE/h.mp4" -frames:v 1 -vf "format=yuv420p10le" -f rawvideo decode.yuv
for f in h h2; do
  $FF -i "$HERE/$f.mp4" -frames:v 1 -vf "$T,format=yuv420p" -f rawvideo $f-tone.yuv
  $FF -i "$HERE/$f.mp4" -frames:v 1 -vf "$T,format=gbrp" -f rawvideo $f-tone.gbr
  $FF -i "$HERE/$f.mp4" -frames:v 1 -vf "scale=480:270:flags=area,$T,format=bgr24" -f rawvideo $f-small.bgr
done
python3 "$HERE/compare.py" "$HERE" . "$2"
