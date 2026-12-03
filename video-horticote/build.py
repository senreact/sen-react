#!/usr/bin/env python3
"""Montage HortiCôte — Visite de terrain (FFmpeg + ASS).

Étapes : voix off -> plans -> master vertical propre -> habillage 9:16 et 16:9 -> mixage audio.
Les médias originaux ne sont jamais modifiés : on travaille dans work/.
Usage : python3 build.py [--preview]
"""
import json, os, subprocess, sys, difflib, re, unicodedata

ROOT = os.path.dirname(os.path.abspath(__file__))
W = f"{ROOT}/work"
MED, VOIX, MUS, TMP, OUT = f"{W}/medias", f"{W}/voix", f"{W}/musique", f"{W}/tmp", f"{ROOT}/export"
for d in (TMP, OUT):
    os.makedirs(d, exist_ok=True)
PREVIEW = "--preview" in sys.argv
FPS = 30
XF = 0.5          # durée des transitions
VOICE_START = 1.2 # la voix démarre après l'apparition du titre
GAP = 0.30        # respiration entre les phrases
END_CARD = 4.2
FONT = "Inter"
PRESET = "veryfast" if PREVIEW else "slow"
CRF = "23" if PREVIEW else "17"


def run(cmd):
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode:
        print(" ".join(cmd)); print(r.stderr[-3000:]); sys.exit(1)
    return r


def dur(p):
    return float(run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", p]).stdout)


# ---------------------------------------------------------------- 1. voix off
def build_voice():
    """Nettoie chaque segment (silences, EQ voix, compression) et les place sur la timeline."""
    segs, t = [], VOICE_START
    for i in range(1, 8):
        src, dst = f"{VOIX}/seg{i:02d}.wav", f"{TMP}/vseg{i:02d}.wav"
        run(["ffmpeg", "-v", "error", "-y", "-i", src, "-af",
             "silenceremove=start_periods=1:start_threshold=-45dB,areverse,"
             "silenceremove=start_periods=1:start_threshold=-45dB,areverse,"
             "atempo=1.09,highpass=f=80,equalizer=f=250:t=q:w=1:g=-2,equalizer=f=3500:t=q:w=1.2:g=2.5,"
             "acompressor=threshold=-20dB:ratio=3:attack=8:release=120:makeup=2,"
             "aresample=48000,apad=pad_dur=0.05", "-ac", "1", dst])
        d = dur(dst)
        segs.append({"i": i, "file": dst, "start": round(t, 3), "dur": round(d, 3)})
        t += d + GAP
    # assemblage sur une piste unique
    inputs, filt = [], []
    for k, s in enumerate(segs):
        inputs += ["-i", s["file"]]
        ms = int(s["start"] * 1000)
        filt.append(f"[{k}]adelay={ms}|{ms}[d{k}]")
    filt.append("".join(f"[d{k}]" for k in range(len(segs))) + f"amix=inputs={len(segs)}:normalize=0,"
                "loudnorm=I=-16:TP=-1.5:LRA=7[v]")
    run(["ffmpeg", "-v", "error", "-y", *inputs, "-filter_complex", ";".join(filt), "-map", "[v]",
         "-ar", "48000", "-ac", "1", f"{W}/voix_off.wav"])
    json.dump(segs, open(f"{TMP}/voice_timeline.json", "w"), indent=1)
    return segs


# ---------------------------------------------------------------- 2. plans
def photo_shot(name, src, d, box, z0, z1, fx0, fy0, fx1, fy1):
    """Ken Burns : box = (x, y, w) en fraction de l'image source, recadrée en 9:16 ;
    zoom z0->z1 en visant un point qui glisse de (fx0,fy0) à (fx1,fy1) (fractions du cadre)."""
    out = f"{TMP}/{name}.mp4"
    n = int(round(d * FPS))
    up = 4
    iw, ih = map(int, run(["ffprobe", "-v", "error", "-select_streams", "v", "-show_entries",
                           "stream=width,height", "-of", "csv=p=0", src]).stdout.strip().split(","))
    cw = int(box[2] * iw); ch = int(cw * 16 / 9)
    if ch > ih:
        ch = ih; cw = int(ch * 9 / 16)
    cx = int(box[0] * iw); cy = int(box[1] * ih)
    cx = max(0, min(cx, iw - cw)); cy = max(0, min(cy, ih - ch))
    p = f"(on/{max(1, n - 1)})"
    e = f"(1-cos(PI*{p}))/2"  # easing doux
    z = f"{z0}+({z1}-{z0})*{e}"
    fx = f"({fx0}+({fx1}-{fx0})*{e})"
    fy = f"({fy0}+({fy1}-{fy0})*{e})"
    vf = (f"crop={cw}:{ch}:{cx}:{cy},scale={1080*up}:{1920*up}:flags=lanczos,"
          f"zoompan=z='{z}':x='max(0,min(iw-iw/zoom,{fx}*iw-iw/zoom/2))':"
          f"y='max(0,min(ih-ih/zoom,{fy}*ih-ih/zoom/2))':d={n}:s=1080x1920:fps={FPS},"
          "eq=contrast=1.05:saturation=1.12,colorbalance=rs=0.03:gs=0.01:bs=-0.03:rm=0.02:bm=-0.02,"
          "unsharp=5:5:0.4,format=yuv420p")
    run(["ffmpeg", "-v", "error", "-y", "-loop", "1", "-i", src, "-vf", vf, "-frames:v", str(n),
         "-c:v", "libx264", "-crf", "16", "-preset", "fast", out])
    return out


def video_shot(name, src, d, start=0.0, speed=1.0, crop=None, zoom=(1.0, 1.0)):
    """Plan vidéo : point d'entrée, vitesse (ralenti), recadrage (x,y,w en fraction) et léger zoom."""
    out = f"{TMP}/{name}.mp4"
    n = int(round(d * FPS))
    vf = [f"trim=start={start},setpts=(PTS-STARTPTS)/{speed}", f"fps={FPS}"]
    if speed < 1:
        vf[-1] = f"minterpolate=fps={FPS}:mi_mode=blend"
    if crop:
        x, y, w = crop
        vf.append(f"crop=iw*{w}:iw*{w}*16/9:iw*{x}:ih*{y},scale=1080:1920:flags=lanczos")
    z0, z1 = zoom
    if (z0, z1) != (1.0, 1.0):
        p = f"(n/{max(1, n - 1)})"
        vf.append(f"scale=2160:3840:flags=lanczos,zoompan=z='{z0}+({z1}-{z0})*{p}':"
                  f"x='iw/2-iw/zoom/2':y='ih/2-ih/zoom/2':d=1:s=1080x1920:fps={FPS}")
    vf.append("setsar=1,format=yuv420p")
    run(["ffmpeg", "-v", "error", "-y", "-i", src, "-vf", ",".join(vf), "-frames:v", str(n), "-an",
         "-c:v", "libx264", "-crf", "16", "-preset", "fast", out])
    got = dur(out)
    if got < d - 0.05:  # clip trop court : on fige la dernière image
        run(["ffmpeg", "-v", "error", "-y", "-i", out, "-vf", f"tpad=stop_mode=clone:stop_duration={d-got+0.1}",
             "-frames:v", str(n), "-c:v", "libx264", "-crf", "16", "-preset", "fast", out + ".tmp.mp4"])
        os.replace(out + ".tmp.mp4", out)
    return out


def blurred_card(name, src, d):
    """Fond flouté sombre pour les cartes de chiffres."""
    out = f"{TMP}/{name}.mp4"
    n = int(round(d * FPS))
    run(["ffmpeg", "-v", "error", "-y", "-loop", "1", "-i", src, "-vf",
         f"scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,gblur=sigma=28,"
         f"eq=brightness=-0.18:saturation=0.9,zoompan=z='1.0+0.04*on/{n}':d={n}:s=1080x1920:fps={FPS},"
         "format=yuv420p", "-frames:v", str(n), "-c:v", "libx264", "-crf", "16", "-preset", "fast", out])
    return out


def build_shots(segs):
    """Liste des plans, calée sur la voix. Chaque section = un segment de voix."""
    P = lambda f: f"{MED}/{f}"
    sec = {s["i"]: s for s in segs}
    end_voice = segs[-1]["start"] + segs[-1]["dur"]
    total = end_voice + 0.6 + END_CARD
    # bornes de section (milieu des respirations)
    b = [0.0] + [sec[i + 1]["start"] - GAP / 2 for i in range(1, 7)] + [end_voice + 0.6, total]
    L = lambda i: b[i] - b[i - 1]  # durée de la section i (1..7), 8 = carte de fin
    plan = []
    # 1. Accroche : plan large délégation + titre
    plan.append(("s1a", "photo", P("p_delegation_pum.jpg"), L(1), dict(box=(0, 0.05, 1), z0=1.0, z1=1.12, fx0=.5, fy0=.45, fx1=.5, fy1=.5)))
    # 2. Contexte : Siny (selfie) -> arrivée délégation -> détail groupe
    l2 = L(2)
    plan.append(("s2a", "photo", P("p_selfie_duo.jpg"), l2 * 0.40, dict(box=(0.0, 0.18, 1), z0=1.05, z1=1.18, fx0=.45, fy0=.5, fx1=.38, fy1=.52)))
    plan.append(("s2b", "video", P("v_thiawando_arrivee_prep.mp4"), l2 * 0.25, dict(speed=0.85)))
    plan.append(("s2c", "photo", P("p_delegation_pum.jpg"), l2 * 0.35, dict(box=(0.10, 0.25, 0.62), z0=1.0, z1=1.1, fx0=.4, fy0=.5, fx1=.6, fy1=.5)))
    # 3. Thiawando : cérémonie sous chapiteau (large) -> détail tribune
    l3 = L(3)
    plan.append(("s3a", "video", P("v_thiawando_chapiteau_prep.mp4"), l3 * 0.55, dict(speed=0.9)))
    plan.append(("s3b", "video", P("v_thiawando_chapiteau_prep.mp4"), l3 * 0.45, dict(start=4.0, speed=0.8, crop=(0.12, 0.22, 0.78))))
    # 4. Keur Taïbe : détail goutte-à-goutte -> groupe au champ -> la gestionnaire explique
    l4 = L(4)
    plan.append(("s4a", "video", P("v_keurtaibe_gestionnaire_prep.mp4"), l4 * 0.24, dict(start=0.0, speed=0.5, crop=(0.38, 0.5, 0.5))))
    plan.append(("s4b", "video", P("v_keurtaibe_gestionnaire_prep.mp4"), l4 * 0.30, dict(start=1.9, speed=0.6)))
    plan.append(("s4c", "video", P("v_keurtaibe_gestionnaire_prep.mp4"), l4 * 0.46, dict(start=4.55, speed=0.62)))
    # 5. Latmingué : portail (large) -> groupe (moyen) -> carte Onion Farming
    l5 = L(5)
    plan.append(("s5a", "photo", P("p_latmingue_portail.jpg"), l5 * 0.36, dict(box=(0.0, 0.0, 1), z0=1.0, z1=1.08, fx0=.5, fy0=.5, fx1=.45, fy1=.45)))
    plan.append(("s5b", "photo", P("p_latmingue_portail.jpg"), l5 * 0.30, dict(box=(0.18, 0.12, 0.56), z0=1.0, z1=1.1, fx0=.5, fy0=.45, fx1=.55, fy1=.45)))
    plan.append(("s5c", "card", P("p_latmingue_portail.jpg"), l5 * 0.34, {}))
    # 6. Impact : chiffres
    plan.append(("s6a", "card", P("v_keurtaibe_gestionnaire_prep.mp4"), L(6), {}))
    # 7. Conclusion : groupe (recul) -> 8. carte de fin
    plan.append(("s7a", "photo", P("p_selfie_duo.jpg"), L(7), dict(box=(0.0, 0.1, 1), z0=1.15, z1=1.0, fx0=.55, fy0=.5, fx1=.5, fy1=.5)))
    plan.append(("s8a", "card", P("p_delegation_pum.jpg"), L(8), {}))
    files, t, shot_t = [], 0.0, {}
    for name, kind, src, d, kw in plan:
        shot_t[name] = (t, t + d); t += d
        d = d + XF  # chevauchement pour les fondus
        if kind == "photo":
            files.append((photo_shot(name, src, d, **kw), d))
        elif kind == "video":
            files.append((video_shot(name, src, d, **kw), d))
        else:
            if src.endswith(".mp4"):
                fr = f"{TMP}/{name}_frame.png"
                run(["ffmpeg", "-v", "error", "-y", "-ss", "2", "-i", src, "-frames:v", "1", fr]); src = fr
            files.append((blurred_card(name, src, d), d))
        print("plan", name, round(d, 2), flush=True)
    json.dump(shot_t, open(f"{TMP}/shots.json", "w"), indent=1)
    return files, b, total


def assemble(files, total):
    """Enchaîne les plans avec des fondus (xfade) -> master vertical sans texte."""
    inputs, filt, last, off = [], [], "0:v", 0.0
    trans = ["fade", "fade", "smoothleft", "fade", "fadeblack", "fade", "smoothleft", "fade",
             "fade", "fade", "fadeblack", "fade", "fade", "fadeblack"]
    for f, _ in files:
        inputs += ["-i", f]
    off = files[0][1] - XF
    for k in range(1, len(files)):
        out = f"x{k}"
        filt.append(f"[{last}][{k}:v]xfade=transition={trans[(k-1) % len(trans)]}:duration={XF}:offset={off:.3f}[{out}]")
        last = out
        off += files[k][1] - XF
    run(["ffmpeg", "-v", "error", "-y", *inputs, "-filter_complex", ";".join(filt), "-map", f"[{last}]",
         "-t", f"{total:.3f}", "-c:v", "libx264", "-crf", "15", "-preset", "fast", "-pix_fmt", "yuv420p",
         f"{TMP}/master_9x16_clean.mp4"])


# ---------------------------------------------------------------- 3. sous-titres (Whisper) + habillage
def norm(w):
    return unicodedata.normalize("NFKD", w.lower()).encode("ascii", "ignore").decode()


def whisper_words(segs):
    """Horodatage mot à mot par Whisper, recalé sur le texte exact du script (noms propres corrects)."""
    cache = f"{TMP}/whisper_words.json"
    if not os.path.exists(cache):
        py = os.environ.get("WHISPER_PY", "python3")
        code = (
            "import json,sys,subprocess,numpy as np\n"
            "from faster_whisper import WhisperModel\n"
            "m=WhisperModel('medium',device='cpu',compute_type='int8')\n"
            "a=np.frombuffer(subprocess.run(['ffmpeg','-v','error','-i',sys.argv[1],'-ac','1','-ar','16000','-f','f32le','-'],capture_output=True).stdout,np.float32)\n"
            "s,_=m.transcribe(a,language='fr',word_timestamps=True)\n"
            "json.dump([[w.word,w.start,w.end] for x in s for w in x.words],open(sys.argv[2],'w'))\n")
        run([py, "-I", "-c", code, f"{W}/voix_off.wav", cache])
    hyp = json.load(open(cache))
    script = open(f"{VOIX}/script_segments.txt").read().strip().split("\n")
    words = []  # (mot du script, début, fin, n° segment)
    for s, line in zip(segs, script):
        toks = line.split()
        hs = [h for h in hyp if s["start"] - 0.3 <= h[1] <= s["start"] + s["dur"] + 0.3]
        a = [norm(re.sub(r"\W", "", t)) for t in toks]
        bb = [norm(re.sub(r"\W", "", h[0])) for h in hs]
        sm = difflib.SequenceMatcher(None, a, bb, autojunk=False)
        times = [None] * len(toks)
        for blk in sm.get_matching_blocks():
            for j in range(blk.size):
                times[blk.a + j] = (hs[blk.b + j][1], hs[blk.b + j][2])
        # interpolation des mots non reconnus (noms propres)
        t0, t1 = s["start"], s["start"] + s["dur"]
        known = [(k, t) for k, t in enumerate(times) if t]
        for k in range(len(toks)):
            if times[k] is None:
                prev = max([kk for kk, _ in known if kk < k], default=None)
                nxt = min([kk for kk, _ in known if kk > k], default=None)
                ta = times[prev][1] if prev is not None else t0
                tb = times[nxt][0] if nxt is not None else t1
                gaps = (nxt if nxt is not None else len(toks)) - (prev if prev is not None else -1)
                pos = k - (prev if prev is not None else -1)
                st = ta + (tb - ta) * (pos - 1) / gaps; en = ta + (tb - ta) * pos / gaps
                times[k] = (st, en)
        for t, tm in zip(toks, times):
            words.append((t, tm[0], tm[1], s["i"]))
    return words


def ass_time(t):
    t = max(0, t); h = int(t // 3600); m = int(t % 3600 // 60); s = t % 60
    return f"{h}:{m:02d}:{s:05.2f}"


def subtitle_lines(words, maxc):
    """Découpe en lignes courtes en respectant la ponctuation."""
    lines, cur = [], []
    for w in words:
        cur.append(w)
        txt = " ".join(x[0] for x in cur)
        nxt_seg = False
        brk = w[0][-1] in ".:,;!?" and len(txt) > maxc * 0.45
        if len(txt) >= maxc or brk or w[0][-1] in ".!?":
            lines.append(cur); cur = []
    if cur:
        lines.append(cur)
    out = []
    for l in lines:
        st, en = l[0][1], l[-1][2]
        out.append((st, en, " ".join(x[0] for x in l)))
    # prolonge légèrement l'affichage sans chevaucher
    res = []
    for k, (st, en, t) in enumerate(out):
        nx = out[k + 1][0] if k + 1 < len(out) else en + 1
        res.append((st - 0.05, min(en + 0.35, nx - 0.02), t))
    return res


def make_ass(fmt, segs, b, total, words):
    V = fmt == "9x16"
    PW, PH = (1080, 1920) if V else (1920, 1080)
    S = 1.0 if V else 0.8  # échelle typographique
    sub_y = int(PH * (0.80 if V else 0.915))
    hdr = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {PW}
PlayResY: {PH}
WrapStyle: 0
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Sub,{FONT},{int(52*S) if V else 44},&H00FFFFFF,&H00FFFFFF,&H70000000,&H70000000,1,0,0,0,100,100,0,0,3,{12 if V else 10},0,2,{80 if V else 200},{80 if V else 200},0,1
Style: Title,{FONT} Display,{int(96*S) if V else 92},&H00FFFFFF,&H00FFFFFF,&H00000000,&H00000000,1,0,0,0,100,100,0,0,1,0,3,5,60,60,0,1
Style: Kicker,{FONT},{int(40*S) if V else 34},&H00129CF3,&H00FFFFFF,&H00000000,&H00000000,1,0,0,0,100,100,4,0,1,0,2,5,60,60,0,1
Style: LTName,{FONT},{int(50*S) if V else 44},&H00FFFFFF,&H00FFFFFF,&H00000000,&H00000000,1,0,0,0,100,100,0,0,1,0,0,7,0,0,0,1
Style: LTRole,{FONT},{int(36*S) if V else 30},&H00E6E6E6,&H00FFFFFF,&H00000000,&H00000000,0,0,0,0,100,100,0,0,1,0,0,7,0,0,0,1
Style: Box,{FONT},10,&H00FFFFFF,&H00FFFFFF,&H00000000,&H00000000,0,0,0,0,100,100,0,0,1,0,0,7,0,0,0,1
Style: Big,{FONT} Display,{int(190*S) if V else 150},&H0071CC2E,&H00FFFFFF,&H00000000,&H00000000,1,0,0,0,100,100,0,0,1,0,3,5,40,40,0,1
Style: Body,{FONT},{int(46*S) if V else 38},&H00FFFFFF,&H00FFFFFF,&H00000000,&H00000000,0,0,0,0,100,100,0,0,1,0,2,5,80,80,0,1
Style: Brand,{FONT} Display,{int(120*S) if V else 110},&H00FFFFFF,&H00FFFFFF,&H00000000,&H00000000,1,0,0,0,100,100,0,0,1,0,2,5,60,60,0,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    ev = []
    E = lambda l, st, en, sty, txt: ev.append(f"Dialogue: {l},{ass_time(st)},{ass_time(en)},{sty},,0,0,0,,{txt}")
    ORANGE = "&H00129CF3&"  # orange Sen REACT (BGR)
    GREEN = "&H0071CC2E&"   # vert Sen REACT (BGR)
    cx, cy = PW // 2, PH // 2

    # --- titre d'ouverture
    t_end = b[1] - 0.2
    ty = int(PH * (0.40 if V else 0.44))
    E(2, 0.3, t_end, "Kicker", f"{{\\an5\\pos({cx},{ty - int(110*S)})\\fad(400,400)}}SEN REACT  ·  2 DÉCEMBRE 2026")
    E(2, 0.5, t_end, "Title", f"{{\\an5\\pos({cx},{ty})\\fad(500,400)\\blur0.6}}HortiCôte")
    E(2, 0.8, t_end, "Body", f"{{\\an5\\pos({cx},{ty + int(105*S)})\\fad(500,400)}}— Visite de terrain —")
    E(1, 0.0, t_end, "Box", f"{{\\an7\\pos(0,0)\\1c&H000000&\\1a&H88&\\fad(300,400)\\p1}}m 0 0 l {PW} 0 {PW} {PH} 0 {PH}{{\\p0}}")

    # --- bandeaux (lower thirds) : barre colorée + fond translucide, glissement depuis la gauche
    def lower_third(st, en, name, role, accent=ORANGE):
        x0 = 60 if V else 90
        y0 = int(PH * (0.64 if V else 0.70))
        w = int(max(len(name) * 27 * S, len(role) * 19 * S) + 70) if V else int(max(len(name) * 24, len(role) * 16) + 70)
        h = int(132 * S) if V else 112
        mv = f"\\move({x0 - 40},{y0},{x0},{y0},0,350)"
        E(3, st, en, "Box", f"{{\\an7{mv}\\1c&H101010&\\1a&H50&\\fad(250,300)\\p1}}m 0 0 l {w} 0 {w} {h} 0 {h}{{\\p0}}")
        E(4, st, en, "Box", f"{{\\an7{mv}\\1c{accent}\\fad(250,300)\\p1}}m 0 0 l 10 0 10 {h} 0 {h}{{\\p0}}")
        mv2 = f"\\move({x0 - 10},{y0 + int(16*S)},{x0 + 30},{y0 + int(16*S)},0,400)"
        E(5, st + 0.1, en, "LTName", f"{{\\an7{mv2}\\fad(300,300)}}{name}")
        mv3 = f"\\move({x0 - 10},{y0 + int(76*S if V else 64)},{x0 + 30},{y0 + int(76*S if V else 64)},0,450)"
        E(5, st + 0.2, en, "LTRole", f"{{\\an7{mv3}\\fad(300,300)}}{role}")

    sec = {s["i"]: s for s in segs}
    s2 = sec[2]["start"]; lower_third(s2 + 0.2, s2 + 4.6, "Siny Thioune", "Assistant Projet · Sen REACT")
    s3 = sec[3]["start"]; lower_third(s3 + 0.1, s3 + 5.0, "Thiawando", "Accueil · Visite 1 : accès au marché, Allido", GREEN)
    s4 = sec[4]["start"]; lower_third(s4 + 0.1, s4 + 3.6, "Keur Taïbe", "Visite 2 : HortiSénégal", GREEN)
    st4c = json.load(open(f"{TMP}/shots.json"))["s4c"][0]
    lower_third(st4c + 0.4, st4c + 4.8, "Gestionnaire du projet", "HortiSénégal")
    s5 = sec[5]["start"]; lower_third(s5 + 0.1, s5 + 5.0, "Latmingué", "Visite 3 : Onion Farming for the Future", GREEN)

    # --- carte Onion Farming (s5c)
    c5 = b[5] - (b[5] - b[4]) * 0.34
    E(6, c5 + 0.2, b[5], "Kicker", f"{{\\an5\\pos({cx},{cy - int(260*S)})\\fad(300,300)}}ONION FARMING FOR THE FUTURE")
    E(6, c5 + 0.4, b[5], "Big", f"{{\\an5\\pos({cx},{cy - int(60*S)})\\fad(300,300)}}≈ 300")
    E(6, c5 + 0.6, b[5], "Body", f"{{\\an5\\pos({cx},{cy + int(90*S)})\\fad(300,300)}}producteurs formés")
    E(6, c5 + 0.9, b[5], "LTRole", f"{{\\an5\\pos({cx},{cy + int(200*S)})\\fad(300,300)}}Delphy · ENSA · APMK · ANCAR")

    # --- chiffres d'impact (s6) synchronisés sur la voix
    def wtime(seg, key):
        for w in words:
            if w[3] == seg and norm(key) in norm(w[0]):
                return w[1]
        return sec[seg]["start"]
    t40, t92 = wtime(6, "quarante"), wtime(6, "quatre-vingt-douze")
    e6 = b[6]
    if V:
        p1, p2 = (cx, cy - 330), (cx, cy + 250)
    else:
        p1, p2 = (cx - 380, cy - 40), (cx + 380, cy - 40)
    E(6, b[5] + 0.3, e6, "Kicker", f"{{\\an5\\pos({cx},{(cy - 620) if V else 170})\\fad(300,300)}}L'IMPACT · FILIÈRE OIGNON")
    for (px, py), t, big, txt in ((p1, t40, "40 %", "utilisent moins\\Nd'engrais chimiques"),
                                  (p2, t92, "92 %", "pratiquent la rotation\\Ndes cultures")):
        E(6, t - 0.15, e6, "Big", f"{{\\an5\\pos({px},{py})\\fad(250,300)\\fscx70\\fscy70\\t(0,350,\\fscx100\\fscy100)}}{big}")
        E(6, t + 0.1, e6, "Body", f"{{\\an5\\pos({px},{py + int(170*S if V else 150)})\\fad(300,300)}}des producteurs\\N{txt}")
    E(6, b[5] + 0.3, e6, "LTRole", f"{{\\an5\\pos({cx},{PH - (200 if V else 70)})\\fad(300,300)\\1a&H40&}}Source : programme HortiCôte, ambassade des Pays-Bas")

    # --- carte de fin
    st8 = b[7]
    E(6, st8 + 0.6, total, "Kicker", f"{{\\an5\\pos({cx},{cy + int(30*S)})\\fad(400,0)}}" + ("HORTICÔTE · VISITE DE TERRAIN\\N2 DÉCEMBRE 2026" if V else "HORTICÔTE · VISITE DE TERRAIN · 2 DÉCEMBRE 2026"))
    E(6, st8 + 1.0, total, "Body", f"{{\\an5\\pos({cx},{cy + int(170*S if V else 110)})\\fad(400,0)}}Avec l'ambassade du Royaume des Pays-Bas au Sénégal")
    E(6, st8 + 1.4, total, "LTRole", f"{{\\an5\\pos({cx},{cy + int(290*S if V else 210)})\\fad(400,0)}}Thiawando · Keur Taïbe · Latmingué")
    E(6, st8 + 1.4, total, "LTRole", f"{{\\an5\\pos({cx},{cy + int(360*S if V else 270)})\\fad(400,0)\\1a&H50&}}Voix : Siny Thioune  ·  Musique originale")
    E(5, total - 0.6, total, "Box", f"{{\\an7\\pos(0,0)\\1c&H000000&\\fad(600,0)\\p1}}m 0 0 l {PW} 0 {PW} {PH} 0 {PH}{{\\p0}}")

    # --- sous-titres (hors titre, cartes et fin)
    no_sub = [(c5, b[5]), (b[5], b[6]), (b[7], total)]
    for st, en, txt in subtitle_lines(words, 34 if V else 46):
        if any(a <= (st + en) / 2 <= c for a, c in no_sub):
            continue
        if st < b[1] - 0.2:  # pendant le titre : sous-titre quand même (accroche)
            pass
        E(10, st, en, "Sub", f"{{\\an2\\pos({cx},{sub_y})\\fad(80,80)}}{txt}")

    path = f"{TMP}/habillage_{fmt}.ass"
    open(path, "w").write(hdr + "\n".join(ev) + "\n")
    return path


# ---------------------------------------------------------------- 4. audio
def build_audio(total):
    """Musique sous la voix avec ducking (compression sidechain) + ambiance réelle du champ à Keur Taïbe."""
    segs = json.load(open(f"{TMP}/voice_timeline.json"))
    run(["ffmpeg", "-v", "error", "-y", "-i", f"{W}/voix_off.wav", "-i", f"{MUS}/musique_fond.wav", "-filter_complex",
         f"[0]aresample=48000,apad,atrim=0:{total},asplit=2[vo][sc];"
         f"[1]aresample=48000,atrim=0:{total},volume=-14dB,afade=t=out:st={total-3}:d=3[mu];"
         "[mu][sc]sidechaincompress=threshold=0.03:ratio=6:attack=40:release=450:makeup=1[duck];"
         "[vo][duck]amix=inputs=2:normalize=0,loudnorm=I=-16:TP=-1.5:LRA=9,aresample=48000[a]",
         "-map", "[a]", "-ac", "2", "-c:a", "pcm_s16le", f"{W}/mix.wav"])


LOGO = f"{W}/logo/logo_react.png"


def render(fmt, ass, b, total):
    src = f"{TMP}/master_9x16_clean.mp4"
    out = f"{OUT}/HortiCote_visite_terrain_{'16x9_1920x1080' if fmt == '16x9' else '9x16_1080x1920'}{'_preview' if PREVIEW else ''}.mp4"
    assd = os.path.dirname(ass)
    V = fmt == "9x16"
    PW, PH = (1080, 1920) if V else (1920, 1080)
    st8 = b[7]
    wm_w, end_w = (190, 640) if V else (210, 620)
    end_y = int(PH / 2 - (end_w * 1343 / 2947) - (110 if V else 70))
    logo = (f"[2:v]format=rgba,split=2[l1][l2];"
            f"[l1]scale={wm_w}:-1:flags=lanczos,colorchannelmixer=aa=0.85[wm];"
            f"[l2]scale={end_w}:-1:flags=lanczos,fade=t=in:st={st8 + 0.2:.2f}:d=0.6:alpha=1[lend];")
    if V:
        base = "[0:v]null[base];"
    else:
        base = ("[0:v]split=2[a][b];[a]scale=1920:-2,crop=1920:1080,gblur=sigma=40,eq=brightness=-0.14:saturation=0.85[bg];"
                "[b]scale=-2:1080:flags=lanczos[fg];[bg][fg]overlay=(W-w)/2:0[base];")
    vf = (logo + base +
          f"[base][wm]overlay=W-w-{40 if V else 50}:{70 if V else 45}:enable='between(t,{b[1]:.2f},{st8:.2f})'[o1];"
          f"[o1][lend]overlay=(W-w)/2:{end_y}:enable='gte(t,{st8:.2f})'[o2];"
          f"[o2]ass={ass}:fontsdir=/usr/share/fonts,format=yuv420p[v]")
    run(["ffmpeg", "-v", "error", "-y", "-i", src, "-i", f"{W}/mix.wav", "-loop", "1", "-t", f"{total:.3f}", "-i", LOGO, "-filter_complex", vf, "-map", "[v]", "-map", "1:a",
         "-c:v", "libx264", "-preset", PRESET, "-crf", CRF, "-profile:v", "high", "-pix_fmt", "yuv420p",
         "-r", str(FPS), "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", "-shortest", out])
    return out


if __name__ == "__main__":
    segs = build_voice()
    print("voix", [(s["i"], s["start"], s["dur"]) for s in segs], flush=True)
    files, b, total = build_shots(segs)
    print("total", round(total, 2), "bornes", [round(x, 2) for x in b], flush=True)
    assemble(files, total)
    words = whisper_words(segs)
    build_audio(total)
    for fmt in ("16x9", "9x16"):
        ass = make_ass(fmt, segs, b, total, words)
        print("export", render(fmt, ass, b, total), flush=True)
