#!/usr/bin/env python3
"""musepi announcement cards — native renderer + display.

Usage:
  announce.py "Headline" ["Sub text"] ["KICKER"]            normal card
  announce.py --alert "Headline" ["Sub text"] ["KICKER"]    ALERT card
  announce.py --dismiss

Renders at the current HEADLESS-1 resolution with PIL and draws directly
on the desktop via swaybg (workspace 4), with a soft chime as it lands.
Only the TEXT of an announcement ever needs to reach the Pi — pixels and
sound are born here (needs python3-pil; no file hosting).
Designs (Boss, 2026-11-26): normal = dark ground, thick ROUNDED gold
double frame, serif type. Alert = deep red ground, thick rounded RED
frame that PULSES (frame-cycle via announce-pulse.sh, ~15s, then settles
bright), bold type throughout.
Lives on the Pi as ~/announce/announce.py; this is the repo copy.
"""
import glob, json, os, subprocess, sys, time

HOME = os.path.expanduser("~")
OUT = os.path.join(HOME, "announce", "card.png")
CHIME = os.path.join(HOME, "announce", "chime.wav")
PULSE = os.path.join(HOME, "announce", "pulse.sh")
XDG_DIRS = ["/run/user/1000", "/tmp/gui-xdg"]

GOLD = (201, 168, 106); CREAM = (242, 239, 230); DIM = (185, 180, 164)
FAINT = (125, 120, 105); BG = (16, 18, 16)
ALERT_BG = (24, 9, 9)
ALERT_FRAMES = [(255, 70, 60), (205, 32, 32), (125, 18, 18)]
ALERT_HEAD = (255, 241, 235); ALERT_SUB = (232, 198, 190)
ALERT_KICK = (255, 96, 84); ALERT_FOOT = (150, 100, 95)

SERIFS = ["/usr/share/fonts/truetype/liberation/LiberationSerif-Regular.ttf",
          "/usr/share/fonts/truetype/dejavu/DejaVuSerif.ttf"]
SANS = ["/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"]
SERIFS_B = ["/usr/share/fonts/truetype/liberation/LiberationSerif-Bold.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf"]
SANS_B = ["/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
          "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"]


def sway_env():
    env = dict(os.environ)
    for d in XDG_DIRS:
        socks = glob.glob(os.path.join(d, "sway-ipc.*.sock"))
        if socks:
            env["XDG_RUNTIME_DIR"] = d
            env["SWAYSOCK"] = socks[0]
            break
    else:
        env["XDG_RUNTIME_DIR"] = XDG_DIRS[0]
    return env


def swaymsg(*args, env=None):
    return subprocess.run(["swaymsg", *args], env=env or sway_env(),
                          capture_output=True, text=True)


def gui_up():
    return subprocess.run(["pgrep", "-x", "sway"],
                          capture_output=True).returncode == 0


def ensure_gui():
    if gui_up():
        return
    subprocess.run([os.path.join(HOME, "gui-on.sh")], capture_output=True)
    for _ in range(30):
        if gui_up() and any(glob.glob(os.path.join(d, "sway-ipc.*.sock"))
                            for d in XDG_DIRS):
            return
        time.sleep(1)


def output_size(env):
    try:
        outs = json.loads(swaymsg("-t", "get_outputs", env=env).stdout)
        for o in outs:
            if o.get("current_mode") and not o.get("name", "").startswith("HEADLESS"):
                return o["current_mode"]["width"], o["current_mode"]["height"]
        for o in outs:
            if o.get("current_mode"):
                return o["current_mode"]["width"], o["current_mode"]["height"]
    except Exception:
        pass
    return 1920, 1200


def pick_font(candidates, size):
    from PIL import ImageFont
    for path in candidates:
        if os.path.exists(path):
            return ImageFont.truetype(path, size)
    raise RuntimeError("no usable font found")


def fit_font(draw, text, candidates, start, max_w, spacing=0):
    size = start
    while size > 18:
        f = pick_font(candidates, size)
        w = sum(draw.textlength(ch, font=f) for ch in text) \
            + spacing * max(0, len(text) - 1)
        if w <= max_w:
            return f
        size -= 4
    return pick_font(candidates, size)


def draw_centered(draw, text, font, cx, y, fill, spacing=0):
    if spacing:
        widths = [draw.textlength(ch, font=font) for ch in text]
        x = cx - (sum(widths) + spacing * (len(text) - 1)) / 2
        for ch, w in zip(text, widths):
            draw.text((x, y), ch, font=font, fill=fill)
            x += w + spacing
    else:
        w = draw.textlength(text, font=font)
        draw.text((cx - w / 2, y), text, font=font, fill=fill)


def render(headline, sub, kicker, w, h, alert=False, frame_color=None,
           path=None):
    from PIL import Image, ImageDraw
    from datetime import datetime
    serifs = SERIFS_B if alert else SERIFS
    sans = SANS_B if alert else SANS
    bg = ALERT_BG if alert else BG
    frame = frame_color if frame_color else GOLD
    c_head = ALERT_HEAD if alert else CREAM
    c_sub = ALERT_SUB if alert else DIM
    c_kick = ALERT_KICK if alert else GOLD
    c_foot = ALERT_FOOT if alert else FAINT
    img = Image.new("RGB", (w, h), bg)
    d = ImageDraw.Draw(img)
    # thick ROUNDED double frame, scaled to the output size
    m = int(w * 0.024)
    rad = int(h * 0.055)
    d.rounded_rectangle([m, m, w - m - 1, h - m - 1], radius=rad,
                        outline=frame, width=max(8, int(h * 0.011)))
    m2 = m + int(w * 0.009)
    d.rounded_rectangle([m2, m2, w - m2 - 1, h - m2 - 1],
                        radius=max(4, rad - int(w * 0.009)),
                        outline=frame, width=max(3, int(h * 0.004)))
    cx = w / 2
    max_w = w * 0.84
    lines = headline.split("\n")
    y = h * 0.30
    if kicker:
        f = fit_font(d, kicker, sans, int(h * 0.032), max_w, spacing=12)
        draw_centered(d, kicker, f, cx, y, c_kick, spacing=12)
        y += h * 0.075
    f_h = fit_font(d, max(lines, key=len), serifs,
                   int(h * (0.098 if alert else 0.085)), max_w)
    line_h = f_h.size * 1.18
    for ln in lines:
        draw_centered(d, ln, f_h, cx, y, c_head)
        y += line_h
    if sub:
        y += h * 0.02
        f_s = fit_font(d, sub, serifs, int(h * 0.034), max_w)
        draw_centered(d, sub, f_s, cx, y, c_sub)
    foot = datetime.now().strftime("%A, %B %d · %I:%M %p").upper()
    f_f = fit_font(d, foot, sans, int(h * 0.022), max_w, spacing=4)
    draw_centered(d, foot, f_f, cx, h * 0.885, c_foot, spacing=4)
    path = path or OUT
    os.makedirs(os.path.dirname(path), exist_ok=True)
    # night filter, same as the board's (see board.py): a ~3300K
    # multiplicative tint; ~/board/tint_override "off" disables
    try:
        with open(os.path.join(HOME, "board", "tint_override")) as f:
            if f.read().strip() == "off":
                raise RuntimeError("tint off")
        lut = []
        for fct in (1.0, 0.68, 0.44):
            lut += [min(255, int(i * fct)) for i in range(256)]
        img = img.convert("RGB").point(lut)
    except RuntimeError:
        pass
    except Exception:
        pass
    img.save(path, optimize=True)
    return path


def ensure_chime():
    """Synthesize the arrival chime (soft E6 -> A6 sine pair, stdlib only)
    the first time it's needed; afterwards the WAV just lives here."""
    if os.path.exists(CHIME):
        return
    import math, struct, wave
    sr = 22050
    notes = [(1318.5, 0.00, 0.45), (1760.0, 0.16, 0.70)]  # E6, then A6
    total = int(sr * 0.95)
    buf = [0.0] * total
    for freq, start, dur in notes:
        s0 = int(sr * start)
        n = int(sr * dur)
        for i in range(n):
            t = i / sr
            env = min(1.0, t / 0.012) * math.exp(-3.2 * t / dur)
            buf[s0 + i] += 0.42 * env * math.sin(2 * math.pi * freq * t)
    with wave.open(CHIME, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(b"".join(
            struct.pack("<h", int(max(-1.0, min(1.0, s)) * 32767))
            for s in buf))


def play_chime():
    ensure_chime()
    try:
        # pin the HDMI device: ALSA's default on this Pi is the
        # 3.5mm jack, which played every chime into the void until
        # 2026-12-01
        subprocess.Popen(["aplay", "-q", "-D",
                          "default:CARD=vc4hdmi0", CHIME],
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except FileNotFoundError:
        pass  # alsa-utils missing: card still shows, just silently


def stop_pulse():
    # anchored exact match on the pulse driver's own cmdline — a loose
    # pkill -f 'announce/pulse.sh' also matches any shell whose command
    # text merely mentions the path (it killed the deploying shell once)
    subprocess.run(["pkill", "-f", "^/bin/bash " + PULSE + "$"],
                   capture_output=True)


def show(path, env):
    stop_pulse()
    swaymsg("workspace", "4", env=env)
    subprocess.run(["pkill", "-x", "swaybg"], capture_output=True)
    time.sleep(0.5)
    play_chime()
    swaymsg("exec", f"swaybg -o '*' -i {path} -m fill", env=env)


def show_alert(env):
    stop_pulse()
    swaymsg("workspace", "4", env=env)
    subprocess.run(["pkill", "-x", "swaybg"], capture_output=True)
    time.sleep(0.3)
    play_chime()
    swaymsg("exec", PULSE, env=env)


def dismiss(env):
    stop_pulse()
    subprocess.run(["pkill", "-x", "swaybg"], capture_output=True)
    swaymsg("reload", env=env)


def main():
    args = sys.argv[1:]
    if args and args[0] == "--dismiss":
        dismiss(sway_env())
        print("dismissed")
        return
    alert = False
    if args and args[0] == "--alert":
        alert = True
        args = args[1:]
    headline = args[0] if len(args) > 0 else "Announcement"
    sub = args[1] if len(args) > 1 else ""
    kicker = args[2] if len(args) > 2 else ("ALERT" if alert else "ANNOUNCEMENT")
    ensure_gui()
    env = sway_env()
    w, h = output_size(env)
    if alert:
        for i, color in enumerate(ALERT_FRAMES):
            render(headline, sub, kicker, w, h, alert=True,
                   frame_color=color,
                   path=os.path.join(HOME, "announce", f"alert-{i}.png"))
        show_alert(env)
        print(f"alert shown at {w}x{h} (pulsing)")
    else:
        path = render(headline, sub, kicker, w, h)
        show(path, env)
        print(f"shown: {path} at {w}x{h}")


if __name__ == "__main__":
    main()
