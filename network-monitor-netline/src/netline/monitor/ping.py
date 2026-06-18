"""Monitor de ping/latencia a múltiples hosts."""

import asyncio
import time
from dataclasses import dataclass, field
from datetime import datetime
from typing import Dict, List, Optional

import ping3


@dataclass
class PingResult:
    host: str
    latency_ms: Optional[float]  # None = timeout
    timestamp: datetime = field(default_factory=datetime.utcnow)
    success: bool = False

    def to_dict(self) -> dict:
        return {
            "host": self.host,
            "latency_ms": round(self.latency_ms, 2) if self.latency_ms else None,
            "timestamp": self.timestamp.isoformat(),
            "success": self.success,
        }


class PingMonitor:
    """Monitorea latencia a una lista de hosts en paralelo."""

    DEFAULT_HOSTS = [
        "8.8.8.8",       # Google DNS
        "1.1.1.1",       # Cloudflare DNS
        "208.67.222.222", # OpenDNS
    ]

    def __init__(self, hosts: Optional[List[str]] = None, timeout: float = 2.0):
        self.hosts = hosts or self.DEFAULT_HOSTS
        self.timeout = timeout
        self._history: Dict[str, List[PingResult]] = {h: [] for h in self.hosts}
        self.MAX_HISTORY = 60  # últimos 60 resultados por host

    def ping_host(self, host: str) -> PingResult:
        """Hace ping a un host y retorna el resultado."""
        try:
            ping3.EXCEPTIONS = True
            delay = ping3.ping(host, timeout=self.timeout, unit="ms")
            if delay is None:
                return PingResult(host=host, latency_ms=None, success=False)
            return PingResult(host=host, latency_ms=delay, success=True)
        except Exception:
            return PingResult(host=host, latency_ms=None, success=False)

    async def ping_all(self) -> List[PingResult]:
        """Hace ping a todos los hosts de forma concurrente."""
        loop = asyncio.get_event_loop()
        tasks = [
            loop.run_in_executor(None, self.ping_host, host)
            for host in self.hosts
        ]
        results = await asyncio.gather(*tasks)
        for result in results:
            history = self._history[result.host]
            history.append(result)
            if len(history) > self.MAX_HISTORY:
                history.pop(0)
        return list(results)

    def get_history(self, host: str) -> List[dict]:
        """Retorna el historial de ping de un host."""
        return [r.to_dict() for r in self._history.get(host, [])]

    def get_stats(self, host: str) -> dict:
        """Calcula estadísticas de latencia para un host."""
        history = self._history.get(host, [])
        successful = [r.latency_ms for r in history if r.success and r.latency_ms]
        if not successful:
            return {"host": host, "avg": None, "min": None, "max": None, "loss_pct": 100.0}
        loss_pct = (len(history) - len(successful)) / len(history) * 100 if history else 0
        return {
            "host": host,
            "avg": round(sum(successful) / len(successful), 2),
            "min": round(min(successful), 2),
            "max": round(max(successful), 2),
            "loss_pct": round(loss_pct, 1),
        }
