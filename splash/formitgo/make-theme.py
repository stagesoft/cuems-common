#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 Stagelab Coop SCCL
# SPDX-License-Identifier: GPL-3.0-or-later
# SPDX-FileContributor: Ion Reguera <ion@stagelab.coop>

"""Build the FormitGo boot screen theme: its pictures and its script.

    python3 -I splash/formitgo/make-theme.py

From logos.svg and formitgo.script.in into usr/share/plymouth/themes/formitgo/.
Needs inkscape and ImageMagick. The results are committed: building the package
needs neither.

Plymouth's script engine cannot draw a circle and has no power function: the
rings are pictures that the script scales, and the sizes that need a power are
worked out here. A ring is cut into arcs: scaling is what costs, it costs by the
size of the picture, and a whole ring is a big and mostly empty square (it took a
whole core of a virtual machine in every frame).
"""

import math
import pathlib
import re
import subprocess
import tempfile

HERE = pathlib.Path(__file__).resolve().parent
REPO = HERE.parents[1]
OUT = REPO / 'usr/share/plymouth/themes/formitgo'
PIECES = ('floor', 'sq', 'c1', 'c2', 'l', 'r', 'word', 'stagelab', 'dot')
# The stage is 1280x720; the pictures are rendered for a 1920x1080 screen.
SCALE = 1.5
DOT = (514.6016260162602, 588.5365853658536, 6.418211382113821)   # x, y, radius
START_RADIUS = 520                 # of the first beat's ring, on the stage
BEATS = (5, 8)                     # a boot of 6 s or less, and a longer one
# Ring pictures at several sizes (screen pixels), each stretched only a little: the
# line is stretched with the ring, so this is what limits how much its width jumps
# from one picture to the next (here from about 4.6 to 2.9 px).
RING_STEP = 1.6
RING_RADII = tuple(round(12 * RING_STEP ** i) for i in range(11))
RING_LINE = 3.6
# a multiple of 4: then no arc passes an extreme of the circle between its ends
ARCS = 16
# each arc runs this far into the next one (pixels of its picture): scaled apart,
# arcs that only touch leave a notch at every joint
OVERLAP = 0.8
RING_COLOUR = '#8f87ee'
HEADER = ('# SPDX-FileCopyrightText: 2026 Stagelab Coop SCCL\n'
          '# SPDX-License-Identifier: GPL-3.0-or-later\n'
          '# SPDX-FileContributor: Ion Reguera <ion@stagelab.coop>\n'
          '# MADE by splash/formitgo/make-theme.py: change formitgo.script.in there.\n')


def run(*argv):
    return subprocess.run(argv, check=True, capture_output=True, text=True).stdout


def render(svg, png, width, height):
    run('inkscape', str(svg), '--export-type=png', f'--export-filename={png}',
        f'--export-width={width}', f'--export-height={height}', '--export-background-opacity=0')


def piece(source, name, work):
    """The piece alone on the whole stage, cut to what it covers: (x, y) on the screen."""
    open_tag = source[source.index('<svg'):source.index('>', source.index('<svg')) + 1]
    group = re.search(rf'^<g id="{name}">.*</g>$', source, re.M)
    if not group:
        raise SystemExit(f'make-theme: no piece "{name}" in logos.svg')
    alone = work / f'{name}.svg'
    alone.write_text(open_tag + group.group(0) + '</svg>\n')
    full = work / f'{name}-full.png'
    render(alone, full, round(1280 * SCALE), round(720 * SCALE))
    x, y = run('convert', str(full), '-trim', '-format', '%X %Y', 'info:').split()
    run('convert', str(full), '-trim', '+repage', '-strip', str(OUT / f'{name}.png'))
    return int(x), int(y)


def arc_box(radius, k):
    """(x, y, width, height) of arc k, from the centre of the circle, in whole pixels."""
    ends = [2 * math.pi * (k + i) / ARCS for i in (0, 1)]
    xs = [radius * math.cos(a) for a in ends]
    ys = [radius * math.sin(a) for a in ends]
    pad = RING_LINE / 2 + 1
    x, y = math.floor(min(xs) - pad), math.floor(min(ys) - pad)
    return x, y, math.ceil(max(xs) + pad) - x, math.ceil(max(ys) + pad) - y


def ring(name, radius, work):
    for k in range(ARCS):
        a, b = (2 * math.pi * (k + i) / ARCS for i in (0, 1))
        b += OVERLAP / radius
        x, y, width, height = arc_box(radius, k)
        svg = work / f'arc-{name}-{k}.svg'
        svg.write_text(f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
                       f'viewBox="{x} {y} {width} {height}">'
                       f'<path d="M {radius * math.cos(a):.4f} {radius * math.sin(a):.4f} '
                       f'A {radius} {radius} 0 0 1 {radius * math.cos(b):.4f} {radius * math.sin(b):.4f}" '
                       f'fill="none" stroke="{RING_COLOUR}" stroke-width="{RING_LINE}"/></svg>\n')
        raw = work / f'arc-{name}-{k}.png'
        render(svg, raw, width, height)
        run('convert', str(raw), '-strip', str(OUT / f'arc-{name}-{k}.png'))


def level(beats, i):
    """The size of the ring after beat i, from the first (520) down to the dot."""
    return START_RADIUS * (DOT[2] / START_RADIUS) ** ((i / beats) ** 1.25)


def constants(places):
    lines = []
    for name, (x, y) in places.items():
        lines.append(f'PLACE_{name.upper()}_X = {x};')
        lines.append(f'PLACE_{name.upper()}_Y = {y};')
    lines.append(f'DOT_X = {DOT[0] * SCALE:.2f};')
    lines.append(f'DOT_Y = {DOT[1] * SCALE:.2f};')
    lines.append(f'DOT_R = {DOT[2]:.4f};          # on the stage')
    lines.append(f'STAGE_SCALE = {SCALE};')
    lines.append(f'ARCS = {ARCS};')
    lines.append(f'RING_LINE = {RING_LINE};')
    lines.append(f'RING_SETS = {len(RING_RADII)};')
    for s, radius in enumerate(RING_RADII):
        lines.append(f'ring_base[{s}] = {radius};')
        # up to the geometric middle between this picture's size and the next one's
        lines.append(f'ring_upto[{s}] = {radius * RING_STEP ** 0.5:.1f};')
        for k in range(ARCS):
            x, y, _, _ = arc_box(radius, k)
            lines.append(f'arc_x[{s * ARCS + k}] = {x};')
            lines.append(f'arc_y[{s * ARCS + k}] = {y};')
    for beats in BEATS:
        for i in range(beats + 1):
            lines.append(f'level_{beats}[{i}] = {level(beats, i):.3f};')
    return '\n'.join(lines)


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    for old in OUT.glob('*.png'):
        old.unlink()
    source = (HERE / 'logos.svg').read_text()
    with tempfile.TemporaryDirectory(prefix='formitgo-theme-') as folder:
        work = pathlib.Path(folder)
        places = {name: piece(source, name, work) for name in PIECES}
        for s, radius in enumerate(RING_RADII):
            ring(s, radius, work)
    template = (HERE / 'formitgo.script.in').read_text()
    body = template[template.index('# ---'):]
    (OUT / 'formitgo.script').write_text(HEADER + body.replace('@CONSTANTS@', constants(places)))
    print(f'made {OUT.relative_to(REPO)}')


if __name__ == '__main__':
    main()
