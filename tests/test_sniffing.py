# test_sniffing.py
from scapy.all import sniff
import sys

def packet_handler(packet):
    print(f"Captured packet: {packet.summary()}")
    return True

print("Testing packet capture...")
try:
    # Попробуем захват с коротким временем
    packets = sniff(timeout=10, count=5, filter="ip or udp")
    print(f"Captured {len(packets)} packets")
    for p in packets:
        print(p.summary())
except Exception as e:
    print(f"Error during capture: {e}")
