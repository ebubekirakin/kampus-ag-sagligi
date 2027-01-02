"""Canlı görünüm yenileme davranışını küçük bir JavaScript ortamında sınar."""
import shutil
import subprocess
from pathlib import Path

import pytest


def test_refresh_stops_when_view_is_removed():
    node = shutil.which("node")
    if not node:
        pytest.skip("Node bulunamadı")
    script = """
    global.window = global;
    global.document = { hidden: false, activeElement: {} };
    let timer, calls = 0;
    global.setTimeout = function (fn) { timer = fn; };
    require('./web/assets/ortak.js');
    const view = { isConnected: true, getClientRects: () => [1], contains: () => false };
    NN.canliYenile(view, () => { calls++; });
    timer();
    setImmediate(() => {
      if (calls !== 1 || typeof timer !== 'function') process.exit(1);
      view.isConnected = false;
      timer();
      if (calls !== 1) process.exit(1);
    });
    """
    subprocess.run([node, "-e", script], cwd=Path(__file__).resolve().parents[1], check=True, timeout=10)
