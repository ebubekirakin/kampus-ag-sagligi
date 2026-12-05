"""Pytest ortak fixture'ları: testlerin ortam değişkeni ve config önbelleğinden izole çalışmasını sağlar."""

import os
import pytest

from backend.config import load_config

_CONFIG_ENV_VARS = ("NETNABIZ_CONFIG",)


@pytest.fixture(autouse=True)
def isolate_config_env():
    """Her testten önce ve sonra NETNABIZ_CONFIG ortam değişkenini temizler ve önbelleği sıfırlar."""
    saved = {key: os.environ.pop(key, None) for key in _CONFIG_ENV_VARS}
    load_config.cache_clear()
    try:
        yield
    finally:
        for key in _CONFIG_ENV_VARS:
            os.environ.pop(key, None)
            if saved[key] is not None:
                os.environ[key] = saved[key]
        load_config.cache_clear()
