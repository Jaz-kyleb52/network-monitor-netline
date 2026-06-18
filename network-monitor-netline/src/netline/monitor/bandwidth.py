"""Monitor de ancho de banda e interfaces de red."""

import time
from dataclasses import dataclass, field
from datetime import datetime
from typing import Dict, List, Optional

import psutil


@dataclass
class BandwidthSnapshot:
    interface: str
    bytes_sent: int
    bytes_recv: int
    packets_sent: int
    packets_recv: int
    speed_sent_kbps: float = 0.0
    speed_recv_kbps: float = 0.0
    timestamp: datetime = field(default_factory=datetime.utcnow)

    def to_dict(self) -> dict:
        return {
            "interface": self.interface,
            "bytes_sent": self.bytes_sent,
            "bytes_recv": self.bytes_recv,
            "speed_sent_kbps": round(self.speed_sent_kbps, 2),
            "speed_recv_kbps": round(self.speed_recv_kbps, 2),
            "speed_sent_mbps": round(self.speed_sent_kbps / 1024, 3),
            "speed_recv_mbps": round(self.speed_recv_kbps / 1024, 3),
            "packets_sent": self.packets_sent,
            "packets_recv": self.packets_recv,
            "timestamp": self.timestamp.isoformat(),
        }


class BandwidthMonitor:
    """Monitorea el ancho de banda de todas las interfaces de red."""

    def __init__(self):
        self._prev_stats: Dict[str, psutil._common.snetio] = {}
        self._prev_time: float = time.time()
        self._history: Dict[str, List[BandwidthSnapshot]] = {}
        self.MAX_HISTORY = 60

    def get_snapshot(self) -> List[BandwidthSnapshot]:
        """Captura el estado actual de todas las interfaces."""
        current_stats = psutil.net_io_counters(pernic=True)
        current_time = time.time()
        elapsed = current_time - self._prev_time
        snapshots = []
        
        try:
            if_stats = psutil.net_if_stats()
        except Exception:
            if_stats = {}

        for iface, stats in current_stats.items():
            # Saltar loopback y pseudo-interfaces
            if "loopback" in iface.lower() or "lo" == iface.lower() or "pseudo" in iface.lower():
                continue
                
            # Solo procesar interfaces que están marcadas como "up"
            if iface in if_stats and not if_stats[iface].isup:
                continue

            snap = BandwidthSnapshot(
                interface=iface,
                bytes_sent=stats.bytes_sent,
                bytes_recv=stats.bytes_recv,
                packets_sent=stats.packets_sent,
                packets_recv=stats.packets_recv,
            )
            if iface in self._prev_stats and elapsed > 0:
                prev = self._prev_stats[iface]
                sent_diff = stats.bytes_sent - prev.bytes_sent
                recv_diff = stats.bytes_recv - prev.bytes_recv
                snap.speed_sent_kbps = max(0, (sent_diff * 8) / 1024 / elapsed)
                snap.speed_recv_kbps = max(0, (recv_diff * 8) / 1024 / elapsed)

            snapshots.append(snap)

            if iface not in self._history:
                self._history[iface] = []
            self._history[iface].append(snap)
            if len(self._history[iface]) > self.MAX_HISTORY:
                self._history[iface].pop(0)

        self._prev_stats = {k: v for k, v in current_stats.items()}
        self._prev_time = current_time
        return snapshots

    def get_history(self, interface: str) -> List[dict]:
        return [s.to_dict() for s in self._history.get(interface, [])]

    @staticmethod
    def get_interfaces_info() -> List[dict]:
        """Retorna información de las interfaces de red del sistema."""
        addrs = psutil.net_if_addrs()
        stats = psutil.net_if_stats()
        result = []
        for iface, addr_list in addrs.items():
            ipv4 = next((a.address for a in addr_list if a.family.name == "AF_INET"), None)
            iface_stats = stats.get(iface)
            result.append({
                "name": iface,
                "ipv4": ipv4,
                "is_up": iface_stats.isup if iface_stats else False,
                "speed_mbps": iface_stats.speed if iface_stats else 0,
                "mtu": iface_stats.mtu if iface_stats else 0,
            })
        return result
