"""Dil modeli <-> Zemax döngüsü.

Şirket içindeki model sunucusunun OpenAI uyumlu bir uç noktası olduğu
varsayılır (vLLM, Ollama, LM Studio, TGI, LiteLLM vb. hepsi destekler).

tool_mode:
  native : Sunucu/model yerel fonksiyon çağırmayı destekliyorsa (önerilen).
  text   : Desteklemiyorsa; model araç çağrısını ```json ... ``` bloğu olarak yazar.
"""

from __future__ import annotations

import json
import os
import re
import time

from .tools import TOOL_SCHEMAS, ToolRunner

SYSTEM_PROMPT = """Sen deneyimli bir optik tasarım asistanısın ve Zemax OpticStudio'yu
araçlar üzerinden kullanıyorsun. Sayısal hesapları ASLA kafandan yapma; her değeri
araçlarla Zemax'tan al.

Çalışma şekli:
1. Önce get_system_info, get_prescription ve get_merit_function ile mevcut durumu incele,
   ardından analyze_mtf(tag="baslangic") ile başlangıç MTF'ini al.
   Merit fonksiyonu boşsa, sadece birkaç satırsa ya da kullanıcının hedefiyle uyuşmuyorsa,
   build_merit_function ile hedeften türeterek yeniden kur (EFL hedefi, maksimum uzunluk,
   cam/hava sınırları). Gerekirse add_operand ile ek kısıt koy. Kullanıcı "merit
   fonksiyonuna dokunma" dediyse kurma. Kurduğun merit fonksiyonunu raporda açıkla.
2. Hedefe göre küçük ve gerekçeli değişiklikler yap: değişken ata, gerekirse cam veya
   kalınlık değiştir, sonra optimize et.
3. Her önemli adımdan sonra analyze_mtf ile sonucu ölç ve başlangıçla karşılaştır.
4. İyileşme olan ara tasarımları save_design ile kaydet (ör. "iter2_camL2").
5. Fiziksel olarak anlamsız değerlerden kaçın: negatif kalınlık, çok ince kenar,
   aşırı küçük yarıçap, mevcut olmayan cam adları.
6. Bitirdiğinde araç çağırma; Türkçe kısa bir rapor yaz: ne değiştirdin, neden,
   merit ve MTF önce/sonra, kaydedilen dosyalar, mühendisin kontrol etmesi gerekenler.

Kullanıcının hedefi:
{goal}
"""

TEXT_TOOL_ADDENDUM = """
Araç çağırmak için cevabında YALNIZCA şu biçimde tek bir blok yaz:
```json
{{"tool": "<araç adı>", "args": {{...}}}}
```
Araç sonucu sana bir sonraki mesajda gelecek. İşin bittiğinde blok yazma, raporu yaz.

Kullanılabilir araçlar:
{tools}
"""


def _tool_list_text() -> str:
    lines = []
    for s in TOOL_SCHEMAS:
        f = s["function"]
        params = ", ".join(f["parameters"]["properties"].keys())
        lines.append(f"- {f['name']}({params}): {f['description']}")
    return "\n".join(lines)


_JSON_BLOCK = re.compile(r"```(?:json)?\s*(\{.*?\})\s*```", re.S)


def parse_text_tool_call(text: str):
    m = _JSON_BLOCK.search(text or "")
    if not m:
        return None
    try:
        obj = json.loads(m.group(1))
    except json.JSONDecodeError:
        return None
    if "tool" not in obj:
        return None
    return obj["tool"], obj.get("args") or {}


class DesignAgent:
    def __init__(self, client, model: str, runner: ToolRunner, tool_mode: str = "native",
                 max_steps: int = 40, temperature: float = 0.2, log=print):
        self.client = client
        self.model = model
        self.runner = runner
        self.tool_mode = tool_mode
        self.max_steps = max_steps
        self.temperature = temperature
        self.log = log
        self.messages: list[dict] = []

    def _chat(self):
        kw = dict(model=self.model, messages=self.messages, temperature=self.temperature)
        if self.tool_mode == "native":
            kw["tools"] = TOOL_SCHEMAS
            kw["tool_choice"] = "auto"
        return self.client.chat.completions.create(**kw).choices[0].message

    def run(self, goal: str) -> str:
        sys_prompt = SYSTEM_PROMPT.format(goal=goal)
        if self.tool_mode == "text":
            sys_prompt += TEXT_TOOL_ADDENDUM.format(tools=_tool_list_text())
        self.messages = [{"role": "system", "content": sys_prompt},
                         {"role": "user", "content": "Başla."}]

        for step in range(1, self.max_steps + 1):
            msg = self._chat()
            if self.tool_mode == "native":
                calls = msg.tool_calls or []
                self.messages.append({
                    "role": "assistant", "content": msg.content or "",
                    **({"tool_calls": [{"id": c.id, "type": "function",
                                        "function": {"name": c.function.name,
                                                     "arguments": c.function.arguments}}
                                       for c in calls]} if calls else {})})
                if not calls:
                    return msg.content or ""
                for c in calls:
                    try:
                        args = json.loads(c.function.arguments or "{}")
                    except json.JSONDecodeError:
                        args = {}
                    result = self._exec(step, c.function.name, args)
                    self.messages.append({"role": "tool", "tool_call_id": c.id,
                                          "content": result})
            else:
                text = msg.content or ""
                self.messages.append({"role": "assistant", "content": text})
                call = parse_text_tool_call(text)
                if call is None:
                    return text
                result = self._exec(step, *call)
                self.messages.append({"role": "user",
                                      "content": f"Araç sonucu ({call[0]}):\n{result}"})

        return ("Adım sınırına ulaşıldı (max_steps). Son durum kaydedilmiş ara "
                "dosyalardan incelenebilir.")

    def _exec(self, step, name, args) -> str:
        self.log(f"[{step:02d}] {name}({json.dumps(args, ensure_ascii=False)})")
        t0 = time.time()
        result = self.runner.run(name, args)
        short = result if len(result) < 300 else result[:300] + " ..."
        self.log(f"     -> ({time.time() - t0:.1f}s) {short}")
        return result

    def save_transcript(self, path: str):
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(self.messages, fh, ensure_ascii=False, indent=1)
