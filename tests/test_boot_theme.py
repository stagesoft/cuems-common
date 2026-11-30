# SPDX-FileCopyrightText: 2026 Stagelab Coop SCCL
# SPDX-License-Identifier: GPL-3.0-or-later
# SPDX-FileContributor: Ion Reguera <ion@stagelab.coop>

"""The boot screen theme: what is shipped, and what the script counts on.

They do not run the script: Plymouth runs it, which is seen in a virtual machine
and on a box.
"""

import fnmatch
import math
import pathlib
import re
import struct

REPO = pathlib.Path(__file__).resolve().parent.parent
THEME = REPO / 'usr/share/plymouth/themes/formitgo'
SCRIPT = (THEME / 'formitgo.script').read_text()
INSTALL = (REPO / 'debian/install').read_text()


def code():
    return '\n'.join(re.sub(r'#.*', '', line) for line in SCRIPT.splitlines())


def test_the_package_ships_every_file_of_the_theme():
    shipped = set(re.findall(r'^usr/share/plymouth/themes/formitgo/(\S+) ', INSTALL, re.M))
    made = {p.name for p in THEME.iterdir()}
    for pattern in shipped:
        assert fnmatch.filter(made, pattern), pattern
    for name in made:
        assert any(fnmatch.fnmatchcase(name, pattern) for pattern in shipped), name


def test_every_picture_the_script_loads_is_there():
    wanted = {f'{n}.png' for n in re.findall(r'piece\("([a-z0-9]+)"', code())}
    assert 'Image("arc-" + s + "-" + k + ".png")' in code()
    wanted |= {f'arc-{s}-{k}.png' for s in range(int(constant('RING_SETS')))
               for k in range(int(constant('ARCS')))}
    assert len(wanted) > 100
    for name in wanted:
        assert (THEME / name).is_file(), name


def size_of(png):
    return struct.unpack('>II', png.read_bytes()[16:24])


def constant(name):
    return float(re.search(rf'^{re.escape(name)}\s*=\s*(-?[0-9.]+);', code(), re.M).group(1))


def ring_sets():
    return [(constant(f'ring_base[{i}]'), constant(f'ring_upto[{i}]'))
            for i in range(int(constant('RING_SETS')))]


def test_a_ring_is_drawn_as_arcs_that_cover_the_circle():
    """Scaling a whole ring, a big and mostly empty square, took a whole core in
    every frame. It is scaled arc by arc, each in its own small picture."""
    assert not list(THEME.glob('ring-*.png'))
    arcs = int(constant('ARCS'))
    for ring, (radius, _) in enumerate(ring_sets()):
        area = 0
        for k in range(arcs):
            width, height = size_of(THEME / f'arc-{ring}-{k}.png')
            x = constant(f'arc_x[{ring * arcs + k}]')
            y = constant(f'arc_y[{ring * arcs + k}]')
            for step in range(11):
                angle = 2 * math.pi * (k + step / 10) / arcs
                assert x <= radius * math.cos(angle) <= x + width, (ring, k)
                assert y <= radius * math.sin(angle) <= y + height, (ring, k)
            area += width * height
        if radius >= 300:               # where scaling costs: small ones are mostly margin
            assert area < (2 * radius) ** 2 / 3, ring


def test_the_line_of_a_ring_does_not_jump_in_width():
    """With three pictures it went from 6.8 px to 2.1 px as a ring passed from one
    to the next. The picture's line is scaled with the ring: what limits the jump
    is how far each picture is stretched."""
    line = constant('RING_LINE')
    sets = ring_sets()
    dot = constant('DOT_R') * constant('STAGE_SCALE')
    farthest = 1480
    low = dot
    for i, (base, upto) in enumerate(sets):
        top = min(upto, farthest)
        # every width a ring can have on a 1920x1080 screen, from the dot outwards
        assert 2.2 <= line * low / base and line * top / base <= 5.0, (i, base, upto)
        low = upto
    assert low >= farthest


def test_stopping_takes_no_progress_and_keeps_showing_life():
    """Plymouth gives no progress to go by when stopping: a shutdown longer than
    the assumed one must not leave a still screen."""
    progress = code()[code().index('fun on_progress('):code().index('fun level_of(')]
    assert 'if (global.stopping) return;' in progress
    idle = code()[code().index('fun idle_ring('):code().index('fun swell_dot(')]
    assert 'STOP_WAIT_AFTER' in idle


def test_the_rings_move_every_other_frame():
    """At 50 times a second their arcs cost more than the machine can give."""
    assert constant('RING_EVERY') == 2
    assert 'global.frame - Math.Int(global.frame / RING_EVERY) * RING_EVERY == 0' in code()


def test_the_theme_names_its_own_files():
    text = (THEME / 'formitgo.plymouth').read_text()
    assert 'ModuleName=script' in text
    assert 'ImageDir=/usr/share/plymouth/themes/formitgo\n' in text
    assert 'ScriptFile=/usr/share/plymouth/themes/formitgo/formitgo.script' in text


def test_the_script_was_made_from_its_source():
    """Edit formitgo.script.in and run make-theme.py, never the result."""
    source = (REPO / 'splash/formitgo/formitgo.script.in').read_text()
    before, after = source[source.index('# ---'):].split('@CONSTANTS@')
    assert before in SCRIPT and SCRIPT.endswith(after)


def test_every_constant_the_script_uses_is_set():
    used = set(re.findall(r'\b([A-Z][A-Z0-9_]{2,})\b(?!\s*=[^=])', code()))
    set_ = set(re.findall(r'^([A-Z][A-Z0-9_]+)\s*=', code(), re.M))
    assert used - set_ == set()


def test_every_list_is_declared_before_it_is_filled():
    """The script engine does not make a list by being assigned into."""
    declared = set(re.findall(r'^\s*(\w+) = \[\];', code(), re.M))
    filled = set(re.findall(r'^\s*(?:global\.)?(\w+)\[[^\]]+\] = ', code(), re.M))
    assert filled - declared == set()


def test_no_script_of_the_package_selects_the_theme():
    for name in ('postinst', 'preinst', 'prerm', 'postrm'):
        path = REPO / 'debian' / name
        if path.is_file():
            assert 'plymouth-set-default-theme' not in path.read_text(), name


def test_no_text_and_no_version_mark():
    logos = (REPO / 'splash/formitgo/logos.svg').read_text()
    assert '<text' not in logos
