# SPDX-FileCopyrightText: 2026 Stagelab Coop SCCL
# SPDX-License-Identifier: GPL-3.0-or-later
# SPDX-FileContributor: Ion Reguera <ion@stagelab.coop>
"""cuems-write-hostapd-config: the public SSID says FormitGo, never "cuems".

Hermetic: cluster.conf is a temp file. No rendered SSID may contain "cuems".
"""

import importlib.machinery
import importlib.util
import os
import sys
from pathlib import Path

import pytest

sys.dont_write_bytecode = True

REPO = Path(__file__).resolve().parent.parent
BIN_DIR = Path(os.environ.get('CUEMS_COMMON_BIN', REPO / 'usr/lib/cuems/bin'))
SCRIPT = BIN_DIR / 'cuems-write-hostapd-config'


@pytest.fixture
def writer(tmp_path, monkeypatch):
    loader = importlib.machinery.SourceFileLoader('hostapd_writer', str(SCRIPT))
    spec = importlib.util.spec_from_loader('hostapd_writer', loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    monkeypatch.setattr(mod, 'CLUSTER_CONF', tmp_path / 'cluster.conf')
    return mod


def ssid(writer, text):
    if text is not None:
        writer.CLUSTER_CONF.write_text(text)
    out = writer.derive_ssid()
    assert 'cuems' not in out.lower()
    return out


@pytest.mark.parametrize('conf,expected', [
    (None, 'FormitGo'),
    ('cluster_name=default\n', 'FormitGo'),
    ('cluster_name=alquiler3\n', 'FormitGo-alquiler3'),
    ('cluster_name=alquiler3\nssid=FormitGo deposit\n', 'FormitGo deposit'),
    ('ssid=  FormitGo deposit  \n', 'FormitGo deposit'),
    ('ssid=Dipòsit\n', 'Dipòsit'),
    ('ssid=cuems-x\ncluster_name=sala1\n', 'FormitGo-sala1'),
    ('ssid=CUEMS\n', 'FormitGo'),
    ('cluster_name=cuems-test\n', 'FormitGo'),
    ('ssid=\ncluster_name=sala1\n', 'FormitGo-sala1'),
    ('ssid=' + 'x' * 33 + '\n', 'FormitGo'),
    ('cluster_name=' + 'y' * 30 + '\n', 'FormitGo'),
])
def test_ssid_rules(writer, conf, expected):
    assert ssid(writer, conf) == expected
