"""Interactive Wayland evidence must demonstrate a workflow beyond a successful launch."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import lab
import lab_native
import compatibility


class Native(unittest.TestCase):
    def report(self, name):
        profile = lab.APPS[name]
        steps = compatibility.workflow_steps(profile, name)
        row = dict(profile, checks=dict.fromkeys(steps, 'passed'), ok=True, passed=steps)
        return dict(schema=3, build='a' * 64, timestamp=1, apps={name: row},
                    desktop=['xvfb', 'weston-interactive'])

    def test_import_requires_native_step(self):
        self.assertGreaterEqual(len(compatibility.NATIVE_WORKFLOWS), 25)
        for name, step in compatibility.NATIVE_WORKFLOWS.items():
            with self.subTest(app=name):
                report = self.report(name)
                row = report['apps'][name]
                value, = compatibility.rows(report)
                self.assertEqual(json.loads(value[-2])[step], 'passed')
                row['passed'].remove(step)
                row['checks'][step] = 'failed'
                with self.assertRaises(ValueError):
                    list(compatibility.rows(report))
                row['ok'] = False
                failed, = compatibility.rows(report)
                self.assertFalse(failed[5])
                del row['checks'][step]
                with self.assertRaises(ValueError):
                    list(compatibility.rows(report))

    def test_startup_only_and_legacy_reports_are_distinct(self):
        report = self.report('notepadpp')
        with self.assertRaises(ValueError):
            list(compatibility.rows(dict(report, schema=2)))
        with self.assertRaises(ValueError):
            list(compatibility.rows(dict(report, desktop=['xvfb', 'kwin'])))
        with self.assertRaises(ValueError):
            compatibility.workflow_steps(lab.APPS['jq'], 'jq')

    def test_input_targets_private_compositor(self):
        with (patch.dict('os.environ', {'DISPLAY': ':1', 'WAYLAND_DISPLAY': 'wayland-0',
                                        'XAUTHORITY': '/real', 'DBUS_SESSION_BUS_ADDRESS': 'private'}),
              patch.object(lab_native.subprocess, 'check_output', return_value='    0x1234 "mutter": ()'),
              patch.object(lab_native.subprocess, 'run') as run):
            lab_native.send({'DISPLAY': ':998'}, '', 'key', 'Return')
        env = run.call_args.kwargs['env']
        self.assertEqual(env['DISPLAY'], ':998')
        self.assertNotIn('WAYLAND_DISPLAY', env)
        self.assertNotIn('XAUTHORITY', env)
        self.assertNotIn('DBUS_SESSION_BUS_ADDRESS', env)
        self.assertIn('0x1234', run.call_args.args[0])

    def test_stale_title_does_not_count(self):
        trace = ' -> xdg_toplevel#7.set_title("one")\n -> xdg_toplevel@8.set_title("two")\n'
        self.assertTrue(lab_native.title_matches(trace, 'two'))
        self.assertFalse(lab_native.title_matches(trace, 'one'))
        self.assertFalse(lab_native.title_matches('unrelated log message', 'log'))

    def test_modal_destroy_restores_owner_with_same_object_id_in_other_process(self):
        trace = '{100} -> xdg_toplevel#7.set_title("owner")\n{101} -> xdg_toplevel#7.set_title("dialog")\n'
        self.assertTrue(lab_native.title_matches(trace, 'dialog'))
        trace += '{101} -> xdg_toplevel#7.destroy()\n'
        self.assertTrue(lab_native.title_matches(trace, 'owner'))
        self.assertFalse(lab_native.title_matches(trace, 'dialog'))
        trace += '{100} -> xdg_toplevel#7.destroy()\n'
        self.assertFalse(lab_native.title_matches(trace, 'owner'))

    def test_control_characters_in_save_prompt(self):
        trace = ('{app} xdg_toplevel#9.set_title("letter.txt - BowPad")\n'
                 '{app} xdg_toplevel#3.set_title("BowPad\x0bSave\nCancel")\n')
        self.assertTrue(lab_native.title_matches(trace, 'BowPad'))
        self.assertFalse(lab_native.title_matches(trace, 'letter.txt'))
        self.assertTrue(lab_native.title_matches(trace + '{app} xdg_toplevel#3.destroy()', 'letter.txt'))

    def test_dialog_title_precedes_keyboard_focus(self):
        trace = ('{app} get_xdg_surface(new id xdg_surface#59, wl_surface#53)\n'
                 '{app} xdg_surface#59.get_toplevel(new id xdg_toplevel#60)\n'
                 '{app} xdg_toplevel#60.set_title("Create Folder")\n'
                 '{other} wl_keyboard#29.enter(18, wl_surface#53, array[0])\n')
        self.assertFalse(lab_native.focused_dialog(trace, 'Create'))
        trace += '{app} wl_keyboard#29.enter(19, wl_surface#53, array[0])\n'
        self.assertTrue(lab_native.focused_dialog(trace, 'Create'))
        self.assertTrue(lab_native.focused_dialog(trace.replace('#', '@'), 'Create'))
        self.assertFalse(lab_native.focused_dialog(trace + '{app} xdg_toplevel#60.destroy()', 'Create'))
        self.assertFalse(lab_native.focused_dialog(trace + '{app} wl_keyboard#29.leave(20, wl_surface#53)', 'Create'))

    def test_autohotkey_waits_for_the_dialog_to_own_the_keyboard(self):
        def verify(predicate, failure):
            if not predicate():
                raise RuntimeError(failure)

        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            folder = home / 'Downloads'
            folder.mkdir()
            lab.lab_matrix.inputs('autohotkey', home, 2)
            lab_native.prepare('autohotkey', home, 2)
            log = home / 'last-run.log'
            log.write_text('get_xdg_surface(new id xdg_surface#35, wl_surface#30)\n'
                           'xdg_surface#35.get_toplevel(new id xdg_toplevel#36)\n'
                           'xdg_toplevel#36.set_title("Transom dialog 2")\n'
                           'wl_keyboard#22.enter(3, wl_surface#33, array[0])\n')
            args = ('autohotkey', home, 2, 0, {}, lambda title: True, None)
            with patch.object(lab_native, 'wait_for', verify), patch.object(lab_native, 'send') as send:
                with self.assertRaisesRegex(RuntimeError, 'keyboard focus'):
                    lab_native.exercise(*args, app=home)
                send.assert_not_called()
                log.write_text(log.read_text() + 'wl_keyboard#22.enter(4, wl_surface#30, array[0])\n')
                with self.assertRaisesRegex(RuntimeError, 'acknowledgement missing'):
                    lab_native.exercise(*args, app=home)
                send.assert_called_once_with({}, '', 'key', 'Return')
            self.assertTrue((folder / 'example 2.ahk').read_text().startswith('#NoTrayIcon\n'))

    def test_calculator_first_run_prompt(self):
        with tempfile.TemporaryDirectory() as tmp:
            app = Path(tmp)
            config = app / 'prefix/drive_c/app/qalculate/user/qalculate-qt.cfg'
            config.parent.mkdir(parents=True)
            focus = 'Allow multiple instances? - Qalculate!'
            actions = []

            def type_keys(env, title, *args):
                nonlocal focus
                actions.append(args)
                if focus.startswith('Allow'):
                    self.assertEqual(args, ('key', 'Return'))
                    focus = 'Qalculate!'
                elif args[-1] == 'Return':
                    config.write_text('history_expression=12+3\nhistory_result=15\n')

            with patch.object(lab_native, 'send', type_keys):
                lab_native.exercise('qalculate-qt', app, 2, 0, {}, lambda text: text in focus, None, app=app)
            self.assertEqual(len(actions), 3)

    def test_dialog_must_reopen_after_cancel(self):
        def verify(predicate, failure):
            if not predicate():
                raise RuntimeError(failure)
        owner, dialog = 'PuTTY Configuration', 'About PuTTY'
        for final in (owner, dialog):
            titles = iter([owner, dialog, owner, final, owner])
            with (patch.object(lab_native, 'wait_for', verify), patch.object(lab_native, 'send') as send,
                  patch.object(Path, 'read_text', return_value='trace'),
                  patch.object(lab_native, 'focused_dialog', side_effect=lambda trace, name: name == next(titles))):
                args = ('putty', Path('.'), 1, 0, {}, None, None)
                if final == owner:
                    with self.assertRaisesRegex(RuntimeError, 'dialog did not appear'):
                        lab_native.exercise(*args, app=Path("."))
                else:
                    lab_native.exercise(*args, app=Path("."))
                    self.assertEqual([c.args[-1] for c in send.call_args_list], ['alt+a', 'Escape'] * 2)

    def test_editor_requires_saved_bytes(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            (home / 'Downloads').mkdir()
            path = home / 'Downloads/letter 2.txt'
            path.write_text('sample 2\n')
            def verify(predicate, failure):
                if not predicate():
                    raise RuntimeError(failure)
            with patch.object(lab_native, 'wait_for', verify), patch.object(lab_native, 'send') as send:
                args = ('notepad4', home, 2, 0, {}, lambda name: True, None)
                with self.assertRaisesRegex(RuntimeError, 'expected bytes'):
                    lab_native.exercise(*args)
                send.side_effect = lambda *args: path.write_text('sample 2test\n')
                lab_native.exercise(*args)


class WindowTree(unittest.TestCase):
    def test_transient_x11_window(self):
        error = lab.subprocess.CalledProcessError(1, 'xwininfo', stderr='X Error: 9: Bad Drawable')
        with patch.object(lab.subprocess, 'check_output', side_effect=[error, 'PuTTY']):
            self.assertEqual(lab.window_tree({}), 'PuTTY')
        with patch.object(lab.subprocess, 'check_output', side_effect=error) as read:
            with self.assertRaises(lab.subprocess.CalledProcessError):
                lab.window_tree({})
            self.assertEqual(read.call_count, 4)
        error.stderr = 'unable to open display'
        with patch.object(lab.subprocess, 'check_output', side_effect=error) as read:
            with self.assertRaises(lab.subprocess.CalledProcessError):
                lab.window_tree({})
            self.assertEqual(read.call_count, 1)
