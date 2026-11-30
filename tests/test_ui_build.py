from pathlib import Path

import pytest

from quorum.web import build
from quorum.web.process import main


def test_install_uses_lockfile_and_builds_in_source_root(tmp_path, monkeypatch):
    frontend = tmp_path / 'frontend'
    frontend.mkdir()
    (frontend / 'package-lock.json').write_text('{}')
    monkeypatch.setattr(build.shutil, 'which', lambda name: '/tools/npm')
    calls = []
    monkeypatch.setattr(build.subprocess, 'run', lambda args, **kwargs: calls.append((args, kwargs)))
    assert main(['install', '--root', str(tmp_path)]) == 0
    assert [args[1:] for args, _ in calls] == [['ci', '--no-audit', '--no-fund'], ['run', 'build']]
    assert all(options == {'cwd': frontend, 'check': True} for _, options in calls)


def test_missing_sources_and_dependencies_explain_recovery(tmp_path):
    with pytest.raises(ValueError, match='--root'):
        build.run('build', tmp_path)
    frontend = tmp_path / 'frontend'
    frontend.mkdir()
    (frontend / 'package-lock.json').write_text('{}')
    with pytest.raises(ValueError, match='quorum ui install'):
        build.run('build', tmp_path)


def test_compiled_assets_exist_and_html_uses_local_modules():
    root = Path('src/quorum/web/static/dist')
    html = (root / 'index.html').read_text()
    assert '/assets/workspace.js' in html
    assert '/assets/workspace.css' in html
    assert 'type="module"' in html
    assert (root / 'workspace.js').stat().st_size > 1000
    assert 'https://' not in html
