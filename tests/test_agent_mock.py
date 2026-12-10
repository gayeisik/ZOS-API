"""Zemax ve gerçek model sunucusu olmadan uçtan uca test.

Sahte bir LLM istemcisi önceden yazılmış araç çağrılarını yapar; mock arka uç
Zemax'ın yerini alır. Hem native hem text araç modunu dener.
"""

import json
import os
from types import SimpleNamespace as NS

import pytest

from zemax_agent import analysis
from zemax_agent.agent import DesignAgent, parse_text_tool_call
from zemax_agent.mock_backend import MockBackend
from zemax_agent.tools import ToolRunner

SCRIPT = [
    ("get_system_info", {}),
    ("build_merit_function", {"criterion": "spot", "efl_target": 50, "max_total_length": 70}),
    ("add_operand", {"type": "MNCG", "target": 2, "params": [1, 6]}),
    ("analyze_mtf", {"tag": "baslangic"}),
    ("set_variable", {"surface": 6, "param": "radius"}),
    ("optimize", {"cycles": "auto"}),
    ("analyze_mtf", {"tag": "iter1"}),
    ("save_design", {"name": "iter1 / deneme"}),
]


class FakeClient:
    def __init__(self, mode):
        self.mode, self.i = mode, 0
        self.chat = NS(completions=NS(create=self.create))

    def create(self, **kw):
        if self.mode == "native":
            assert "tools" in kw
        if self.i < len(SCRIPT):
            name, args = SCRIPT[self.i]
            self.i += 1
            if self.mode == "native":
                call = NS(id=f"c{self.i}", function=NS(name=name, arguments=json.dumps(args)))
                msg = NS(content=None, tool_calls=[call])
            else:
                block = json.dumps({"tool": name, "args": args})
                msg = NS(content=f"Şimdi {name}.\n```json\n{block}\n```", tool_calls=None)
        else:
            msg = NS(content="RAPOR: EFL hedefe çekildi.", tool_calls=None)
        return NS(choices=[NS(message=msg)])


@pytest.mark.parametrize("mode", ["native", "text"])
def test_agent_loop(tmp_path, mode):
    backend = MockBackend(target_efl=40)
    runner = ToolRunner(backend, str(tmp_path), pixel_pitch_um=15,
                        mtf_targets={"nyq/2": 0.3})
    agent = DesignAgent(FakeClient(mode), "fake", runner, tool_mode=mode, log=lambda *_: None)
    report = agent.run("EFL 50 mm olsun")
    assert report.startswith("RAPOR")
    assert abs(backend._efl() - 50) < 1e-3
    assert os.path.exists(tmp_path / "MTF_baslangic.png")
    assert os.path.exists(tmp_path / "MTF_iter1.csv")
    assert runner.saved[0].endswith("iter1___deneme.zmx")
    assert "vs_baseline" in runner.last and "targets" in runner.last
    assert runner.last["worst"]["nyq/2"] >= runner.baseline["worst"]["nyq/2"]


def test_tool_errors_are_returned_not_raised(tmp_path):
    r = ToolRunner(MockBackend(), str(tmp_path), 15)
    assert "error" in json.loads(r.run("set_surface", {"surface": 99, "radius": 10}))
    assert "error" in json.loads(r.run("rm_rf", {}))
    assert "error" in json.loads(r.run("set_variable", {"surface": 1, "param": "foo"}))


def test_save_stays_in_output_dir(tmp_path):
    r = ToolRunner(MockBackend(), str(tmp_path), 15)
    r.run("save_design", {"name": "..\\..\\Windows\\evil"})
    assert os.path.dirname(r.saved[0]) == str(tmp_path)


def test_parse_text_tool_call():
    assert parse_text_tool_call('x ```json\n{"tool": "optimize", "args": {}}\n```') == ("optimize", {})
    assert parse_text_tool_call("Rapor bitti.") is None


def test_mtf_helpers():
    import numpy as np
    f = np.linspace(0, 40, 41)
    data = {"fields": [{"label": "F1", "freq": f, "T": 1 - f / 50, "S": 1 - f / 40}],
            "diffraction": None}
    s = analysis.summarize_mtf(data, 33.33)
    assert s["worst"]["nyq"] == pytest.approx(1 - 33.33 / 40, abs=1e-3)
    assert analysis.check_targets(s, {"nyq": 0.5})["all_pass"] is False
