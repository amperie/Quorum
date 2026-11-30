from pathlib import Path

from fastapi.testclient import TestClient

from quorum.services.explorer import ExplorerService
from quorum.storage import StorageConfig, create_backend
from quorum.web.app import create_app
from tests.test_explorer_http import TOKEN


def test_ui_assets_are_compiled_local_and_path_bounded(tmp_path):
    with create_backend(StorageConfig(file={'root':tmp_path/'store'})) as store:
        with TestClient(create_app(ExplorerService(store), TOKEN), base_url='http://127.0.0.1') as client:
            html=client.get('/')
            assert html.status_code==200
            assert '/assets/workspace.js' in html.text
            for name in ('workspace.js','workspace.css'):
                response=client.get('/assets/'+name)
                assert response.status_code==200
                assert response.content==Path('src/quorum/web/static/dist',name).read_bytes()
                assert response.headers['x-content-type-options']=='nosniff'
            for name in ('missing.js','index.html','..%5Capp.py','%2e%2e%2fapp.py'):
                assert client.get('/assets/'+name).status_code==404
