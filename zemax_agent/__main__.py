"""Komut satırı:

    python -m zemax_agent --config config.yaml --file C:\\tasarim\\lens.zmx \
        --goal "EFL 50 mm'de kalsın, Nyquist/2'de en kötü MTF 0.30'un üstüne çıksın"

    python -m zemax_agent --config config.yaml --mock --goal "..."   # Zemax olmadan test
"""

from __future__ import annotations

import argparse
import datetime as dt
import os
import sys

import yaml

from .agent import DesignAgent
from .tools import ToolRunner


def load_config(path: str | None) -> dict:
    cfg = {}
    if path:
        with open(path, encoding="utf-8") as fh:
            cfg = yaml.safe_load(fh) or {}
    return cfg


def main(argv=None):
    p = argparse.ArgumentParser(prog="zemax_agent")
    p.add_argument("--config", default="config.yaml")
    p.add_argument("--file", help="Açılacak .zmx (extension modunda boş bırakılırsa açık dosya)")
    p.add_argument("--goal", required=True, help="Tasarım hedefi (serbest metin)")
    p.add_argument("--mock", action="store_true", help="Zemax yerine sahte arka uç")
    p.add_argument("--out", help="Çıktı klasörü")
    a = p.parse_args(argv)

    cfg = load_config(a.config if os.path.exists(a.config) else None)
    llm = cfg.get("llm", {})
    zcfg = cfg.get("zemax", {})
    acfg = cfg.get("analysis", {})

    out = a.out or os.path.join(cfg.get("output_dir", "ajan_ciktilari"),
                                dt.datetime.now().strftime("%Y%m%d_%H%M%S"))

    if a.mock:
        from .mock_backend import MockBackend
        backend = MockBackend(target_efl=float(zcfg.get("mock_target_efl", 50)))
    else:
        from .zemax_backend import ZemaxBackend
        backend = ZemaxBackend(mode=zcfg.get("mode", "standalone"),
                               zemax_dir=zcfg.get("install_dir"),
                               cores=int(zcfg.get("cores", 8)))
    try:
        if a.file:
            backend.open_file(os.path.abspath(a.file))

        from openai import OpenAI
        client = OpenAI(base_url=llm["base_url"],
                        api_key=os.environ.get(llm.get("api_key_env", "LLM_API_KEY"), "yok"),
                        timeout=float(llm.get("timeout_s", 300)))

        runner = ToolRunner(backend, out, float(acfg.get("pixel_pitch_um", 15)),
                            acfg.get("mtf_targets"))
        agent = DesignAgent(client, llm["model"], runner,
                            tool_mode=llm.get("tool_mode", "native"),
                            max_steps=int(cfg.get("max_steps", 40)),
                            temperature=float(llm.get("temperature", 0.2)))
        report = agent.run(a.goal)
        agent.save_transcript(os.path.join(out, "konusma.json"))
        with open(os.path.join(out, "RAPOR.md"), "w", encoding="utf-8") as fh:
            fh.write(f"# Tasarım ajanı raporu\n\n**Hedef:** {a.goal}\n\n{report}\n")
        print("\n" + "=" * 70 + "\n" + report)
        print(f"\nÇıktılar: {os.path.abspath(out)}")
    finally:
        backend.close()


if __name__ == "__main__":
    sys.exit(main())
