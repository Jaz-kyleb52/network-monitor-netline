"""Descubrimiento de dispositivos en la red local."""

import asyncio
import socket
from dataclasses import dataclass, field
from datetime import datetime
from typing import List, Optional
import subprocess
import ipaddress

import psutil


@dataclass
class Device:
    ip: str
    hostname: Optional[str] = None
    is_alive: bool = False
    latency_ms: Optional[float] = None
    last_seen: datetime = field(default_factory=datetime.utcnow)

    def to_dict(self) -> dict:
        return {
            "ip": self.ip,
            "hostname": self.hostname or "Desconocido",
            "is_alive": self.is_alive,
            "latency_ms": self.latency_ms,
            "last_seen": self.last_seen.isoformat(),
        }


def _get_local_subnet() -> Optional[str]:
    """Detecta la subred local principal (ej: 192.168.1.0/24)."""
    primary_ip = None
    try:
        # Intenta determinar la IP local que tiene salida a internet
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("8.8.8.8", 80))
            primary_ip = s.getsockname()[0]
    except Exception:
        pass

    for iface, addrs in psutil.net_if_addrs().items():
        for addr in addrs:
            if addr.family.name == "AF_INET" and not addr.address.startswith("127."):
                if primary_ip and addr.address != primary_ip:
                    continue  # Si sabemos la IP principal, ignoramos las demás
                try:
                    net = ipaddress.IPv4Network(
                        f"{addr.address}/{addr.netmask}", strict=False
                    )
                    # Limitamos para evitar escanear redes inmensas (ej /16)
                    if net.num_addresses <= 1024:
                        return str(net)
                except Exception:
                    continue
    return None


def _ping_host(ip: str) -> Optional[float]:
    """Ping simple usando el comando del sistema (no requiere root)."""
    try:
        result = subprocess.run(
            ["ping", "-n", "1", "-w", "500", ip],
            capture_output=True,
            text=True,
            timeout=2,
        )
        if result.returncode == 0:
            for line in result.stdout.splitlines():
                if "tiempo" in line.lower() or "time" in line.lower():
                    parts = line.split("=")
                    for part in parts:
                        part = part.strip().replace("ms", "").strip()
                        try:
                            return float(part.split()[0])
                        except Exception:
                            continue
            return 0.0
    except Exception:
        pass
    return None


def _resolve_hostname(ip: str) -> Optional[str]:
    try:
        return socket.gethostbyaddr(ip)[0]
    except Exception:
        return None


class DeviceDiscovery:
    """Descubre dispositivos activos en la red local."""

    def __init__(self, subnet: Optional[str] = None, max_workers: int = 50):
        self.subnet = subnet or _get_local_subnet()
        self.max_workers = max_workers
        self._devices: List[Device] = []

    async def scan(self) -> List[Device]:
        """Escanea todos los hosts de la subred en paralelo."""
        if not self.subnet:
            return []

        network = ipaddress.IPv4Network(self.subnet, strict=False)
        hosts = list(network.hosts())

        sem = asyncio.Semaphore(self.max_workers)
        loop = asyncio.get_event_loop()

        async def check_host(ip: str) -> Optional[Device]:
            async with sem:
                latency = await loop.run_in_executor(None, _ping_host, ip)
                if latency is not None:
                    hostname = await loop.run_in_executor(None, _resolve_hostname, ip)
                    return Device(
                        ip=ip,
                        hostname=hostname,
                        is_alive=True,
                        latency_ms=latency,
                    )
            return None

        tasks = [check_host(str(ip)) for ip in hosts]
        results = await asyncio.gather(*tasks)
        self._devices = [d for d in results if d is not None]
        self._devices.sort(key=lambda d: [int(x) for x in d.ip.split(".")])
        return self._devices

    @property
    def devices(self) -> List[dict]:
        return [d.to_dict() for d in self._devices]

    @property
    def detected_subnet(self) -> str:
        return self.subnet or "No detectada"
