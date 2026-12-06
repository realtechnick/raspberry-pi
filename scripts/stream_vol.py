#!/usr/bin/env python3
"""stream_vol.py <media.name-substring> <volume> — set a live
PipeWire stream's volume by matching its media.name in pw-dump.
Used by music-loop.sh to hold the background music at its own
level (~/board/music_volume) regardless of what WirePlumber's
shared Music-role restore slot currently holds. Polls up to 3s
for the stream to appear. Prints the wpctl readback."""
import json, os, subprocess, sys, time

def main():
    match, vol = sys.argv[1], sys.argv[2]
    env = dict(os.environ)
    env.setdefault('XDG_RUNTIME_DIR', '/run/user/1000')
    deadline = time.time() + 3
    while time.time() < deadline:
        try:
            out = subprocess.run(['pw-dump'], env=env,
                                 capture_output=True, text=True,
                                 timeout=3).stdout
            excl = match.startswith('!')
            for obj in json.loads(out):
                props = (obj.get('info') or {}).get('props') or {}
                mname = str(props.get('media.name', ''))
                if excl:
                    hit = (mname and match[1:] not in mname
                           and 'pw-play' in str(
                               props.get('application.name', '')))
                else:
                    hit = match in mname
                if hit:
                    subprocess.run(['wpctl', 'set-volume',
                                    str(obj['id']), vol],
                                   env=env, capture_output=True,
                                   timeout=3)
                    r = subprocess.run(['wpctl', 'get-volume',
                                        str(obj['id'])],
                                       env=env, capture_output=True,
                                       text=True, timeout=3)
                    print('node %s -> %s'
                          % (obj['id'], r.stdout.strip()))
                    return 0
        except Exception:
            pass
        time.sleep(0.2)
    print('stream not found: %s' % match)
    return 1

if __name__ == '__main__':
    sys.exit(main())
