import json
import os
import unittest
from unittest import mock

import test_transom as base
from test_transom import T
import lab
import runtimes


class Runtime(base.Base):
    def setUp(self):
        super().setUp()
        self.app = self.w.app()
        self.default = self.w.base / 'runtime'
        self.other = self.w.base / 'runtimes/local'
        self.build = runtimes.add(self.w.base, 'local', self.default)

    def test_stamp_and_validation(self):
        self.assertEqual(runtimes.validate(self.other), self.build)
        os.utime(self.other / 'bin/wine')
        self.assertEqual(runtimes.validate(self.other), self.build)
        (self.other / 'bin/wine').write_text('changed')
        with self.assertRaisesRegex(ValueError, 'differ'):
            runtimes.validate(self.other)
        for bad in ('default', '..', '../demo', '/', '.hidden', 'x/y'):
            with self.assertRaises(ValueError):
                runtimes.local(self.w.base, bad)
        with self.assertRaisesRegex(ValueError, 'already exists'):
            runtimes.add(self.w.base, 'local', self.default)

    def test_switch_is_exclusive(self):
        with T.runtime_lock(self.app.dir):
            with self.assertRaisesRegex(SystemExit, 'busy'):
                T.cmd_runtime(['use', 'demo', 'local'])

    def test_failed_boot(self):
        def fail(stage, name):
            (stage / 'system.reg').write_text('corrupt')
            raise RuntimeError()
        with self.assertRaises(RuntimeError):
            runtimes.switch(self.app, 'local', self.default, self.w.base, fail)
        self.assertEqual((self.app.prefix / 'system.reg').read_text(), 'fake')
        self.assertNotIn('runtime_selection', self.app.conf)

    def test_interrupted_swap(self):
        app = self.app
        with mock.patch.object(runtimes, 'recover', side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt):
                runtimes.switch(app, 'local', self.default, self.w.base, lambda stage, name: None)
        with self.assertRaisesRegex(SystemExit, 'recover'):
            T.cmd_exec(['demo', 'winecfg'])
        with self.assertRaisesRegex(SystemExit, 'in use'):
            T.cmd_runtime(['remove', 'local'])
        (app.dir / 'prefix.ready').rename(app.dir / 'prefix.previous')
        app.prefix.rename(app.dir / 'prefix.moving')
        T.cmd_runtime(['recover', 'demo'])
        self.assertEqual(app.conf['runtime_selection'], 'local')
        self.assertTrue(app.prefix.is_dir())
        self.assertNotIn('runtime_pending', app.conf)

    def test_updated_app_cannot_restore_mismatched_prefix(self):
        runtimes.switch(self.app, 'local', self.default, self.w.base, lambda stage, name: None)
        self.app.save({**self.app.conf, 'winget': {'version': 'newer'}})
        with self.assertRaisesRegex(SystemExit, 'changed since'):
            T.cmd_runtime(['rollback', 'demo'])
        self.assertEqual(self.app.conf['runtime_selection'], 'local')

    @base.needs_bwrap
    def test_cli_switch_and_rollback(self):
        app = self.app
        (app.data / 'fail-boot').touch()
        r = self.w.cli('runtime', 'use', 'demo', 'local')
        self.assertIn('migration failed', r.stderr)
        self.assertEqual((app.prefix / 'system.reg').read_text(), 'fake')
        (app.data / 'fail-boot').unlink()
        r = self.w.cli('runtime', 'use', 'demo', 'local')
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn('updated', (app.prefix / 'system.reg').read_text())
        self.assertEqual(app.conf['runtime'], self.build)
        self.assertEqual(T.runtime_root(app.conf), self.other)
        cmd = T.bwrap(app, app.conf, app.inside)
        index = cmd.index(str(self.other))
        self.assertEqual(cmd[index - 1:index + 2], ['--ro-bind', str(self.other), str(self.default)])
        self.assertEqual(T.runtime_root(self.w.app('second').conf), self.default)
        self.assertIn('demo', self.w.cli('runtime', 'list').stdout)
        self.assertIn('in use', self.w.cli('runtime', 'remove', 'local').stderr)
        (app.prefix / 'document').write_text('saved')
        r = self.w.cli('runtime', 'rollback', 'demo')
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual((app.prefix / 'system.reg').read_text(), 'fake')
        self.assertEqual((app.dir / 'prefix.previous/document').read_text(), 'saved')
        self.assertIn('in use', self.w.cli('runtime', 'remove', 'local').stderr)

        self.assertIn('snapshot exists', self.w.cli('runtime', 'use', 'demo', 'local').stderr)
        self.assertEqual(self.w.cli('runtime', 'forget', 'demo', '--yes').returncode, 0)
        self.assertEqual(self.w.cli('runtime', 'remove', 'local').returncode, 0)

    @base.needs_bwrap
    def test_a_pinned_app_is_brought_up_to_date_for_its_own_runtime(self):
        """Wine compares the stamp with the wine.inf of the runtime the app has. The default runtime has another time"""
        os.utime(self.default / 'share/wine/wine.inf', (1111111111, 1111111111))
        os.utime(self.other / 'share/wine/wine.inf', (1234567890, 1234567890))
        self.app.save({**self.app.conf, 'runtime': T.runtime_id()})
        r = self.w.cli('runtime', 'use', 'demo', 'local')
        self.assertEqual(r.returncode, 0, r.stderr)
        stamp = self.app.prefix / '.update-timestamp'
        self.assertEqual(stamp.read_text(), '1234567890\n')
        self.assertFalse((self.app.dir / 'prefix.previous/.update-timestamp').exists())     # the old prefix stays as it was
        stamp.unlink()
        self.app.save({**self.app.conf, 'runtime': 'older'})
        self.assertEqual(self.w.cli('_prepare').returncode, 0)
        self.assertEqual(stamp.read_text(), '1234567890\n')
        self.assertEqual(self.app.conf['runtime'], self.build)

    def test_prepare_leaves_an_app_alone_while_its_runtime_changes(self):
        self.app.save({**self.app.conf, 'runtime': 'older'})
        with T.runtime_lock(self.app.dir, exclusive=True):
            self.assertEqual(self.w.cli('_prepare').returncode, 0)
        self.assertEqual(self.app.conf['runtime'], 'older')

    def test_import_and_lookup(self):
        spec = lab.APPS['putty']
        row = dict(spec, ok=False, passed=['install'])
        report = self.w.root / 'report'
        report.write_text(json.dumps(dict(schema=1, build=self.build, timestamp=1, apps={'putty': row})))
        r = self.w.cli('compatibility', 'import', str(report))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn('failed', self.w.cli('compatibility', 'putty').stdout)
        self.assertIn(self.build, self.w.cli('compatibility', 'PuTTY.PuTTY').stdout)
        self.assertIn('No local', self.w.cli('compatibility', 'other').stdout)
        report.write_text('{}')
        self.assertNotEqual(self.w.cli('compatibility', 'import', str(report)).returncode, 0)


class Reports(unittest.TestCase):
    def test_compare(self):
        old = dict(schema=1, apps={'demo': dict(sha256='a', passed=['install', 'open'], ok=True, first_ms=15)})
        new = dict(schema=1, apps={'demo': dict(sha256='a', passed=['install'], ok=False, first_ms=31)})
        diff = lab.compare(old, new)['demo']
        self.assertTrue(diff['regression'])
        self.assertEqual(diff['lost'], ['open'])
        self.assertEqual(diff['delta']['first_ms'], 16)
        new['apps']['demo']['sha256'] = 'other'
        with self.assertRaises(ValueError):
            lab.compare(old, new)
