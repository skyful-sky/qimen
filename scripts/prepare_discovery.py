"""依已鎖定的原始版本一次切分。核驗模式不讀取封存分區。"""

from argparse import ArgumentParser
from qimen_lab.data.splits import NAMES, build, verify, manifest_path, path


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("datasets", nargs="*", default=list(NAMES))
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    for name in args.datasets:
        if name not in NAMES:
            parser.error("未知資料來源")
        if (
            args.verify
            or manifest_path(name).exists()
            and path(name, "confirmation").exists()
        ):
            record = verify(name)
        else:
            record = build(name)
        print(name, {k: v["rows"] for k, v in record["parts"].items()}, flush=True)


if __name__ == "__main__":
    main()
