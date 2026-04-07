# services/packet_service.py
from abc import ABC, abstractmethod
from typing import List, Optional
from data_structures import PacketData
from config import Config


class PacketSnifferInterface(ABC):
    @abstractmethod
    def set_config(self, iface_name: str, bpf_filter: str) -> None:
        pass

    @abstractmethod
    def start_sniffing(self) -> None:
        pass

    @abstractmethod
    def stop_sniffing(self) -> None:
        pass

    @abstractmethod
    def get_packets(self) -> List[PacketData]:
        pass


class MLIDSNetworkSniffer(PacketSnifferInterface):
    def __init__(self, config: Config = None):
        # Leverage existing PacketSniffer implementation
        from sniffer import PacketSniffer
        self.sniffer = PacketSniffer()
        self.config = config or Config

    def set_config(self, iface_name: str, bpf_filter: str) -> None:
        self.sniffer.set_config(iface_name, bpf_filter)

    def start_sniffing(self) -> None:
        self.sniffer.start_sniffing()

    def stop_sniffing(self) -> None:
        self.sniffer.stop_sniffing()

    def get_packets(self) -> List[PacketData]:
        return self.sniffer.get_packets()

    def get_status(self) -> dict:
        """Get current sniffer status for monitoring"""
        return {
            "queue_size": self.sniffer.queue.qsize() if hasattr(self.sniffer, 'queue') else 0,
            "is_active": self.sniffer.process.is_alive() if self.sniffer.process else False
        }
