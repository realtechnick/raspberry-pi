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
PREROLL = os.path.join(HOME, 'announce', 'preroll2.wav')
def _bg_music_state():
    """(pids, soloist_playing): the christmas loop's pw-play pids,
    and whether Soloist is actively playing right now."""
    pids = []
    for pid in os.listdir('/proc'):
        if not pid.isdigit():
            continue
        try:
            with open('/proc/%s/cmdline' % pid, 'rb') as fh:
                cmd = fh.read().replace(b'\0', b' ').decode('utf-8',
                                                             'replace')
        except OSError:
            continue
        if 'pw-play' in cmd and 'themes/christmas/tunes' in cmd:
            pids.append(int(pid))
    solo = False
    try:
        r = subprocess.run([os.path.join(HOME, 'soloist', 'soloist'),
                            'ctl', 'now', '--json'],
                           capture_output=True, text=True, timeout=4)
        st = json.loads(r.stdout)
        solo = bool(st.get('is_active')) and st.get('status') == 'playing'
    except Exception:
        solo = False
    return pids, solo


def pause_background(deadman_secs=240):
    """Freeze the christmas loop (SIGSTOP its pw-play) and pause
    Soloist, so report / announcement audio owns the speakers.
    Returns a token for resume_background(). Fail-open: any error
    leaves the music exactly as it was. (Boss, 2026-12-06: the
    midday report played inaudibly UNDER the christmas loop.)
    A systemd dead-man's switch unfreezes the loop after
    deadman_secs no matter what happens to this process -- the
    first live test's launcher was killed mid-report and left
    the music frozen, so the resume must not depend on us."""
    import signal
    try:
        pids, solo = _bg_music_state()
        for pid in pids:
            try:
                os.kill(pid, signal.SIGSTOP)
            except OSError:
                pass
        if pids:
            env3 = dict(os.environ)
            env3.setdefault('XDG_RUNTIME_DIR', '/run/user/1000')
            env3.setdefault('DBUS_SESSION_BUS_ADDRESS',
                            'unix:path=/run/user/1000/bus')
            subprocess.run(['systemd-run', '--user', '--collect',
                            '--on-active=%ds' % deadman_secs,
                            'pkill', '-CONT', '-f',
                            'themes/christmas/tunes'],
                           env=env3, capture_output=True, timeout=6)
        if solo:
            subprocess.run([os.path.join(HOME, 'soloist', 'soloist'),
                            'ctl', 'pause'],
                           capture_output=True, timeout=4)
        if pids or solo:
            print('background paused (loop pids %s, soloist %s)'
                  % (pids, solo))
        return (pids, solo)
    except Exception:
        return ([], False)


def resume_background(token):
    import signal
    pids, solo = token or ([], False)
    for pid in pids:
        try:
            os.kill(pid, signal.SIGCONT)
        except OSError:
            pass
    if solo:
        try:
            subprocess.run([os.path.join(HOME, 'soloist', 'soloist'),
                            'ctl', 'play'],
                           capture_output=True, timeout=4)
        except Exception:
            pass

GOLD = (201,168,106); CREAM = (242,239,230); DIM = (200,196,180); FAINT = (125,120,105); BG = (16,18,16)
SERIF_B = '/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf'
SANS = '/home/technick/.local/share/fonts/LiberationSans-Regular.ttf'
SANS_B = '/home/technick/.local/share/fonts/LiberationSans-Bold.ttf'


REPORT_VOL = '0.25'  # Boss, 2026-12-18: reports at 1.0 were
# "crazy loud" -- the assert below exists to defeat the
# WirePlumber restore slot, but the level it asserts is his.


def assert_stream_volume(apath, env):
    """pw-play asks for full volume, but WirePlumber restores a
    saved Music-role stream volume (0.125 here, a Soloist-era
    leftover) over the top of it -- which buried the 2026-12-06
    midday report under the christmas loop even though pw-play
    ran clean for the full two minutes. Find our stream in
    pw-dump by media.name and set it to REPORT_VOL explicitly."""
    base = os.path.basename(apath)
    deadline = time.time() + 3
    while time.time() < deadline:
        try:
            out = subprocess.run(['pw-dump'], env=env,
                                 capture_output=True, text=True,
                                 timeout=3).stdout
            for obj in json.loads(out):
                props = (obj.get('info') or {}).get('props') or {}
                if base in str(props.get('media.name', '')):
                    subprocess.run(['wpctl', 'set-volume',
                                    str(obj['id']), REPORT_VOL],
                                   env=env, capture_output=True,
                                   timeout=3)
                    print('stream volume asserted %s (node %s)'
                          % (REPORT_VOL, obj['id']))
                    return True
        except Exception:
            pass
        time.sleep(0.2)
    print('stream volume assert: stream not found')
    return False


def relevel_music(env):
    """The report's volume assert rewrites WirePlumber's shared
    Music-role restore slot to 1.0; put the background music's
    own level back (~/board/music_volume, default 0.25) so it
    doesn't resume at full blast. music-loop.sh also asserts
    per track — this is the instant path."""
    try:
        with open(os.path.join(HOME, 'board', 'music_volume')) as fh:
            vol = fh.read().strip() or '0.25'
    except OSError:
        vol = '0.25'
    deadline = time.time() + 3
    while time.time() < deadline:
        try:
            out = subprocess.run(['pw-dump'], env=env,
                                 capture_output=True, text=True,
                                 timeout=3).stdout
            for obj in json.loads(out):
                props = (obj.get('info') or {}).get('props') or {}
                if 'themes/christmas/tunes' in str(
                        props.get('media.name', '')):
                    subprocess.run(['wpctl', 'set-volume',
                                    str(obj['id']), vol],
                                   env=env, capture_output=True,
                                   timeout=3)
                    print('music re-leveled to %s (node %s)'
                          % (vol, obj['id']))
                    return
        except Exception:
            pass
        time.sleep(0.2)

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
    token = pause_background(300)
    try:
        swaymsg('workspace', '4', env=env)
        subprocess.run(['pkill', '-x', 'swaybg'], capture_output=True); time.sleep(0.5)
        _cenv = dict(os.environ); _cenv['XDG_RUNTIME_DIR'] = '/run/user/1000'
        subprocess.Popen(['pw-play', CHIME], env=_cenv, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        swaymsg('exec', "swaybg -o '*' -i %s -m fill" % path, env=env)
        time.sleep(1.5)
        audio = spec.get('audio')
        if audio:
            apath = audio if os.path.isabs(audio) else os.path.join(HOME, 'announce', audio)
            env2 = dict(os.environ); env2['XDG_RUNTIME_DIR'] = '/run/user/1000'
            # the HDMI sink sits suspended when idle and its wake-up
            # eats the first 1-2s of whatever plays (Boss, 2026-12-06):
            # burn 2s of silence on the wake so Gong's first words land
            if os.path.exists(PREROLL):
                subprocess.run(['pw-play', PREROLL], env=env2,
                               capture_output=True)
            proc = subprocess.Popen(['pw-play', apath], env=env2)
            assert_stream_volume(apath, env2)
            rc = proc.wait()
            print('audio played rc=%d' % rc)
            time.sleep(2)
        subprocess.run(['pkill', '-x', 'swaybg'], capture_output=True)
        swaymsg('reload', env=env)
        print('dismissed; board restores via boardd')
    finally:
        resume_background(token)
        env2 = dict(os.environ); env2['XDG_RUNTIME_DIR'] = '/run/user/1000'
        relevel_music(env2)
    return 0

if __name__ == '__main__':
    sys.exit(main())
