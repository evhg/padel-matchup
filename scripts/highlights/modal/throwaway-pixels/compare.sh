#!/bin/bash
# THROWAWAY, NOT FOR MAIN. How far are the pictures of this machine's ffmpeg from the pictures that another machine made of the same made-up film?
# h.mp4: a made-up HLG test film (testsrc2, 1920x1080). ref-*.gz: the first picture as another machine (ffmpeg 9.1, Arm) gave it.
# usage: compare.sh <empty work folder>
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"; cd "$1" || exit 1
FF="ffmpeg -v error -nostdin -y -filter_threads 4"
T="zscale=tin=arib-std-b67:min=bt2020nc:pin=bt2020:rin=tv:t=linear:npl=100,format=gbrpf32le,zscale=p=bt709,tonemap=tonemap=hable:desat=0,zscale=t=bt709:m=bt709:r=tv"
$FF -i "$HERE/h.mp4" -frames:v 1 -vf "format=yuv420p10le" -f rawvideo decode.yuv
$FF -i "$HERE/h.mp4" -frames:v 1 -vf "$T,format=yuv420p" -f rawvideo tone.yuv
$FF -i "$HERE/h.mp4" -frames:v 1 -vf "scale=480:270:flags=area,$T,format=bgr24" -f rawvideo small.bgr
for t in 1 0; do ffmpeg -v error -nostdin -y -filter_threads $t -i "$HERE/h.mp4" -frames:v 1 -vf "scale=480:270:flags=area,$T,format=bgr24" -f rawvideo small-t$t.bgr; done
python3 "$HERE/compare.py" "$HERE" .
