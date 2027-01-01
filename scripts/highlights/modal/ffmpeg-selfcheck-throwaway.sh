#!/bin/bash
# The cheapest check: about 15 s of work, made pictures only, no film, no model, no secret. Needs ffmpeg, ffprobe, od, md5sum (or md5) in an empty folder ($1).
# One line for each check. Left: what this machine says. The answer of the Mac (9.1) and the expected one of 6.1.1 are in cloud-ffmpeg.md.
cd "$1" || exit 1
sum() { if command -v md5sum >/dev/null; then md5sum | cut -c1-8; else md5 | cut -c1-8; fi; }
FF="ffmpeg -v error -nostdin -y"
echo "0 version   $(ffmpeg -version | head -1 | cut -c1-40)  avx512: $(grep -c avx512f /proc/cpuinfo 2>/dev/null)  cpus: $(getconf _NPROCESSORS_ONLN)"
# 1 the colours of a FINAL part (render.py final_args)
T=(-c:v libx264 -preset veryfast -crf 4 -pix_fmt yuv420p -colorspace bt709 -color_primaries bt709 -color_trc bt709 -color_range tv)
$FF -f lavfi -i "color=c=0xC8F135:s=320x180:r=30:d=0.1,format=bgr24" -filter_complex "[0:v]scale=flags=bicubic,format=yuv420p,setparams=colorspace=unknown:range=unknown[p];[p]scale=160:90:flags=lanczos[out]" -map "[out]" "${T[@]}" a.mp4
echo "1 lime      $($FF -i a.mp4 -frames:v 1 -vf crop=2:2:80:44 -f rawvideo -pix_fmt rgb24 - | od -An -tu1 -N3 | xargs)"
# 2 the veil (reel_colour.py filters): 45000 / 60000 on 16 bits
G() { echo "color=c=black:s=16x16:d=0.1,format=gbrp16le,lutrgb=r=$1:g=$1:b=$1"; }
echo "2 divide    $($FF -f lavfi -i "$(G 45000)" -f lavfi -i "$(G 60000)" -filter_complex blend=all_mode=divide -frames:v 1 -f rawvideo -pix_fmt gbrp16le - | od -An -tu2 -N2 | xargs)"
# 3 an HLG film with a turned picture: the comma of ffprobe, and the JSON that the other programs read
$FF -f lavfi -i "testsrc2=s=1920x1080:r=60000/1001:d=0.5,format=yuv420p10le,setparams=range=tv:color_primaries=bt2020:color_trc=arib-std-b67:colorspace=bt2020nc" -c:v libx265 -preset ultrafast -x265-params log-level=error:crf=10:keyint=30:colorprim=bt2020:transfer=arib-std-b67:colormatrix=bt2020nc:range=limited -tag:v hvc1 h.mp4
$FF -display_rotation 90 -i h.mp4 -c copy r.mp4
echo "3 csv       $(ffprobe -v error -select_streams v:0 -show_entries stream=color_transfer -of csv=p=0 r.mp4)   json rotation: $(ffprobe -v error -select_streams v:0 -show_entries stream=color_transfer:stream_side_data=rotation -of json r.mp4 | tr -d ' \n' | grep -o '"rotation":[-0-9]*')"
# 4 the tone curve, with fixed threads (measured.py) and with the threads of the machine (film_clips.py, render.py)
Z="zscale=tin=arib-std-b67:min=bt2020nc:pin=bt2020:rin=tv:t=linear:npl=100,format=gbrpf32le,zscale=p=bt709,tonemap=tonemap=hable:desat=0,zscale=t=bt709:m=bt709:r=tv,format=yuv420p"
for n in 4 1 0; do echo "4 tone      threads $n: $($FF -filter_threads $n -i h.mp4 -frames:v 1 -vf "$Z" -f rawvideo - | sum)"; done
# 5 the text of a time above 1000 s (point_finder.py)
echo "5 time      $(ffmpeg -hide_banner -nostdin -f lavfi -i testsrc2=s=64x64:r=60000/1001:d=0.03 -vf "setpts=PTS+1234.56789/TB,showinfo=checksum=0" -f null - 2>&1 | grep -o 'pts_time:[^ ]*' | head -1)"
# 6 the clean cut: two files from one read, and how many pictures each has (film_clips.py cut_command)
$FF -max_error_rate 1 -threads 0 -ss 0.100 -t 2.3 -i h.mp4 -filter_complex "[0:v]metadata=mode=add:key=k:value=1,metadata=mode=print:file=seen.txt,setpts='PTS-STARTPTS',fps=fps=60000/1001:start_time=0,select='lt(n,20)',setpts=N/(60000/1001)/TB,$Z,split=2[a][b];[b]scale=960:-2:flags=lanczos,select='not(mod(n,2))',setpts=N/(30000/1001)/TB[p]" -map "[a]" -r 60000/1001 -c:v libx264 -preset fast -crf 16 -an b.mp4 -map "[p]" -r 30000/1001 -c:v libx264 -preset fast -crf 17 -an p.mp4
for f in b p; do echo "6 pictures  $f: $(ffprobe -v error -select_streams v:0 -count_packets -show_entries stream=nb_read_packets -of csv=p=0 $f.mp4)"; done
# 7 the copy to whole pictures (fastreel.py GRID), the sound chain (look_mix.py) and the loudness text
$FF -f lavfi -i sine=f=440:r=48000:d=3 -af "volume=3.000dB,aresample=192000,alimiter=limit=0.8222:attack=2:release=80:level=false:asc=1,aresample=48000" -c:a pcm_f32le s.wav
$FF -i p.mp4 -i s.wav -map 0:v:0 -map 1:a:0 -c:v copy -bsf:v "setts=pts=round((PTS-STARTPTS)*TB*30000/1001)*1001/30000/TB:dts=round((DTS-STARTPTS)*TB*30000/1001)*1001/30000/TB" -c:a aac -b:a 192k -movflags +faststart g.mp4
echo "7 grid      $(ffprobe -v error -select_streams v:0 -show_entries packet=pts_time -of csv=p=0 g.mp4 | tr -d ',' | sort -n | head -3 | xargs)"
echo "7 loudness  $(ffmpeg -hide_banner -nostdin -i s.wav -af ebur128=peak=true -f null - 2>&1 | sed -n '/Summary:/,$p' | grep -E 'I:|Peak:' | xargs)"
# 8 the clock in the corner (scorebox.py), with a font of the image ($2)
[ -n "$2" ] && echo "8 clock     $($FF -f lavfi -i "color=c=gray:s=320x80:r=30:d=0.1" -vf "drawtext=fontfile=$2:text='%{pts\:gmtime\:36061.250\:%H\\\\\:%M\\\\\:%S}':fontsize=36:fontcolor=white:box=1:boxcolor=0x14161A@0.9:boxborderw=10:x=20:y=20" -frames:v 1 c.png && ls c.png)"
exit 0
