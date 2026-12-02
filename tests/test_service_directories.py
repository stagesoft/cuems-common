# SPDX-FileCopyrightText: 2026 Stagelab Coop SCCL
# SPDX-License-Identifier: GPL-3.0-or-later
# SPDX-FileContributor: Ion Reguera <ion@stagelab.coop>

"""The directories the services need, on a box that never had them.

A box installed from zero has only what packages make: no directory left by hand
on an older system, and no login user from one. The faults below were seen on the
first such install.
"""

import pathlib
import re
import subprocess

import pytest

REPO = pathlib.Path(__file__).resolve().parent.parent
POSTINST = (REPO / 'debian/postinst').read_text()
VC_UNIT = REPO / 'etc/systemd/system/cuems-videocomposer.service'
RTPMIDID = REPO / 'etc/systemd/system/rtpmidid.service.d/cuems-node-group.conf'


def active(path):
    return [line.strip() for line in path.read_text().splitlines()
            if line.strip() and not line.lstrip().startswith('#')]


# --- the project library ---------------------------------------------------------

def library_block():
    found = re.search(r'^# BEGIN cuems library\n(.*?)^# END cuems library\n', POSTINST,
                      re.M | re.S)
    assert found, 'the postinst has no block that makes the library'
    return found.group(1)


def run_block(root):
    """The block under `set -e`, on a temporary root; install(1) is recorded, and
    only makes the directory: giving it away needs root."""
    script = ('set -e\n'
              'install() { echo "install $*"; for a; do last=$a; done; mkdir -p "$last"; }\n'
              + library_block().replace('/opt/cuems_library', str(root / 'cuems_library')))
    return subprocess.run(['sh', '-c', script], capture_output=True, text=True, check=True).stdout


def test_a_fresh_box_gets_a_library_the_services_can_write(tmp_path):
    out = run_block(tmp_path)
    assert (tmp_path / 'cuems_library').is_dir()
    assert '-d -m 0755 -o cuems -g cuems' in out


def test_a_library_that_is_there_is_left_exactly_as_it_is(tmp_path):
    (tmp_path / 'cuems_library').mkdir(mode=0o700)
    assert run_block(tmp_path) == ''
    assert (tmp_path / 'cuems_library').stat().st_mode & 0o777 == 0o700


def test_a_library_that_is_a_link_is_left_alone_even_if_its_disk_is_away(tmp_path):
    (tmp_path / 'cuems_library').symlink_to(tmp_path / 'not-mounted')
    assert run_block(tmp_path) == ''
    assert (tmp_path / 'cuems_library').is_symlink()


def test_the_library_is_made_on_every_configure_not_only_the_first():
    """At the top level of the script: nothing opened before the block is still open."""
    before = POSTINST[:POSTINST.index('# BEGIN cuems library')]
    for opens, closes in ((r'^if\b', r'^fi\b'), (r'^case\b', r'^esac\b'),
                          (r'^(?:for|while)\b', r'^done\b'), (r'\{[ \t]*$', r'^\}')):
        # One line that opens and closes counts on neither side.
        text = re.sub(r'^.*?(?:;[ \t]*(?:fi|esac|done)\b).*$', '', before, flags=re.M)
        assert len(re.findall(opens, text, re.M)) == len(re.findall(closes, text, re.M)), opens


@pytest.mark.parametrize('unit', ['cuems-controller-engine', 'cuems-editor',
                                  'cuems-node-engine', 'cuems-midiconnector'])
def test_these_services_cannot_start_without_it(unit):
    """Why the package must make it: systemd refuses to start them otherwise."""
    text = (REPO / f'etc/systemd/system/{unit}.service').read_text()
    assert re.search(r'^ReadWritePaths=/opt/cuems_library\b', text, re.M)


# --- what no package may count on --------------------------------------------------

def shipped_tmpfiles_rules():
    """The rules the PACKAGE installs: a file in the source that debian/install
    does not name reaches no box (etc/tmpfiles.d/cuems-tmp.conf is one)."""
    return [REPO / line.split()[0] for line in (REPO / 'debian/install').read_text().splitlines()
            if line.startswith('etc/tmpfiles.d/')]


def test_no_shipped_tmpfiles_rule_names_a_login_user():
    rules = shipped_tmpfiles_rules()
    assert rules
    for path in rules:
        assert not [l for l in active(path) if 'stagelab' in l.split()], path.name


# --- /run/cuems -------------------------------------------------------------------

def declared(path, key):
    return [l.split('=', 1)[1] for l in active(path) if l.startswith(f'{key}=')]


def test_rtpmidid_does_not_claim_the_composers_runtime_directory():
    """systemd gives a RuntimeDirectory to the unit's user at each start: rtpmidid,
    another user, took /run/cuems while the composer was starting."""
    assert 'cuems' not in ' '.join(declared(RTPMIDID, 'RuntimeDirectory')).split()
    assert declared(VC_UNIT, 'RuntimeDirectory') == ['cuems']


def test_stopping_the_composer_does_not_delete_the_others_files():
    """rtpmidid.ini and hostapd.conf live there too."""
    assert declared(VC_UNIT, 'RuntimeDirectoryPreserve') == ['yes']


def test_the_rtpmidid_helper_makes_the_directory_itself():
    helper = (REPO / 'usr/lib/cuems/bin/cuems-write-rtpmidid-config').read_text()
    assert 'mkdir -p "${RUNTIME_DIR}"' in helper
    assert any(l.startswith('ExecStartPre=+') and l.endswith('cuems-write-rtpmidid-config')
               for l in active(RTPMIDID))
