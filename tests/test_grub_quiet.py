# SPDX-FileCopyrightText: 2026 Stagelab Coop SCCL
# SPDX-License-Identifier: GPL-3.0-or-later
# SPDX-FileContributor: Ion Reguera <ion@stagelab.coop>

"""A box with the boot screen shows no text between the firmware and the splash, and no
login prompt between the splash and the video compositor (Ion, 2026-12-02, seen on a box).

GRUB prints "Loading Linux ..." and "Loading initial ramdisk ..." from lines Debian's
10_linux writes unconditionally, so they are taken out of grub.cfg after every update-grub.
The splash stays on screen until the compositor shows, and tty1 has no login under it.
"""

import os
import pathlib
import re
import stat
import subprocess

REPO = pathlib.Path(__file__).resolve().parent.parent
HELPER = REPO / 'usr/lib/cuems/bin/cuems-grub-quiet'
HOOKS = [REPO / 'etc/kernel/postinst.d/zzz-cuems-grub-quiet',
         REPO / 'etc/kernel/postrm.d/zzz-cuems-grub-quiet']
INSTALL = (REPO / 'debian/install').read_text()

GRUB_CFG = """\
menuentry 'Debian GNU/Linux' --class debian {
\tload_video
\tinsmod gzio
\techo\t'Loading Linux 6.1.0-50-amd64 ...'
\tlinux\t/boot/vmlinuz-6.1.0-50-amd64 root=UUID=x ro  quiet splash
\techo\t'Loading initial ramdisk ...'
\tinitrd\t/boot/initrd.img-6.1.0-50-amd64
}
submenu 'Advanced options' {
\tmenuentry 'Debian GNU/Linux, with Linux 6.1.0-50-amd64' {
\t\techo\t'Loading Linux 6.1.0-50-amd64 ...'
\t\tlinux\t/boot/vmlinuz-6.1.0-50-amd64 root=UUID=x ro  quiet splash
\t\techo\t'Loading initial ramdisk ...'
\t\tinitrd\t/boot/initrd.img-6.1.0-50-amd64
\t}
}
menuentry 'FormitGo Recovery' {
\techo\t'FormitGo recovery: booting with the video compositor disabled ...'
\tlinux\t/boot/vmlinuz-6.1.0-50-amd64 root=UUID=x ro systemd.mask=cuems-videocomposer.service
}
"""


ESC_BLOCK = """### BEGIN /etc/grub.d/09_cuems_esc_menu ###
if keystatus --shift ; then
  set timeout=-1
fi
### END /etc/grub.d/09_cuems_esc_menu ###
"""


def quiet(tmp_path, *, screen_on=True, cfg_text=None, present=True):
    """The one switch is the 09 generator's block in grub.cfg, which is written only where
    "splash" is on the kernel line: the helper and the generator cannot disagree."""
    if cfg_text is None:
        cfg_text = (ESC_BLOCK if screen_on else '') + GRUB_CFG
    grub = tmp_path / 'grub.cfg'
    if present:
        grub.write_text(cfg_text)
    done = subprocess.run(['sh', str(HELPER), str(grub)], capture_output=True, text=True)
    return done, grub


def test_the_loading_lines_go_and_everything_else_stays(tmp_path):
    done, grub = quiet(tmp_path)
    assert done.returncode == 0, done.stderr
    text = grub.read_text()
    assert 'Loading' not in text
    assert text.count('linux\t/boot/vmlinuz') == 3 and text.count('initrd\t/boot') == 2
    assert 'FormitGo recovery: booting with the video compositor disabled' in text


def test_it_can_run_twice(tmp_path):
    quiet(tmp_path)
    once = (tmp_path / 'grub.cfg').read_text()
    done, grub = quiet(tmp_path, cfg_text=once)
    assert done.returncode == 0 and grub.read_text() == once


def test_a_box_without_the_boot_screen_keeps_its_lines(tmp_path):
    done, grub = quiet(tmp_path, screen_on=False)
    assert done.returncode == 0 and grub.read_text() == GRUB_CFG


def test_the_lines_go_in_any_language(tmp_path):
    """update-grub run from an ssh session in Spanish writes them translated (the translations
    ship with grub-common and grub-mkconfig does not force the C locale with gfxterm)."""
    spanish = GRUB_CFG.replace("'Loading Linux 6.1.0-50-amd64 ...'", "'Cargando Linux 6.1.0-50-amd64 ...'") \
                      .replace("'Loading initial ramdisk ...'", "'Cargando imagen de memoria inicial ...'")
    done, grub = quiet(tmp_path, cfg_text=ESC_BLOCK + spanish)
    text = grub.read_text()
    assert done.returncode == 0 and 'Cargando' not in text
    assert text.count('linux\t/boot/vmlinuz') == 3 and text.count('initrd\t/boot') == 2
    assert 'FormitGo recovery: booting with the video compositor disabled' in text


def test_without_a_grub_cfg_it_is_not_an_error(tmp_path):
    done, _ = quiet(tmp_path, present=False)
    assert done.returncode == 0


def test_the_helper_and_the_kernel_hooks_are_shipped_and_run():
    for path in [HELPER, *HOOKS]:
        assert path.stat().st_mode & stat.S_IXUSR, path
    assert 'usr/lib/cuems/bin/cuems-grub-quiet ' in INSTALL
    for hook in HOOKS:
        assert f'etc/kernel/{hook.parent.name}/zzz-cuems-grub-quiet ' in INSTALL
        assert '/usr/lib/cuems/bin/cuems-grub-quiet' in hook.read_text()
        # the hooks run in name order: after Debian's zz-update-grub, which writes grub.cfg
        assert sorted([hook.name, 'zz-update-grub'])[-1] == hook.name


def test_the_postinst_runs_it_after_either_way_of_making_grub_cfg():
    postinst = (REPO / 'debian/postinst').read_text()
    assert postinst.index('grub-mkconfig -o /boot/grub/grub.cfg') < postinst.index('cuems-grub-quiet')


def test_apt_runs_it_after_every_dpkg_run_so_a_grub_upgrade_does_not_bring_the_lines_back():
    """grub-pc and grub-efi run update-grub in their own postinst, which no hook of ours sees."""
    conf = (REPO / 'etc/apt/apt.conf.d/99cuems-grub-quiet').read_text()
    assert 'DPkg::Post-Invoke' in conf and '/usr/lib/cuems/bin/cuems-grub-quiet' in conf
    assert 'etc/apt/apt.conf.d/99cuems-grub-quiet etc/apt/apt.conf.d/' in INSTALL


# --- the splash stays until the compositor shows ----------------------------------------

def dropin(unit):
    path = REPO / f'etc/systemd/system/{unit}.d'
    files = sorted(path.glob('*.conf'))
    assert len(files) == 1, path
    return files[0], files[0].read_text()


def test_plymouth_leaves_its_last_picture_on_the_screen():
    path, text = dropin('plymouth-quit.service')
    assert 'ExecStart=\nExecStart=-/usr/bin/plymouth quit --retain-splash' in text
    assert f'etc/systemd/system/plymouth-quit.service.d/* lib/systemd/system/plymouth-quit.service.d/' in INSTALL


def test_no_login_prompt_on_tty1_while_the_splash_is_on():
    """Only where "splash" is on the kernel line: the recovery entry takes it off, and
    gets its login."""
    path, text = dropin('getty@tty1.service')
    assert re.search(r'^\[Unit\]\nConditionKernelCommandLine=!splash$', text, re.M)
    assert 'etc/systemd/system/getty@tty1.service.d/* lib/systemd/system/getty@tty1.service.d/' in INSTALL


def test_the_recovery_entry_is_readable_with_every_word_the_boot_screen_adds():
    script = (REPO / 'etc/grub.d/11_cuems_recovery').read_text()
    pipeline = re.search(r"sed (-e '[^']*' )+", script).group(0)
    line = 'ro quiet splash loglevel=3 vt.global_cursor_default=0 pci=nommconf rd.loglevel=7'
    # the script pads the line with spaces, so that words are matched whole
    done = subprocess.run(f"printf ' %s ' '{line}' | {pipeline}", shell=True, capture_output=True, text=True)
    assert done.stdout == 'ro pci=nommconf rd.loglevel=7', done.stdout


# --- Esc brings the menu (seen on a box, 2026-12-02) -------------------------------------
# GRUB_TIMEOUT_STYLE=hidden gave no key at all: Esc fell to the "grub>" prompt and "normal"
# only went on booting. The classic wait does it: GRUB's `sleep --interruptible` ends on Esc.

ESC_MENU = REPO / 'etc/grub.d/09_cuems_esc_menu'


def esc_menu(cmdline):
    env = dict(os.environ, GRUB_CMDLINE_LINUX_DEFAULT=cmdline)
    done = subprocess.run(['sh', str(ESC_MENU)], env=env, capture_output=True, text=True)
    assert done.returncode == 0, done.stderr
    return done.stdout


def test_with_the_boot_screen_shift_held_or_esc_shows_the_menu_and_otherwise_it_boots():
    """Holding Shift from power-on needs no timing; one Esc inside the two seconds does the
    same. A second Esc inside the menu closes it (seen on a box), which is why Shift is first."""
    text = esc_menu('quiet splash loglevel=3')
    assert re.search(r'^if keystatus --shift ; then\n  set timeout_style=menu\n  set timeout=-1\n'
                     r'elif sleep --interruptible 2 ; then\n  set timeout=0\nelse\n'
                     r'  set timeout_style=menu\n  set timeout=-1\nfi$', text, re.M), text


def test_without_the_boot_screen_it_says_nothing():
    assert esc_menu('quiet') == ''
    assert esc_menu('quiet nosplash') == ''
    assert esc_menu('') == ''


def test_the_generator_is_shipped_executable_and_runs_before_the_entries():
    assert ESC_MENU.stat().st_mode & stat.S_IXUSR
    assert 'etc/grub.d/09_cuems_esc_menu etc/grub.d/' in INSTALL
    # after 00_header (which sets the timeout), before 10_linux (the entries)
    assert sorted(['00_header', ESC_MENU.name, '10_linux']) == ['00_header', ESC_MENU.name, '10_linux']
    rules = (REPO / 'debian/rules').read_text()
    assert '09_cuems_esc_menu' in rules                # a lost mode bit would drop it silently
