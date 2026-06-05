import json
from pathlib import Path
from typing import Any, Dict

CONFIG_FILE = Path(__file__).parent.parent / "config.json"

_DEFAULTS: Dict[str, Any] = {
    "base_dir": "",
    "copy_local_dest": "",
    "copy_cloud_dest": "",
}


class ConfigManager:
    _instance = None

    def __new__(cls):
        if cls._instance is None:
            instance = super().__new__(cls)
            instance._data = _DEFAULTS.copy()
            instance._load()
            cls._instance = instance
        return cls._instance

    def _load(self):
        if CONFIG_FILE.exists():
            try:
                with open(CONFIG_FILE, "r", encoding="utf-8") as f:
                    self._data.update(json.load(f))
            except Exception:
                pass

    def save(self):
        try:
            with open(CONFIG_FILE, "w", encoding="utf-8") as f:
                json.dump(self._data, f, indent=2, ensure_ascii=False)
        except Exception:
            pass

    def _get(self, key: str) -> str:
        return self._data.get(key, "")

    def _set(self, key: str, value: str):
        self._data[key] = value
        self.save()

    @property
    def base_dir(self) -> str:
        return self._get("base_dir")

    @base_dir.setter
    def base_dir(self, value: str):
        self._set("base_dir", value)

    @property
    def copy_local_dest(self) -> str:
        return self._get("copy_local_dest")

    @copy_local_dest.setter
    def copy_local_dest(self, value: str):
        self._set("copy_local_dest", value)

    @property
    def copy_cloud_dest(self) -> str:
        return self._get("copy_cloud_dest")

    @copy_cloud_dest.setter
    def copy_cloud_dest(self, value: str):
        self._set("copy_cloud_dest", value)
