#!/usr/bin/env python3
"""Report data-card for musepi: reads ~/announce/report.json
{kicker, headline, lines: [[text, bold], ...], audio: filename}
renders a gold-frame summary card at panel resolution, displays it
on workspace 4 via swaybg, plays the chime, plays the audio with
pw-play (default sink = HDMI), then dismisses so boardd restores
the main board. Usage: report_card.py [--check] [report.json path]

A freshness gate runs before anything is shown or played (added
2026-12-05): the EOD delivery that evening rendered the 8-hour-old
MORNING spec and played the morning audio, because the new
report.json transfer had stalled as a .musegadget-partial and
nothing checked. A stale card is worse than no card: on any gate
failure the script prints CARD SKIPPED with the reasons and exits
2 without displaying or playing anything. --check runs only the
gate (exit 0 = pass, 2 = skip) and touches nothing."""
import glob, json, os, subprocess, sys, time
HOME = os.path.expanduser('~')
CARD = os.path.join(HOME, 'announce', 'report-card.png')
CHIME = os.path.join(HOME, 'announce', 'chime.wav')
GOLD = (201,168,106); CREAM = (242,239,230); DIM = (200,196,180); FAINT = (125,120,105); BG = (16,18,16)
SERIF_B = '/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf'
SANS = '/home/technick/.local/share/fonts/LiberationSans-Regular.ttf'
SANS_B = '/home/technick/.local/share/fonts/LiberationSans-Bold.ttf'

def gate(spec_path, spec):
    """Return a list of problems; empty means the spec belongs to
    the delivery happening now and may be shown."""
    problems = []
    now = time.time()
    try:
        spec_mtime = os.path.getmtime(spec_path)
    except OSError:
        return ['spec file missing: %s' % spec_path]
    age = now - spec_mtime
    d = os.path.dirname(spec_path) or '.'
    base = os.path.basename(spec_path)
    try:
        for f in os.listdir(d):
            if not f.endswith('.musegadget-partial'):
                continue
            core = f.lstrip('.')[:-len('.musegadget-partial')]
            p = os.path.join(d, f)
            if core == base and os.path.getmtime(p) > spec_mtime:
                problems.append(
                    'stalled transfer present: %s (the new spec '
                    'never landed)' % f)
    except OSError:
        pass
    audio = spec.get('audio')
    if not audio:
        problems.append('spec has no audio field')
    else:
        apath = audio if os.path.isabs(audio) else os.path.join(
            HOME, 'announce', audio)
        if not os.path.exists(apath):
            problems.append('audio file missing: %s' % audio)
        elif spec_mtime < os.path.getmtime(apath) - 600:
            problems.append(
                'spec is older than its audio by >10 min '
                '(stale spec, fresh audio)')
    if age > 1800:
        problems.append('spec is %.0f min old (>30 min cap)'
                        % (age / 60))
    return problems

def sway_env():
    env = dict(os.environ)
    for d in ['/run/user/1000', '/tmp/gui-xdg']:
        socks = glob.glob(os.path.join(d, 'sway-ipc.*.sock'))
        if socks:
            env['XDG_RUNTIME_DIR'] = d; env['SWAYSOCK'] = socks[0]; break
    else:
        env['XDG_RUNTIME_DIR'] = '/run/user/1000'
    return env

def swaymsg(*args, env):
    return subprocess.run(['swaymsg', *args], env=env, capture_output=True, text=True)

def output_size(env):
    try:
        outs = json.loads(swaymsg('-t', 'get_outputs', env=env).stdout)
        for o in outs:
            if o.get('current_mode') and not o.get('name','').startswith('HEADLESS'):
                return o['current_mode']['width'], o['current_mode']['height']
        for o in outs:
            if o.get('current_mode'):
                return o['current_mode']['width'], o['current_mode']['height']
    except Exception:
        pass
    return 3840, 2160

def render(spec, w, h):
    from PIL import Image, ImageDraw, ImageFont
    img = Image.new('RGB', (w, h), BG)
    d = ImageDraw.Draw(img)
    m = int(w * 0.024); rad = int(h * 0.055)
    d.rounded_rectangle([m, m, w-m-1, h-m-1], radius=rad, outline=GOLD, width=max(8, int(h*0.011)))
    m2 = m + int(w * 0.009)
    d.rounded_rectangle([m2, m2, w-m2-1, h-m2-1], radius=max(4, rad-int(w*0.009)), outline=GOLD, width=max(3, int(h*0.004)))
    cx = w / 2; max_w = w * 0.86
    def fit(text, path, start):
        size = start
        while size > 20:
            f = ImageFont.truetype(path, size)
            if d.textlength(text, font=f) <= max_w: return f
            size -= 4
        return ImageFont.truetype(path, size)
    def center(text, f, y, fill):
        d.text((cx - d.textlength(text, font=f)/2, y), text, font=f, fill=fill)
    y = h * 0.13
    kicker = spec.get('kicker', '')
    center(kicker, fit(kicker, SANS_B, int(h*0.030)), y, GOLD); y += h*0.065
    head = spec.get('headline', '')
    center(head, fit(head, SERIF_B, int(h*0.088)), y, CREAM); y += h*0.135
    for text, bold in spec.get('lines', []):
        f = fit(text, SANS_B if bold else SANS, int(h*0.036))
        center(text, f, y, CREAM if bold else DIM); y += h*0.062
    from datetime import datetime
    foot = datetime.now().strftime('%A, %B %d - %I:%M %p').upper()
    center(foot, fit(foot, SANS, int(h*0.022)), h*0.885, FAINT)
    try:
        with open(os.path.join(HOME, 'board', 'tint_override')) as fh:
            if fh.read().strip() == 'off': raise RuntimeError('off')
        lut = []
        for fct in (1.0, 0.68, 0.44):
            lut += [min(255, int(i*fct)) for i in range(256)]
        img = img.convert('RGB').point(lut)
    except RuntimeError:
        pass
    except Exception:
        pass
    img.save(CARD, optimize=True)
    return CARD

def main():
    args = [a for a in sys.argv[1:] if a != '--check']
    check_only = len(args) != len(sys.argv[1:])
    spec_path = args[0] if args else os.path.join(HOME, 'announce', 'report.json')
    with open(spec_path) as fh:
        spec = json.load(fh)
    problems = gate(spec_path, spec)
    if problems:
        print('CARD SKIPPED: %s' % '; '.join(problems))
        return 2
    print('gate ok: spec %.0fs old, audio pairing ok'
          % (time.time() - os.path.getmtime(spec_path)))
    if check_only:
        return 0
    env = sway_env()
    w, h = output_size(env)
    path = render(spec, w, h)
    print('card rendered', w, h, os.path.getsize(path))
    swaymsg('workspace', '4', env=env)
    subprocess.run(['pkill', '-x', 'swaybg'], capture_output=True); time.sleep(0.5)
    subprocess.Popen(['aplay', '-q', '-D', 'default:CARD=vc4hdmi0', CHIME], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    swaymsg('exec', "swaybg -o '*' -i %s -m fill" % path, env=env)
    time.sleep(1.5)
    audio = spec.get('audio')
    if audio:
        apath = audio if os.path.isabs(audio) else os.path.join(HOME, 'announce', audio)
        env2 = dict(os.environ); env2['XDG_RUNTIME_DIR'] = '/run/user/1000'
        r = subprocess.run(['pw-play', apath], env=env2, capture_output=True, text=True)
        print('audio played rc=%d' % r.returncode)
        time.sleep(2)
    subprocess.run(['pkill', '-x', 'swaybg'], capture_output=True)
    swaymsg('reload', env=env)
    print('dismissed; board restores via boardd')
    return 0

if __name__ == '__main__':
    sys.exit(main())
