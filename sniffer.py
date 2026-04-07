# sniffer.py
import multiprocessing
from datetime import datetime
from typing import Optional, Dict
from cachetools import LRUCache

from config import BPF_FILTER, sniffer_logger
from data_structures import PacketData

try:
    from scapy.all import sniff, IP, TCP, UDP, DNS
except ImportError:
    sniffer_logger.critical("Scapy не найдена. Установите scapy.")
    raise


class PacketSniffer:
    def __init__(self):
        # Очередь для передачи данных между процессами
        self.queue = multiprocessing.Queue(maxsize=10000)
        self.stop_event = multiprocessing.Event()
        self.process: Optional[multiprocessing.Process] = None
        self.iface_to_use: Optional[str] = None
        self.bpf_filter: str = BPF_FILTER

    def set_config(self, iface_name: str, bpf_filter: str):
        self.iface_to_use = iface_name
        self.bpf_filter = bpf_filter

    def start_sniffing(self):
        if self.process and self.process.is_alive():
            return

        if not self.iface_to_use:
            sniffer_logger.error("Сетевой интерфейс не задан!")
            return

        self.stop_event.clear()
        sniffer_logger.info(f"Запуск захвата на '{self.iface_to_use}' (Фильтр: {self.bpf_filter})")

        # Запускаем сниффер в отдельном ПРОЦЕССЕ
        self.process = multiprocessing.Process(
            target=self._sniff_process_loop,
            args=(self.iface_to_use, self.bpf_filter, self.queue, self.stop_event),
            daemon=True
        )
        self.process.start()

    def stop_sniffing(self):
        if self.process and self.process.is_alive():
            self.stop_event.set()
            self.process.join(timeout=3.0)
            if self.process.is_alive():
                self.process.terminate()
            sniffer_logger.info("Захват трафика остановлен.")

    def get_packets(self) -> list[PacketData]:
        """Извлекает все накопленные пакеты из очереди."""
        packets = []
        while not self.queue.empty():
            try:
                packets.append(self.queue.get_nowait())
            except multiprocessing.queues.Empty:
                break
        return packets

    @staticmethod
    def _sniff_process_loop(iface: str, bpf_filter: str, queue: multiprocessing.Queue,
                            stop_event: multiprocessing.Event):
        """Эта функция работает в изолированном процессе."""
        # LRU Cache защищает от утечек памяти (максимум 10 000 доменов)
        dns_cache = LRUCache(maxsize=10000)

        def packet_callback(packet):
            try:
                # 1. Парсим DNS
                if packet.haslayer(DNS) and packet.getlayer(DNS).qr == 1 and packet.getlayer(DNS).an:
                    for answer in packet.getlayer(DNS).an:
                        if answer.type == 1:  # A-запись
                            dns_cache[answer.rdata] = answer.rrname.decode('utf-8').strip('.')

                if not packet.haslayer(IP):
                    return

                ip_layer = packet[IP]
                src_ip, dst_ip = ip_layer.src, ip_layer.dst
                domain = dns_cache.get(dst_ip) or dns_cache.get(src_ip)

                is_tcp = packet.haslayer(TCP)
                is_udp = packet.haslayer(UDP)
                src_port, dst_port, tcp_flags, protocol = None, None, {}, 'OTHER'

                if is_tcp:
                    tcp_layer = packet.getlayer(TCP)
                    src_port, dst_port = tcp_layer.sport, tcp_layer.dport
                    flags_str = str(tcp_layer.flags)
                    tcp_flags = {'SYN': 'S' in flags_str, 'ACK': 'A' in flags_str}
                    protocol = 'TCP'
                elif is_udp:
                    udp_layer = packet.getlayer(UDP)
                    src_port, dst_port = udp_layer.sport, udp_layer.dport
                    protocol = 'UDP'

                pkt_data = PacketData(
                    timestamp=datetime.now(), src_ip=src_ip, dst_ip=dst_ip,
                    src_port=src_port, dst_port=dst_port, length=len(packet),
                    is_tcp=is_tcp, is_udp=is_udp, tcp_flags=tcp_flags,
                    protocol=protocol, domain=domain
                )

                # Отправляем в основной процесс (если очередь не переполнена)
                if not queue.full():
                    queue.put_nowait(pkt_data)

            except Exception as e:
                # В фоновом процессе принты не видны, пишем в лог
                sniffer_logger.error(f"Ошибка парсинга пакета: {e}", exc_info=True)

        # Запуск блокирующего сниффера Scapy
        sniff(
            iface=iface,
            filter=bpf_filter,
            store=0,
            prn=packet_callback,
            stop_filter=lambda _: stop_event.is_set()
        )
