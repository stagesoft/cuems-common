# SPDX-FileCopyrightText: 2026 Stagelab Coop SCCL
# SPDX-License-Identifier: GPL-3.0-or-later
# SPDX-FileContributor: Ion Reguera <ion@stagelab.coop>
"""cuems-usb-audio-level: a USB card gets every playback control at the standard
and unmuted; the on-board card (--analog) gets only its output stages, Master at
the standard and the other stages at 100%, and never its input pass-through
(Mic, Line), its HDMI switches (IEC958) or capture.

Hermetic: amixer, alsactl, udevadm, pgrep, systemctl and sleep are fakes on PATH;
the conf, the lock and /proc/asound/cards come from the script's environment
variables. The control lists are the real ones of test3 (FP530, ALC897,
2026-12-28) and of an N97 (ALC897 on the card that also carries HDMI)."""

import json
import os
import re
import stat
import subprocess
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
SCRIPT = Path(os.environ.get('CUEMS_COMMON_BIN', REPO / 'usr/lib/cuems/bin')) / 'cuems-usb-audio-level'
RULE = REPO / 'lib/udev/rules.d/90-cuems-usb-audio-level.rules'

PB = 'pvolume pswitch'
PB_JOINED = 'pvolume pvolume-joined pswitch pswitch-joined'

# name, capabilities, raw max, raw value, switch on
FP530 = [
    ("'Master',0", PB_JOINED, 87, 60, True),
    ("'Headphone',0", PB, 87, 87, True),
    ("'Front',0", PB, 87, 87, True),
    ("'Front Mic',0", PB, 31, 0, False),
    ("'Front Mic Boost',0", 'volume', 3, 0, None),
    ("'Surround',0", PB, 87, 87, True),
    ("'Center',0", PB_JOINED, 87, 87, True),
    ("'LFE',0", PB_JOINED, 87, 87, True),
    ("'Line',0", PB, 31, 0, False),
    ("'Line Boost',0", 'volume', 3, 0, None),
    ("'Capture',0", 'cvolume cswitch', 63, 39, None),
    ("'Capture',1", 'cvolume cswitch', 63, 0, None),
    ("'Auto-Mute Mode',0", 'enum', 0, 0, None),
    ("'Channel Mode',0", 'enum', 0, 0, None),
    ("'Input Source',0", 'cenum', 0, 0, None),
    ("'Loopback Mixing',0", 'enum', 0, 0, None),
    ("'Rear Mic',0", PB, 31, 0, False),
    ("'Rear Mic Boost',0", 'volume', 3, 0, None),
]

N97 = [
    ("'Master',0", PB_JOINED, 87, 60, True),
    ("'Headphone',0", PB, 87, 87, True),
    ("'Speaker',0", PB, 87, 87, True),
    ("'PCM',0", 'pvolume', 255, 252, None),
    ("'Front Mic',0", PB, 31, 0, False),
    ("'Front Mic Boost',0", 'volume', 3, 0, None),
    ("'Line Out',0", PB, 87, 87, True),
    ("'IEC958',0", 'pswitch pswitch-joined', 0, 0, False),
    ("'IEC958',1", 'pswitch pswitch-joined', 0, 0, False),
    ("'IEC958',2", 'pswitch pswitch-joined', 0, 0, False),
    ("'IEC958',3", 'pswitch pswitch-joined', 0, 0, False),
    ("'Capture',0", 'cvolume cswitch', 63, 39, None),
    ("'Auto-Mute Mode',0", 'enum', 0, 0, None),
    ("'Input Source',0", 'cenum', 0, 0, None),
    ("'Loopback Mixing',0", 'enum', 0, 0, None),
    ("'Rear Mic',0", PB, 31, 0, False),
    ("'Rear Mic Boost',0", 'volume', 3, 0, None),
]

# A UMC204HD-like USB card: two playback stages, both set.
USB = [
    ("'UMC204HD 192k Output',0", PB, 127, 127, False),
    ("'PCM',0", PB, 127, 127, True),
    ("'Mic',0", 'cvolume cswitch', 127, 64, None),
]

# The amixer fake: scontents, sget and sset on a JSON state; every sset is logged.
FAKE_AMIXER = r'''#!/usr/bin/env python3
import json, os, sys
state_path, log_path = os.environ['FAKE_AMIXER_STATE'], os.environ['FAKE_AMIXER_LOG']
args = sys.argv[1:]
mapped = '-M' in args
args = [a for a in args if a != '-M']
assert args[0] == '-c', args
args = args[2:]
state = json.load(open(state_path))
def show(c):
    out = [f"Simple mixer control {c['name']}", f"  Capabilities: {c['caps']}"]
    caps = c['caps'].split()
    sw = (' [on]' if c['on'] else ' [off]') if 'pswitch' in caps else ''
    if 'pvolume' in caps:
        pct = round(100 * c['value'] / c['max'])
        db = c.get('max_db', 0.0) - 0.75 * (c['max'] - c['value'])
        out.append(f"  Limits: Playback 0 - {c['max']}")
        out.append(f"  Front Left: Playback {c['value']} [{pct}%] [{db:.2f}dB]{sw}")
    elif 'pswitch' in caps:
        out.append(f"  Mono: Playback{sw}")
    return '\n'.join(out)
if args[0] == 'scontents':
    print('\n'.join(show(c) for c in state))
    sys.exit(0)
c = next((c for c in state if c['name'] == args[1]), None)
if c is None:
    sys.exit(1)
if args[0] == 'sget':
    print(show(c))
    sys.exit(0)
if args[0] == 'sset':
    with open(log_path, 'a') as log:
        log.write(json.dumps([c['name']] + args[2:] + (['-M'] if mapped else [])) + '\n')
    if args[2:] == ['playback', 'unmute']:
        c['on'] = True
    elif args[2].endswith('dB'):
        steps = round((c.get('max_db', 0.0) - float(args[2][:-2])) / 0.75)
        c['value'] = max(0, min(c['max'], c['max'] - steps))
    else:
        c['value'] = round(c['max'] * int(args[2].rstrip('%')) / 100)
    json.dump(state, open(state_path, 'w'))
    sys.exit(0)
sys.exit(2)
'''


# The fake systemctl (is-system-running --wait, the wait before the check after
# startup) replays FAKE_LATE_RESTORE over the state once, as a late alsa-restore.
FAKE_SYSTEMCTL = r'''#!/usr/bin/env python3
import json, os
late = os.environ.get('FAKE_LATE_RESTORE')
if late:
    path = os.environ['FAKE_AMIXER_STATE']
    state = json.load(open(path))
    for c in state:
        c.update(json.loads(late).get(c['name'], {}))
    json.dump(state, open(path, 'w'))
'''


def make_fakes(tmp):
    bin_dir = tmp / 'bin'
    bin_dir.mkdir()
    scripts = {
        'amixer': FAKE_AMIXER,
        'alsactl': '#!/bin/sh\necho "alsactl $*" >> "$FAKE_ALSACTL_LOG"\n',
        'udevadm': '#!/bin/sh\nexit 0\n',
        'pgrep': '#!/bin/sh\nexit 1\n',
        'systemctl': FAKE_SYSTEMCTL,
        'sleep': '#!/bin/sh\nexit 0\n',
    }
    for name, text in scripts.items():
        path = bin_dir / name
        path.write_text(text)
        path.chmod(path.stat().st_mode | stat.S_IXUSR)
    return bin_dir


def run(tmp, card, controls, args=(), conf=None, card_listed=True, late_restore=None, max_db=None):
    bin_dir = make_fakes(tmp)
    state = tmp / 'state.json'
    state.write_text(json.dumps([dict(name=n, caps=c, max=m, value=v, on=o,
                                      max_db=(max_db or {}).get(n, 0.0))
                                 for n, c, m, v, o in controls]))
    cards = tmp / 'cards'
    cards.write_text(f' 0 [HDMI           ]: HDA-Intel - HD-Audio Generic\n'
                     + (f' 1 [{card:<15}]: HDA-Intel - HD-Audio Generic\n' if card_listed else ''))
    conf_path = tmp / 'usb-audio-level.conf'
    conf_path.write_text(conf if conf is not None else 'enabled=true\nlevel_percent=80\nskip_cards=""\n')
    env = dict(os.environ,
               PATH=f'{bin_dir}:{os.environ["PATH"]}',
               FAKE_AMIXER_STATE=str(state), FAKE_AMIXER_LOG=str(tmp / 'sset.log'),
               FAKE_ALSACTL_LOG=str(tmp / 'alsactl.log'),
               CUEMS_USB_AUDIO_LEVEL_CONF=str(conf_path),
               CUEMS_USB_AUDIO_LEVEL_LOCK=str(tmp / 'lock'),
               CUEMS_ASOUND_CARDS=str(cards),
               FAKE_LATE_RESTORE=json.dumps(late_restore) if late_restore else '')
    proc = subprocess.run(['bash', str(SCRIPT), *args, card], env=env,
                          capture_output=True, text=True, timeout=60)
    log = tmp / 'sset.log'
    ssets = [json.loads(line) for line in log.read_text().splitlines()] if log.exists() else []
    final = {c['name']: c for c in json.loads(state.read_text())}
    return proc, ssets, final


def touched(ssets):
    return {s[0] for s in ssets}


def test_fp530_analog_sets_master_to_the_standard_and_the_other_outputs_to_100(tmp_path):
    proc, ssets, final = run(tmp_path, 'Analog', FP530, args=['--analog'])
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert ["'Master',0", '80%', '-M'] in ssets
    for name in ("'Headphone',0", "'Front',0", "'Surround',0", "'Center',0", "'LFE',0"):
        assert [name, '100%', '-M'] in ssets
        assert [name, 'playback', 'unmute'] in ssets
    assert final["'Master',0"]['value'] == round(87 * 0.8) and final["'Master',0"]['on']
    assert (tmp_path / 'alsactl.log').read_text().strip() == 'alsactl store Analog'


@pytest.mark.parametrize('controls', [FP530, N97], ids=['fp530', 'n97'])
def test_analog_never_touches_inputs_hdmi_or_capture(tmp_path, controls):
    proc, ssets, final = run(tmp_path, 'Analog', controls, args=['--analog'])
    assert proc.returncode == 0, proc.stdout + proc.stderr
    never = {n for n, *_ in controls
             if re.match(r"'(Front Mic|Rear Mic|Line|IEC958|Capture|.* Boost)',", n)}
    assert never and not touched(ssets) & never
    for name in never:
        assert {k: final[name][k] for k in ('name', 'caps', 'max', 'value', 'on')} == dict(
            zip(('name', 'caps', 'max', 'value', 'on'), next(c for c in controls if c[0] == name)))
    assert "left as they are (not an output stage):" in proc.stdout
    assert "'Front Mic',0" in proc.stdout and "'Rear Mic',0" in proc.stdout


def test_n97_analog_sets_line_out_speaker_and_pcm_to_100(tmp_path):
    proc, ssets, _ = run(tmp_path, 'Analog', N97, args=['--analog'])
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert ["'Master',0", '80%', '-M'] in ssets
    for name in ("'Headphone',0", "'Speaker',0", "'Line Out',0", "'PCM',0"):
        assert [name, '100%', '-M'] in ssets
    assert touched(ssets) == {"'Master',0", "'Headphone',0", "'Speaker',0", "'Line Out',0", "'PCM',0"}


def test_analog_without_master_puts_every_output_stage_at_the_standard(tmp_path):
    controls = [c for c in FP530 if c[0] != "'Master',0"]
    proc, ssets, _ = run(tmp_path, 'Analog', controls, args=['--analog'])
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert {tuple(s) for s in ssets if s[1] != 'playback'} == {
        (n, '80%', '-M') for n in ("'Headphone',0", "'Front',0", "'Surround',0", "'Center',0", "'LFE',0")}


def test_analog_follows_level_percent(tmp_path):
    proc, ssets, _ = run(tmp_path, 'Analog', FP530, args=['--analog'],
                         conf='level_percent=70\n')
    assert proc.returncode == 0
    assert ["'Master',0", '70%', '-M'] in ssets and ["'Front',0", '100%', '-M'] in ssets


@pytest.mark.parametrize('conf', ['skip_cards="Analog"\n', 'skip_cards="HID Analog"\n', 'enabled=false\n'])
def test_analog_skipped_or_disabled_sets_nothing(tmp_path, conf):
    proc, ssets, _ = run(tmp_path, 'Analog', FP530, args=['--analog'], conf=conf)
    assert proc.returncode == 0 and ssets == []
    assert not (tmp_path / 'alsactl.log').exists()


def test_a_usb_card_still_gets_every_playback_control_at_the_standard(tmp_path):
    proc, ssets, final = run(tmp_path, 'U192k', USB)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert ["'UMC204HD 192k Output',0", '80%', '-M'] in ssets and ["'PCM',0", '80%', '-M'] in ssets
    assert ["'UMC204HD 192k Output',0", 'playback', 'unmute'] in ssets
    assert "'Mic',0" not in touched(ssets)
    assert 'USB card U192k appeared' in proc.stdout


def test_without_analog_every_playback_control_of_the_card_is_set(tmp_path):
    """The USB mode is unchanged: it does not know inputs from outputs, which is
    why the on-board card needs --analog."""
    _, ssets, _ = run(tmp_path, 'Analog', FP530)
    assert {"'Front Mic',0", "'Line',0", "'Rear Mic',0"} <= touched(ssets)


def test_analog_caps_a_stage_whose_100_percent_is_above_0db(tmp_path):
    proc, ssets, final = run(tmp_path, 'Analog', FP530, args=['--analog'],
                             max_db={"'Front',0": 6.0})
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert ["'Front',0", '100%', '-M'] in ssets and ["'Front',0", '0dB'] in ssets
    assert final["'Front',0"]['value'] == 87 - 8  # 6 dB = 8 steps of 0.75 dB below the top
    assert "capped at 0 dB" in proc.stdout
    # stages whose top is 0 dB get no 0dB write; Master is never capped
    assert ["'Headphone',0", '0dB'] not in ssets and ["'Master',0", '0dB'] not in ssets


def test_analog_sets_again_after_a_late_restore_and_still_skips_the_inputs(tmp_path):
    late = {"'Master',0": {'value': 30}, "'Front',0": {'on': False},
            "'Front Mic',0": {'value': 20, 'on': True}}
    proc, ssets, final = run(tmp_path, 'Analog', FP530, args=['--analog'], late_restore=late)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert 'after startup: found' in proc.stdout and 'set again and stored' in proc.stdout
    assert ssets.count(["'Master',0", '80%', '-M']) == 2
    assert ssets.count(["'Front',0", '100%', '-M']) == 2
    assert ssets.count(["'Front',0", 'playback', 'unmute']) == 2
    assert "'Front Mic',0" not in touched(ssets)
    assert final["'Master',0"]['value'] == round(87 * 0.8) and final["'Front',0"]['on']
    # the input the late restore changed is left as it found it
    assert final["'Front Mic',0"]['value'] == 20 and final["'Front Mic',0"]['on']
    assert (tmp_path / 'alsactl.log').read_text().split('\n').count('alsactl store Analog') == 2


@pytest.mark.parametrize('argv', [['--analog'], ['--analog', 'Analog', 'extra'], ['bad-id']])
def test_bad_arguments_exit_1_and_set_nothing(tmp_path, argv):
    bin_dir = make_fakes(tmp_path)
    env = dict(os.environ, PATH=f'{bin_dir}:{os.environ["PATH"]}',
               FAKE_AMIXER_STATE=str(tmp_path / 'none'), FAKE_AMIXER_LOG=str(tmp_path / 'sset.log'),
               CUEMS_USB_AUDIO_LEVEL_LOCK=str(tmp_path / 'lock'))
    proc = subprocess.run(['bash', str(SCRIPT), *argv], env=env, capture_output=True, text=True)
    assert proc.returncode == 1 and 'usage:' in proc.stdout
    assert not (tmp_path / 'sset.log').exists()


def test_a_card_that_never_comes_exits_1(tmp_path):
    proc, ssets, _ = run(tmp_path, 'Analog', FP530, args=['--analog'], card_listed=False)
    assert proc.returncode == 1 and ssets == []


def rule_lines():
    return [line for line in RULE.read_text().splitlines() if line and not line.startswith('#')]


def test_the_udev_rule_has_a_usb_line_and_an_analog_line():
    usb, analog = rule_lines()
    assert 'SUBSYSTEMS=="usb"' in usb and '--analog' not in usb
    assert 'ATTR{id}=="Analog"' in analog and 'SUBSYSTEMS=="usb"' not in analog
    assert analog.endswith('/usr/lib/cuems/bin/cuems-usb-audio-level --analog $attr{id}"')
    for line in (usb, analog):
        assert line.startswith('ACTION=="add", SUBSYSTEM=="sound", KERNEL=="card[0-9]*",')
        assert '--unit=cuems-usb-audio-level-$env{SEQNUM}' in line
        assert '-p After=alsa-restore.service' in line


def test_the_analog_rule_runs_after_the_rule_that_names_the_card():
    # 70-cuems-analog-card.rules (the first boot, cuems-platform) sets the id; this
    # rule file must sort after it to see it.
    assert RULE.name > '70-cuems-analog-card.rules'
    platform = (REPO / 'usr/bin/cuems-platform').read_text()
    assert "ANALOG_RULE = 'etc/udev/rules.d/70-cuems-analog-card.rules'" in platform
    assert "ANALOG_ID = 'Analog'" in platform
