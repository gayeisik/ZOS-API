"""Python tarafındaki analizler: MTF özetleri, karşılaştırma, grafik ve CSV.

Zemax'tan gelen ham veriyi modele göndermeden önce burada özetliyoruz;
dil modeline yüzlerce sayı yerine birkaç anlamlı değer gider.
"""

from __future__ import annotations

import csv
import os

import numpy as np


def nyquist_cyc_mm(pixel_pitch_um: float) -> float:
    return 1000.0 / (2.0 * pixel_pitch_um)


def split_series(series: list[dict]) -> dict:
    """Zemax serilerini field eğrileri ve diffraction limit olarak ayırır."""
    fields = [s for s in series if "diff" not in s["label"].lower()]
    diff = next((s for s in series if "diff" in s["label"].lower()), None)
    return {"fields": fields, "diffraction": diff}


def mtf_at(freq: np.ndarray, mtf: np.ndarray, f: float) -> float:
    return float(np.interp(f, np.asarray(freq), np.asarray(mtf)))


def summarize_mtf(data: dict, nyquist: float) -> dict:
    """Her field için Nyquist/4, /2 ve Nyquist'te T/S MTF; en kötü değerler."""
    freqs = {"nyq/4": nyquist / 4, "nyq/2": nyquist / 2, "nyq": nyquist}
    rows = []
    for i, s in enumerate(data["fields"], 1):
        row = {"field": i, "label": s["label"].strip()}
        for name, f in freqs.items():
            row[f"T@{name}"] = round(mtf_at(s["freq"], s["T"], f), 4)
            row[f"S@{name}"] = round(mtf_at(s["freq"], s["S"], f), 4)
        rows.append(row)
    worst = {name: min(min(r[f"T@{name}"], r[f"S@{name}"]) for r in rows)
             for name in freqs} if rows else {}
    out = {"nyquist_cyc_mm": round(nyquist, 3), "per_field": rows, "worst": worst}
    d = data.get("diffraction")
    if d is not None:
        out["diffraction_limit"] = {name: round(mtf_at(d["freq"], d["T"], f), 4)
                                    for name, f in freqs.items()}
    return out


def check_targets(summary: dict, targets: dict) -> dict:
    """targets örn. {"nyq/2": 0.3, "nyq": 0.15}: en kötü field/yön bu değerin üstünde mi?"""
    res = {}
    for name, minimum in targets.items():
        got = summary["worst"].get(name)
        res[name] = {"target": minimum, "worst": got,
                     "pass": got is not None and got >= minimum}
    res["all_pass"] = all(v["pass"] for k, v in res.items() if isinstance(v, dict))
    return res


def compare(before: dict, after: dict) -> dict:
    """İki summarize_mtf çıktısının en kötü değer farkları."""
    return {k: {"before": before["worst"][k], "after": after["worst"][k],
                "delta": round(after["worst"][k] - before["worst"][k], 4)}
            for k in before["worst"]}


def save_csv(data: dict, path: str) -> str:
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["series", "freq_cyc_mm", "T", "S"])
        all_series = list(data["fields"])
        if data.get("diffraction") is not None:
            all_series.append(data["diffraction"])
        for s in all_series:
            for f, t, sg in zip(s["freq"], s["T"], s["S"]):
                w.writerow([s["label"].strip(), f"{f:.4f}", f"{t:.5f}", f"{sg:.5f}"])
    return path


def plot_mtf(data: dict, path: str, nyquist: float | None = None,
             title: str = "MTF") -> str:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    fig, ax = plt.subplots(figsize=(8, 5))
    colors = plt.cm.viridis(np.linspace(0, 0.9, max(len(data["fields"]), 1)))
    for c, s in zip(colors, data["fields"]):
        ax.plot(s["freq"], s["T"], color=c, label=f"{s['label'].strip()} T")
        ax.plot(s["freq"], s["S"], color=c, ls="--", label=f"{s['label'].strip()} S")
    d = data.get("diffraction")
    if d is not None:
        ax.plot(d["freq"], d["T"], color="k", lw=1.5, label="Diff. limit")
    if nyquist:
        ax.axvline(nyquist, color="r", ls=":", lw=1)
        ax.axvline(nyquist / 2, color="r", ls=":", lw=0.7)
    ax.set_xlabel("Frekans [cyc/mm]")
    ax.set_ylabel("MTF")
    ax.set_ylim(0, 1.02)
    ax.set_title(title)
    ax.grid(alpha=0.3)
    ax.legend(fontsize=7, ncol=2)
    fig.tight_layout()
    fig.savefig(path, dpi=130)
    plt.close(fig)
    return path
