#!/usr/bin/env python3
"""Assemble a "What The World Is Hiding" video: clips, voices, effects and music into a 9:16 Reel with ffmpeg.

Images, clips and audio are generated through the ElevenLabs connector and saved into the project folder.
"""
import argparse, json, re, subprocess, sys, tempfile
from pathlib import Path

NAME = re.compile(r"^[A-Za-z0-9_-]+$")


def die(msg):
    sys.exit(f"film: {msg}")


# ---- project ----

def load(folder):
    folder = Path(folder)
    p = json.loads((folder / "project.json").read_text())
    ids = [s["id"] for s in p["scenes"]]
    if len(ids) != len(set(ids)) or not all(NAME.match(i) for i in ids + list(p.get("characters", {}))):
        die("scene ids must be unique, and ids and character names use only letters, digits, - and _")
    for s in p["scenes"]:
        for line in s.get("lines", []):
            if line["who"] not in p["characters"]:
                die(f"scene {s['id']}: unknown character {line['who']}")
    return folder, p


def needed(folder, p):
    """Every media file assemble reads."""
    out = []
    for s in p["scenes"]:
        out.append(folder / "clips" / f"{s['id']}.mp4")
        out += [folder / "audio" / f"{s['id']}_{i}.mp3" for i in range(1, len(s.get("lines", [])) + 1)]
        if s.get("sfx"):
            out.append(folder / "audio" / f"{s['id']}_sfx.mp3")
    if p.get("music"):
        out.append(folder / "audio" / "music.mp3")
    return out


# ---- assembly ----

def ffmpeg(*args, cwd=None):
    subprocess.run(["ffmpeg", "-v", "error", "-y", *map(str, args)], check=True, cwd=cwd)


def duration(path):
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
                         check=True, capture_output=True, text=True).stdout
    return float(out)


def stamp(t):
    ms = round(t * 1000)
    return f"{ms // 3600000:02}:{ms // 60000 % 60:02}:{ms // 1000 % 60:02},{ms % 1000:03}"


def assemble(folder, p):
    folder = folder.resolve()
    missing = [str(f) for f in needed(folder, p) if not f.exists()]
    if missing:
        die("missing files:\n  " + "\n  ".join(missing))
    out = folder / "final.mp4"
    # a headline selects the house layout: 16:9 strip on black with a fixed caption above it
    height = 608 if p.get("headline") else 1920
    frame = f"scale=1080:{height}:force_original_aspect_ratio=increase,crop=1080:{height},pad=1080:1920:0:(1920-ih)/2:black"
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        subs, parts, start = [], [], 0.0
        for s in p["scenes"]:
            seconds, clip = s["seconds"], folder / "clips" / f"{s['id']}.mp4"
            if duration(clip) < seconds - 0.1:
                die(f"{clip.name} is shorter than the scene's {seconds}s")
            inputs, mix, labels, at = ["-i", clip, "-f", "lavfi", "-i", "anullsrc=r=44100:cl=stereo"], [], ["[1:a]"], 0.3
            for i, line in enumerate(s.get("lines", []), 1):
                voice = folder / "audio" / f"{s['id']}_{i}.mp3"
                length = duration(voice)
                if at + length > seconds + 0.05:
                    die(f"scene {s['id']}: dialogue needs {at + length:.1f}s but the scene is {seconds}s; shorten the line")
                n = len(labels) + 1
                inputs += ["-i", voice]
                mix.append(f"[{n}:a]aformat=sample_rates=44100:channel_layouts=stereo,adelay={int(at * 1000)}:all=1[v{i}]")
                labels.append(f"[v{i}]")
                text = line.get("caption") or re.sub(r"\[[^\]]*\]\s*", "", line["text"])  # delivery tags are not captions
                subs.append(f"{len(subs) + 1}\n{stamp(start + at)} --> {stamp(start + at + length)}\n{text}\n")
                at += length + 0.2
            if s.get("sfx"):
                n = len(labels) + 1
                inputs += ["-i", folder / "audio" / f"{s['id']}_sfx.mp3"]
                mix.append(f"[{n}:a]aformat=sample_rates=44100:channel_layouts=stereo,volume=0.6[fx]")
                labels.append("[fx]")
            graph = ";".join(mix + [
                f"[0:v]{frame},fps=30,setsar=1[vout]",
                f"{''.join(labels)}amix=inputs={len(labels)}:duration=first:normalize=0[aout]"])
            part = tmp / f"{len(parts):03}.mp4"
            ffmpeg(*inputs, "-filter_complex", graph, "-map", "[vout]", "-map", "[aout]", "-t", seconds,
                   "-c:v", "libx264", "-crf", "18", "-pix_fmt", "yuv420p", "-c:a", "pcm_s16le", "-f", "mov", part)
            parts.append(part)
            start += seconds
        (tmp / "list.txt").write_text("".join(f"file '{x.name}'\n" for x in parts))
        ffmpeg("-f", "concat", "-safe", "0", "-i", "list.txt", "-c", "copy", "-f", "mov", "joined.mov", cwd=tmp)
        (tmp / "subs.srt").write_text("\n".join(subs))
        video = f"subtitles=subs.srt:force_style='Fontsize=13,Bold=1,Outline=1,MarginV={45 if p.get('headline') else 60}'" if subs else "null"
        if p.get("headline"):
            (tmp / "headline.txt").write_text(p["headline"])
            video += (",drawtext=textfile=headline.txt:expansion=none:fontsize=48:fontcolor=black:box=1:"
                      "boxcolor=white:boxborderw=16:x=(w-text_w)/2:y=540")
        inputs, audio = ["-i", "joined.mov"], "[0:a]anull[mix]"
        if p.get("music"):
            inputs += ["-stream_loop", "-1", "-i", folder / "audio" / "music.mp3"]
            audio = ("[0:a]asplit[main][key];[1:a]volume=0.35[m];[m][key]sidechaincompress=threshold=0.03:ratio=8[duck];"
                     "[main][duck]amix=inputs=2:duration=first:normalize=0[mix]")
        ffmpeg(*inputs, "-filter_complex", f"[0:v]{video}[v];{audio};[mix]loudnorm=I=-14:TP=-1.5:LRA=11[a]",
               "-map", "[v]", "-map", "[a]", "-t", start, "-c:v", "libx264", "-crf", "20", "-pix_fmt", "yuv420p",
               "-c:a", "aac", "-b:a", "192k", "-ar", "44100", "-movflags", "+faststart", out, cwd=tmp)
    print(f"saved {out} ({start:g}s, 1080x1920)")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("cmd", choices=["missing", "assemble"])
    ap.add_argument("project")
    a = ap.parse_args(argv)
    folder, p = load(a.project)
    if a.cmd == "assemble":
        return assemble(folder, p)
    print("\n".join(str(f) for f in needed(folder, p) if not f.exists()) or "nothing missing")


if __name__ == "__main__":
    main()
