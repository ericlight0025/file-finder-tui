"""所有測試只使用 pytest 暫存資料，不接觸真實搜尋根目錄。"""

import json

import pytest

from finder import Config, Root


@pytest.fixture
def project(tmp_path):
    roots = tuple(Root(f"測試根目錄 {index}", tmp_path / f"root{index}") for index in range(3))
    for root in roots:
        root.path.mkdir()
    config_path = tmp_path / "config.json"
    # 測試預設收錄所有副檔名（extensions 為空），名稱比對行為才能涵蓋各種檔案；類型篩選另有專門測試。
    config_path.write_text(json.dumps({"roots": [{"name": root.name, "path": str(root.path)} for root in roots],
                                       "extensions": []}, ensure_ascii=False), encoding="utf-8")
    return Config(roots, extensions=()), config_path
