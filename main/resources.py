"""Peak memory while an investigation runs: a background thread samples resident memory (RSS) every 0.5 s."""
import threading

import psutil


def _ollama_rss():
    total = 0
    for p in psutil.process_iter(["name", "memory_info"]):
        name = (p.info["name"] or "").lower()
        if ("ollama" in name or "llama-server" in name) and p.info["memory_info"]:
            total += p.info["memory_info"].rss
    return total


class PeakMemory:
    """Use as:  with PeakMemory() as pm: ...   then pm.result() gives peak MB for Ollama and for this Python process."""

    def __init__(self, interval=0.5):
        self.interval = interval
        self.peak_ollama = 0
        self.peak_python = 0
        self._stop = threading.Event()
        self._me = psutil.Process()

    def _sample(self):
        self.peak_ollama = max(self.peak_ollama, _ollama_rss())
        self.peak_python = max(self.peak_python, self._me.memory_info().rss)

    def _run(self):
        while not self._stop.is_set():
            self._sample()
            self._stop.wait(self.interval)

    def __enter__(self):
        self._sample()
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()
        return self

    def __exit__(self, *exc):
        self._stop.set()
        self._thread.join()
        self._sample()

    def result(self):
        return {"peak_ollama_rss_mb": round(self.peak_ollama / 2**20),
                "peak_python_rss_mb": round(self.peak_python / 2**20),
                "method": f"RSS sampled every {self.interval} s with psutil"}
