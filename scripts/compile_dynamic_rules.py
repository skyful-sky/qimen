"""核對動態條件與分類，拒絕靜默改寫既有規約。"""

from qimen_lab.dynamic.catalog import PATH, encoded, table

if __name__ == "__main__":
    data = encoded()
    if PATH.exists() and data != PATH.read_bytes():
        raise ValueError("已固定的動態條件不同")
    if not PATH.exists():
        PATH.write_bytes(data)
    print(len(table().rules), table().count)
