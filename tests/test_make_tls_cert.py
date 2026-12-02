# SPDX-FileCopyrightText: 2026 Stagelab Coop SCCL
# SPDX-License-Identifier: GPL-3.0-or-later
# SPDX-FileContributor: Ion Reguera <ion@stagelab.coop>
"""cuems-make-tls-cert: a new certificate says FormitGo; an old one that names
the product is made again (the old pair is kept beside it); any other is kept.
Hermetic: the paths come from CUEMS_TLS_CERT / CUEMS_TLS_KEY in a temp dir."""

import os
import subprocess
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
SCRIPT = Path(os.environ.get('CUEMS_COMMON_BIN', REPO / 'usr/lib/cuems/bin')) / 'cuems-make-tls-cert'


def run(tmp):
    env = dict(os.environ, CUEMS_TLS_CERT=str(tmp / 'c.crt'), CUEMS_TLS_KEY=str(tmp / 'c.key'))
    subprocess.run(['sh', str(SCRIPT)], env=env, check=True, capture_output=True)


def subject(tmp):
    return subprocess.run(['openssl', 'x509', '-noout', '-subject', '-in', str(tmp / 'c.crt')],
                          capture_output=True, text=True, check=True).stdout


def make(tmp, subj):
    subprocess.run(['openssl', 'req', '-x509', '-nodes', '-days', '1', '-newkey', 'rsa:2048',
                    '-keyout', str(tmp / 'c.key'), '-out', str(tmp / 'c.crt'), '-subj', subj],
                   check=True, capture_output=True)


def test_a_new_certificate_says_formitgo(tmp_path):
    run(tmp_path)
    assert 'formitgo.local' in subject(tmp_path) and 'cuems' not in subject(tmp_path).lower()


@pytest.mark.parametrize('subj', ['/C=ES/O=CUEMS/CN=cuems.local', '/C=ES/O=Other/CN=cuems.local'])
def test_an_old_certificate_naming_the_product_is_made_again(tmp_path, subj):
    make(tmp_path, subj)
    run(tmp_path)
    assert 'formitgo.local' in subject(tmp_path)
    assert (tmp_path / 'c.crt.pre-formitgo').is_file() and (tmp_path / 'c.key.pre-formitgo').is_file()


@pytest.mark.parametrize('subj', ['/O=Venue/CN=sala.example', '/O=FormitGo/CN=formitgo.local'])
def test_any_other_certificate_is_kept(tmp_path, subj):
    make(tmp_path, subj)
    before = (tmp_path / 'c.crt').read_bytes()
    run(tmp_path)
    assert (tmp_path / 'c.crt').read_bytes() == before
    assert not (tmp_path / 'c.crt.pre-formitgo').exists()


def test_the_shipped_vhosts_and_sshd_say_formitgo_and_forward_locally():
    for name in ('cuems-ui.conf', 'cuems-ui-ssl.conf'):
        text = (REPO / 'etc/apache2/sites-available' / name).read_text()
        assert 'ServerName formitgo.local' in text and 'ServerName cuems.local' not in text
    sshd = (REPO / 'etc/ssh/sshd_config.d/50-cuems.conf').read_text()
    assert 'AllowTcpForwarding local' in sshd and 'PermitOpen' not in sshd.replace('PermitOpen takes', '')
