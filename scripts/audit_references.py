"""查核天紀定稿等級及地點，不匯出原文。"""
from collections import Counter
from pathlib import Path
import json
from qimen_lab.references import lecture_rows, locations, SHA, URL

ROOT = Path(__file__).resolve().parents[1]


def main():
    classes = Counter()
    accepted = Counter()
    for ref, grade, text in lecture_rows(ROOT):
        classes[grade] += 1
        if text is not None:
            assert grade == '确定'
            accepted[ref.split('#')[0]] += 1
    regions = Counter(row['countryCode'] for row in locations(ROOT))
    assert classes == {'确定':26289, '可能':47, '无法确定':1} and len(accepted) == 17
    assert sum(regions.values()) == 35050
    report = dict(confirmed=sum(accepted.values()), by_lecture=dict(accepted),
                  uncertain=classes['可能'], unresolved=classes['无法确定'],
                  locations=sum(regions.values()), regions=len(regions), source=URL, sha256=SHA)
    print(report)
    (ROOT / 'reports/tianji_sources.json').write_text(json.dumps(report, indent=2) + '\n')


if __name__ == '__main__':
    main()
