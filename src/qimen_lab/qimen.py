"""時家、刻家與出生時刻局。傳入實際時間，無時間時不得立局。"""

from datetime import datetime
from functools import lru_cache
from importlib import import_module
from pathlib import Path
import sys

from qimen_lab.calendar import ChartClock
from qimen_lab.sources import check_engine

CHOICES = {"chaibu": 1, "zhirun": 2}


@lru_cache
def load_kin(root: Path):
    """上游使用絕對匯入，避免佔用或誤用同名 config 模組。"""
    folder = check_engine(root, "kinqimen").resolve()
    names = ("angan", "jieqi", "config", "kinqimen")
    if any(n in sys.modules for n in names):
        raise RuntimeError("上游模組名稱衝突，須隔離程序")
    sys.path.insert(0, str(folder))
    try:
        module = import_module("kinqimen")
        if any(Path(sys.modules[n].__file__).resolve().parent != folder for n in names):
            raise RuntimeError("奇門引擎路徑不符")
        return module
    finally:
        sys.path.remove(str(folder))
        for n in names:
            sys.modules.pop(n, None)


@lru_cache
def load_bazaar(root: Path):
    folder = check_engine(root, "bazaar-of-fates").resolve()
    sys.path.insert(0, str(folder))
    try:
        mod = import_module("fortune.qimen_ext")
        if Path(mod.__file__).resolve().parent.parent != folder:
            raise RuntimeError("奇門引擎路徑不符")
        return mod
    finally:
        sys.path.remove(str(folder))


def kin_chart(t: datetime, root: Path, method: str = "chaibu", unit: str = "hour") -> dict:
    """kinqimen 上游以東八區排盤。刻局沿用上游刻干支定義。"""
    if t.tzinfo is not None or method not in CHOICES or unit not in ("hour", "minute"):
        raise ValueError("需無時區東八區時刻及有效排局法")
    engine = load_kin(root).Qimen(*t.timetuple()[:5])
    return (engine.pan if unit == "hour" else engine.pan_minute)(CHOICES[method])


def ju_kin(t: datetime, root: Path, method: str) -> tuple[str, int, str]:
    if t.tzinfo is not None or method not in CHOICES:
        raise ValueError("無效的定局參數")
    config = load_kin(root).config
    args = t.timetuple()[:5]
    label = getattr(config, "qimen_ju_name_" + method)(*args)
    return label[:2], "一二三四五六七八九".index(label[2]) + 1, config.jq(*args)


def hour_chart(clock: ChartClock, root: Path, method: str = "chaibu") -> dict:
    """節氣用瞬間，干支用所選當地鐘。置閏按當地符頭取局。"""
    if method not in CHOICES:
        raise ValueError("未識別的時家排局法")
    delta = (clock.local - clock.utc.replace(tzinfo=None)).total_seconds() / 3600
    # 視太陽時可能逐分改變時差，節令以 UTC 查取，避免對各分鐘另建星曆快取。
    engine = load_bazaar(root)
    if method == "chaibu":
        return engine.cast_hour(clock.local, 0, method, term_dt=clock.utc.replace(tzinfo=None))
    return engine.cast_hour(clock.local, delta, method)


def natal_chart(birth: ChartClock, root: Path, method="chaibu") -> dict:
    return {"anchor": "birth", "basis": birth.basis, "chart": hour_chart(birth, root, method)}
