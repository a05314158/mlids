import time
import pandas as pd
from services.packet_service import MLIDSNetworkSniffer
from feature_engineer import extract_features

# --- НАСТРОЙКИ ---
MINUTES_TO_COLLECT = 10  # Время сбора в минутах
TIME_WINDOW = 2  # Окно анализа (секунды)
INTERFACE = "Ethernet"  # Твой интерфейс


# -----------------

def main():
    total_cycles = (MINUTES_TO_COLLECT * 60) // TIME_WINDOW
    print(f"[*] Запуск сбора реального трафика на {MINUTES_TO_COLLECT} минут...")
    print(f"[*] Всего будет собрано {total_cycles} векторов данных.")

    sniffer = MLIDSNetworkSniffer()
    sniffer.set_config(INTERFACE, "ip or udp")
    sniffer.start_sniffing()

    all_features = []

    try:
        for i in range(total_cycles):
            time.sleep(TIME_WINDOW)
            packets = sniffer.get_packets()

            if packets:
                # Извлекаем 13 признаков
                features = extract_features(packets, time.time()).features
                all_features.append(features)

            # Печатаем прогресс каждую минуту
            if (i + 1) % (60 // TIME_WINDOW) == 0:
                elapsed_min = (i + 1) // (60 // TIME_WINDOW)
                print(f"[+] Прошло {elapsed_min}/{MINUTES_TO_COLLECT} минут. Собрано {len(all_features)} векторов.")

    except KeyboardInterrupt:
        print("\n[!] Сбор прерван пользователем. Сохраняем то, что успели собрать...")
    finally:
        sniffer.stop_sniffing()

    # Сохраняем в CSV
    if all_features:
        df = pd.DataFrame(all_features)
        # Дадим колонкам имена от f_1 до f_13
        df.columns = [f"f_{i + 1}" for i in range(13)]
        df.to_csv("real_traffic_dataset.csv", index=False)
        print(f"\n[V] Успех! {len(df)} строк реальных данных сохранено в 'real_traffic_dataset.csv'")
    else:
        print("\n[X] Ошибка: Не собрано ни одного пакета.")


# ЭТА СТРОКА РЕШАЕТ ОШИБКУ В WINDOWS
if __name__ == '__main__':
    main()