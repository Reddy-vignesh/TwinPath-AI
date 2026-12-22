"""Local PLFS 2023-24 first-visit analysis. Only aggregate statistics leave memory."""

import csv
import io
import sys
import zipfile
from collections import Counter, defaultdict
from pathlib import Path


def load_groups(p, verbose=False):
    groups = defaultdict(list)
    counts = {}
    occupations = Counter()
    status = Counter()
    with zipfile.ZipFile(p) as z:
        for name in z.namelist():
            if not name.endswith(".csv"):
                continue
            with z.open(name) as f:
                rows = csv.reader(io.TextIOWrapper(f, encoding="utf-8-sig"))
                header = next(rows)
                n = bad = 0
                if name.endswith("/perv1.csv"):
                    indices = [
                        header.index(k + "_perv1")
                        for k in (
                            "b6q5",
                            "b6q7",
                            "b6q9",
                            "mult",
                            "NSS",
                            "NSC",
                            "no_qtr",
                        )
                    ]
                for row in rows:
                    n += 1
                    if len(row) != len(header):
                        bad += 1
                        continue
                    if not name.endswith("/perv1.csv"):
                        continue
                    code, occ, pay, mult, nss, nsc, q = [
                        row[i].strip() for i in indices
                    ]
                    if code not in ("31", "71", "72"):
                        continue
                    status["salaried"] += 1
                    try:
                        if not float(pay) > 0:
                            raise ValueError
                    except ValueError:
                        status["missing_or_nonpositive_pay"] += 1
                        continue
                    if not (occ.isdigit() and 1 <= len(occ) <= 3 and int(occ) > 0):
                        status["invalid_occupation"] += 1
                        continue
                    if not all(x and float(x) > 0 for x in (mult, nss, nsc, q)):
                        status["invalid_weight_inputs"] += 1
                        continue
                    quarter = row[header.index("qtr_perv1")].strip()
                    key = occ.zfill(3)
                    occupations[key] += 1
                    weight = (
                        float(mult) / (100 if int(nss) == int(nsc) else 200) / int(q)
                    )
                    groups[key].append((int(pay), weight, quarter))
                counts[Path(name).stem] = [n, len(header), bad]

    expected = {
        "perv1": [418159, 139, 0],
        "perrv": [504440, 104, 0],
        "hhv1": [101920, 37, 0],
        "hhrv": [132844, 32, 0],
    }
    if counts != expected:
        raise ValueError("Unexpected PLFS 2023-24 archive structure")
    if verbose:
        print(
            "Screening:",
            status,
            "eligible:",
            sum(occupations.values()),
            "occupation codes:",
            len(occupations),
        )
        print("NCO | count | monthly INR weighted quartiles | unweighted quartiles")
    return groups


def quantiles(pairs):
    total = sum(w for _, w in pairs)
    result = []
    cumulative = 0
    for value, weight in sorted(pairs):
        cumulative += weight
        while len(result) < 3 and cumulative >= total * (len(result) + 1) / 4:
            result.append(value)
    return result


if __name__ == "__main__":
    groups = load_groups(Path(sys.argv[1]), verbose=True)
    for key in sorted(groups):
        rows = [(v, w) for v, w, _ in groups[key]]
        # Exploratory reporting floor; does not establish statistical precision.
        if len(rows) >= 100:
            print(key, len(rows), quantiles(rows), quantiles([(v, 1) for v, _ in rows]))
