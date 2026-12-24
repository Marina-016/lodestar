import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from lodestar.config import load_config
from lodestar.web.desktop import app_command, prepare_profile, profile_directory
from lodestar.web.server import WebApp


class DesktopTests(unittest.TestCase):
    def test_new_install_ignores_copied_data_and_environment(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            install = root / 'extracted'
            install.mkdir()
            (install / '.env.local').write_text('LODESTAR_MODEL=legacy-marker', encoding='utf-8')
            legacy = install / 'workspace' / 'web'
            legacy.mkdir(parents=True)
            (legacy / 'web.db').write_bytes(b'copied legacy data')
            profile = profile_directory(install, root / 'AppData')
            self.assertNotEqual(profile, profile_directory(root / 'another install', root / 'AppData'))
            self.assertNotEqual(profile, profile_directory(install, root / 'Another user'))
            template = Path(__file__).resolve().parents[1] / '.env.example'
            prepare_profile(profile, template)
            (profile / '.env').write_text('LODESTAR_LLM_MODE=mock\nLODESTAR_MODEL=clean-marker', encoding='utf-8')
            prepare_profile(profile, template)
            with patch.dict(os.environ, {'LODESTAR_CONFIG_DIR':str(profile)}, clear=True):
                cfg = load_config()
            self.assertEqual(cfg.model, 'clean-marker')
            self.assertEqual(cfg.llm_mode, 'mock')
            self.assertEqual((legacy / 'web.db').read_bytes(), b'copied legacy data')
            self.assertFalse((profile / 'web' / 'web.db').exists())
            from dataclasses import replace
            app = WebApp(replace(cfg, db_path=profile / 'web' / 'web.db', workspace_dir=profile / 'web'))
            try:
                with app.workspace() as ws:
                    self.assertEqual(ws.conn.execute('SELECT count(*) FROM messages').fetchone()[0], 0)
                    self.assertEqual(ws.conn.execute('SELECT count(*) FROM assistant_memories').fetchone()[0], 0)
            finally:
                app.close()

    def test_app_window_is_scoped_to_the_installation(self):
        profile = Path('profile with space')
        command = app_command(Path('Edge Folder/msedge.exe'), 'http://127.0.0.1:8430/', profile)
        self.assertEqual(command[1], '--app=http://127.0.0.1:8430/')
        self.assertEqual(command[2], f'--user-data-dir={profile / "browser"}')
        self.assertNotIn('--disable-web-security', command)
