#!/usr/bin/env python3
"""Baut das Otto-Video: Bilder (ref/otto/) + Sprecher + Wort-für-Wort-Untertitel -> out/otto/<slug>.mp4
  python3 otto_video.py [--tts edge|silent]   (silent = Stille, nur zum Testen des Bildes)
Config: ref/otto/video.json"""
import json, subprocess, sys, pathlib, re

ROOT = pathlib.Path(__file__).parent
def opt(name, default=None):
    return sys.argv[sys.argv.index(name) + 1] if name in sys.argv else default


CFG = json.load(open(ROOT / (opt("--config") or "ref/otto/video.json"), encoding="utf-8"))
if opt("--voice"):
    CFG["voice"] = opt("--voice")
SLUG = CFG["slug"] + (opt("--suffix") or "")
OUT = ROOT / "out/otto"; WORK = ROOT / "_work_otto"
OUT.mkdir(parents=True, exist_ok=True); WORK.mkdir(exist_ok=True)
FPS, W, H = 30, 1080, 1920
TTS = sys.argv[sys.argv.index("--tts") + 1] if "--tts" in sys.argv else "edge"
PAUSE = 0.30   # Atempause nach jeder Szene (s)


def run(*a):
    subprocess.run(list(map(str, a)), check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def dauer(f):
    return float(subprocess.check_output(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(f)]).decode().strip())


def stimme(text, out):
    if TTS == "silent":
        d = max(1.5, len(text) * 0.065)
        run("ffmpeg", "-y", "-f", "lavfi", "-i", "anullsrc=r=24000:cl=mono", "-t", f"{d:.2f}", "-c:a", "libmp3lame", out)
    else:
        run(sys.executable, "-m", "edge_tts", "--voice", CFG.get("voice", "de-DE-ChristophNeural"),
            "--rate", CFG.get("rate", "+0%"), "--text", text, "--write-media", out)


def ass_zeit(t):
    h, r = divmod(t, 3600); m, s = divmod(r, 60)
    return f"{int(h)}:{int(m):02d}:{s:05.2f}"


ass = ["[Script Info]", "ScriptType: v4.00+", f"PlayResX: {W}", f"PlayResY: {H}", "",
       "[V4+ Styles]",
       "Format: Name,Fontname,Fontsize,PrimaryColour,SecondaryColour,OutlineColour,BackColour,Bold,Italic,Underline,StrikeOut,ScaleX,ScaleY,Spacing,Angle,BorderStyle,Outline,Shadow,Alignment,MarginL,MarginR,MarginV,Encoding",
       "Style: Wort,Poppins,128,&H00FFFFFF,&H000000FF,&H00000000,&H00000000,1,0,0,0,100,100,0,0,1,12,4,5,60,60,0,1",
       "Style: Info,Poppins,50,&H00FFFFFF,&H000000FF,&H00000000,&HB0000000,1,0,0,0,100,100,0,0,3,18,0,2,90,90,0,1",
       "", "[Events]", "Format: Layer,Start,End,Style,Name,MarginL,MarginR,MarginV,Effect,Text"]

clips, t0, audio_teile = [], 0.0, []
for i, s in enumerate(CFG["szenen"], 1):
    mp3 = WORK / f"s{i}.mp3"
    stimme(s["text"], mp3)
    d_audio = dauer(mp3)
    d = d_audio + PAUSE
    # Audio mit Pause am Ende auf exakt d
    wav = WORK / f"s{i}.wav"
    run("ffmpeg", "-y", "-i", mp3, "-af", f"apad=pad_dur={PAUSE}", "-ar", "44100", "-ac", "1", "-t", f"{d:.3f}", wav)
    audio_teile.append(wav)
    # Bild mit sanftem Zoom (abwechselnd rein/raus)
    clip = WORK / f"c{i}.mp4"
    n = int(round(d * FPS))
    zoom = "min(zoom+0.0007,1.14)" if i % 2 else "if(eq(on,0),1.14,max(zoom-0.0007,1.0))"
    run("ffmpeg", "-y", "-loop", "1", "-i", ROOT / "ref/otto" / s["bild"], "-vf",
        f"scale={W*2}:{H*2}:flags=lanczos,zoompan=z='{zoom}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={n}:s={W}x{H}:fps={FPS},format=yuv420p",
        "-frames:v", n, "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", clip)
    clips.append(clip)
    # Wort-Zeiten proportional zur Wortlänge über die Sprechdauer
    worte = s["text"].split()
    gew = [len(re.sub(r"\W", "", w)) + 2 for w in worte]
    tot = sum(gew); pos = t0 + 0.05
    for w, g in zip(worte, gew):
        dd = (d_audio - 0.05) * g / tot
        ass.append(f"Dialogue: 0,{ass_zeit(pos)},{ass_zeit(pos+dd)},Wort,,0,0,0,,{{\\pos({W//2},{int(H*0.60)})}}{w}")
        pos += dd
    if s.get("info"):
        ass.append(f"Dialogue: 0,{ass_zeit(t0)},{ass_zeit(t0+d)},Info,,0,0,0,,{{\\an2\\pos({W//2},{int(H*0.93)})}}{s['info']}")
    t0 += d

(WORK / "w.ass").write_text("\n".join(ass), encoding="utf-8")
(WORK / "clips.txt").write_text("".join(f"file '{c.resolve()}'\n" for c in clips))
(WORK / "audio.txt").write_text("".join(f"file '{a.resolve()}'\n" for a in audio_teile))
run("ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", WORK / "clips.txt", "-c", "copy", WORK / "video.mp4")
run("ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", WORK / "audio.txt", "-c:a", "aac", "-b:a", "160k", WORK / "audio.m4a")
vid = OUT / f"{SLUG}.mp4"
fontdir = (ROOT / "assets/fonts").resolve()
run("ffmpeg", "-y", "-i", WORK / "video.mp4", "-i", WORK / "audio.m4a",
    "-vf", f"ass={WORK/'w.ass'}:fontsdir={fontdir}", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
    "-c:a", "copy", "-shortest", "-movflags", "+faststart", vid)
(OUT / f"{SLUG}.txt").write_text(CFG["caption"], encoding="utf-8")
# Kontaktbogen zum Prüfen
run("ffmpeg", "-y", "-i", vid, "-vf", f"fps={len(CFG['szenen'])}/{t0:.2f},scale=270:-1,tile=5x2", "-frames:v", 1, OUT / f"{SLUG}_storyboard.jpg")
print(f"fertig: {vid} ({t0:.1f} s, Stimme: {TTS} / {CFG.get('voice')})")
