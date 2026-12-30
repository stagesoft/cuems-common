# SPDX-FileCopyrightText: 2026 Stagelab Coop SCCL
# SPDX-License-Identifier: GPL-3.0-or-later
# SPDX-FileContributor: Ion Reguera <ion@stagelab.coop>

"""The package build must never run the Makefile at the root of this repository.

That Makefile builds and cleans the whole CUEMS workspace: its `clean` removes
git worktrees outside this repository. debhelper runs `make clean` (and
`install`, `test`) on its own when it finds one, unless the step is overridden
with an empty rule.
"""

import pathlib
import re

import pytest

REPO = pathlib.Path(__file__).resolve().parent.parent
STEPS = ('configure', 'build', 'test', 'install', 'clean')


def override_body(step):
    """The recipe lines of override_dh_auto_<step>, or None when there is none."""
    rules = (REPO / 'debian/rules').read_text()
    match = re.search(rf'^override_dh_auto_{step}:[ \t]*\n((?:\t.*\n|[ \t]*#.*\n)*)', rules, re.M)
    if not match:
        return None
    return [line for line in match.group(1).splitlines() if line.startswith('\t')]


@pytest.mark.parametrize('step', STEPS)
def test_debhelper_never_runs_make_here(step):
    body = override_body(step)
    assert body is not None, f'override_dh_auto_{step} is missing'
    assert body == [], f'override_dh_auto_{step} must do nothing, it runs: {body}'


def test_the_makefile_is_still_the_one_this_protects_against():
    text = (REPO / 'Makefile').read_text()
    assert re.search(r'^clean:', text, re.M) and 'rm -rf' in text


def test_postinst_enables_the_midiconnector():
    """WantedBy= alone never links it: the postinst has no debhelper token
    and cuems-midi-connector ships no postinst, so a base-image box had MTC
    wiring off (test3, 2026-12-09)."""
    postinst = (REPO / 'debian/postinst').read_text()
    assert re.search(r'^\s*systemctl enable cuems-midiconnector\.service\b', postinst, re.M)


def test_postinst_never_names_the_debhelper_token():
    """dh_installdeb replaces the token wherever it stands, inside a comment
    too. This postinst starts nothing on purpose (role targets decide); a
    token here, even in a comment, adds debhelper's block, which enables and
    (re)starts every unit of the package at configure, the controller engine
    on nodes and the first-boot units included (1.3.0-32 build, 2026-12-10)."""
    postinst = (REPO / 'debian/postinst').read_text()
    assert '#' + 'DEBHELPER' + '#' not in postinst


def control_field(name):
    """The comma-separated relations of a cuems-common control field, names only."""
    lines = [line for line in (REPO / 'debian/control').read_text().splitlines()
             if not line.startswith('#')]
    value, inside = [], False
    for line in lines:
        if line.startswith(name + ':'):
            inside = True
            value.append(line.split(':', 1)[1])
        elif inside and line[:1] in (' ', '\t'):
            value.append(line)
        else:
            inside = False
    return {rel.strip().split()[0] for rel in ' '.join(value).split(',') if rel.strip()}


def test_what_cuems_displays_on_calls_is_recommended_not_required():
    """curl and jq: an offline dpkg -i upgrade must not fail for them (Recommends),
    and the image recipe installs them on purpose."""
    script = (REPO / 'usr/bin/cuems-displays-on').read_text()
    assert 'for tool in curl jq' in script
    assert {'curl', 'jq'} <= control_field('Recommends')
    assert not {'curl', 'jq'} & control_field('Depends')


@pytest.mark.parametrize('unit', ('jackd-cuems', 'jack-alsa-bridges', 'cuems-node-engine'))
def test_units_with_jack_threads_may_run_them_in_real_time(unit):
    """A child inherits the unit's limits: cuems-node-engine starts the audio
    players and the mixer, and without the limit JACK falls back to ordinary
    scheduling with one journal line and no error (1amfwm7u97r)."""
    text = (REPO / f'etc/systemd/system/{unit}.service').read_text()
    service = re.search(r'^\[Service\]$(.*?)(?=^\[|\Z)', text, re.M | re.S).group(1)
    assert re.findall(r'^LimitRTPRIO=(.*)$', service, re.M) == ['95']
