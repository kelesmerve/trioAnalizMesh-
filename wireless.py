import serial
import csv
import re
import time
import os
from datetime import datetime
from influxdb_client import InfluxDBClient, Point, WritePrecision
from influxdb_client.client.write_api import SYNCHRONOUS

# --- AYARLAR ---
SERIAL_PORT = "COM7"
BAUD_RATE = 115200

# InfluxDB Ayarlari
INFLUX_URL = "http://localhost:8086"
INFLUX_TOKEN = "MWXgxnk2mLeVdn4WDS7y7wQEy1DFM0rME7riNAIljeuMCQbaqz_44jYwWerQTxEmLrf9Po4ttTiDGdffdfKBWw=="
INFLUX_ORG = "myorg"
INFLUX_BUCKET = "mesh_data"
CSV_FILENAME = "mesh_performans_raporu.csv"

# --- YENİ ARDUINO ÇIKTISINA UYGUN REGEX DESENLERI ---

# Örnek: [ECHO] Paket: 83 | Hedef: Esra | Gecikme: 40351us | Jitter: 1200us | RTT: 80703us | Hop: 1 | RSSI: -33 dBm
pattern_analiz = r"\[ECHO\]\s+Paket:\s*(\d+)\s+\|\s+Hedef:\s*([\w]+)\s+\|\s+Gecikme:\s*(\d+)us\s+\|\s+Jitter:\s*(\d+)us\s+\|\s+RTT:\s*(\d+)us\s+\|\s+Hop:\s*(\d+)\s+\|\s+RSSI:\s*(-?\d+)\s*dBm"

# Örnek: Aktif Komsu: 2 | Basari Orani: %85.0
pattern_komsu_basari = r"Aktif Komsu:\s*(\d+)\s+\|\s+Basari Orani:\s*%([\d.]+)"

# Örnek: Trafik: 3.0 Pkt/sn | 120.5 Bayt/sn
pattern_trafik = r"Trafik:\s*([\d.]+)\s*Pkt/sn\s+\|\s*([\d.]+)\s*Bayt/sn"

# Örnek: Bos RAM: 234512 Bayt
pattern_heap = r"Bos RAM:\s*(\d+)\s*Bayt"

# Sabit CSV basliklari (Karsi_RSSI kaldirildi)
CSV_HEADERS = [
    "Zaman", "Metrik_Tipi", "Paket_No", "Hedef", "Gecikme_us", "Jitter_us",
    "RTT_us", "Hop", "Yerel_RSSI_dBm", "Paket_sn", "Bayt_sn", 
    "Basari_Orani", "Aktif_Komsu", "Bos_RAM_Bayt"
]

def init_csv():
    file_exists = os.path.isfile(CSV_FILENAME)
    with open(CSV_FILENAME, "a", newline='', encoding='utf-8') as file:
        writer = csv.writer(file)
        if not file_exists:
            writer.writerow(CSV_HEADERS)

def write_to_csv(writer, file, row_data):
    full_row = [row_data.get(header, "") for header in CSV_HEADERS]
    writer.writerow(full_row)
    file.flush()

def start_integrated_bridge():
    print(f"InfluxDB ({INFLUX_URL}) baglantisi baslatiliyor...")
    try:
        client = InfluxDBClient(url=INFLUX_URL, token=INFLUX_TOKEN, org=INFLUX_ORG)
        write_api = client.write_api(write_options=SYNCHRONOUS)
        print("[SISTEM] InfluxDB Istemcisi Hazir.")
    except Exception as e:
        print(f"[HATA] InfluxDB Baglanti Hatasi: {e}")
        return

    init_csv()
    print(f"[SISTEM] {SERIAL_PORT} portu dinleniyor... (Cikis: CTRL+C)")

    try:
        ser = serial.Serial(SERIAL_PORT, BAUD_RATE, timeout=1)

        with open(CSV_FILENAME, "a", newline='', encoding='utf-8') as file:
            writer = csv.writer(file)

            while True:
                if ser.in_waiting > 0:
                    line = ser.readline().decode('utf-8', errors='ignore').strip()
                    if not line:
                        continue

                    zaman_damgasi = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                    print(f"\n[{zaman_damgasi}] ESP32: {line}")

                    # 1. ANALIZ (Gecikme, Jitter, RTT, Hop, Local RSSI)
                    match_analiz = re.search(pattern_analiz, line)
                    if match_analiz:
                        paket_no, hedef, gecikme, jitter, rtt, hop, yerel_rssi = match_analiz.groups()
                        try:
                            write_to_csv(writer, file, {
                                "Zaman": zaman_damgasi, "Metrik_Tipi": "PAKET_METRIK",
                                "Paket_No": paket_no, "Hedef": hedef,
                                "Gecikme_us": gecikme, "Jitter_us": jitter, "RTT_us": rtt, 
                                "Hop": hop, "Yerel_RSSI_dBm": yerel_rssi
                            })

                            point = Point("mesh_performance") \
                                .tag("target_node", hedef) \
                                .field("latency_us", int(gecikme)) \
                                .field("jitter_us", int(jitter)) \
                                .field("rtt_us", int(rtt)) \
                                .field("hop_count", int(hop)) \
                                .field("local_rssi", int(yerel_rssi)) \
                                .time(time.time_ns(), WritePrecision.NS)
                            write_api.write(bucket=INFLUX_BUCKET, org=INFLUX_ORG, record=point)
                            print(f"  [OK] {hedef} -> Gecikme: {gecikme}us, Jitter: {jitter}us, RSSI: {yerel_rssi} dBm")
                        except Exception as e:
                            print(f"  [HATA] InfluxDB yazma hatasi (Analiz): {e}")
                        continue

                    # 2. AKTIF KOMSU VE BASARI ORANI (Aynı satırdalar)
                    match_komsu_basari = re.search(pattern_komsu_basari, line)
                    if match_komsu_basari:
                        komsu_sayisi, basari_orani = match_komsu_basari.groups()
                        try:
                            write_to_csv(writer, file, {
                                "Zaman": zaman_damgasi, "Metrik_Tipi": "KOMSU_BASARI",
                                "Aktif_Komsu": komsu_sayisi, "Basari_Orani": basari_orani
                            })

                            point = Point("mesh_health") \
                                .field("active_nodes", int(komsu_sayisi)) \
                                .field("success_rate", float(basari_orani)) \
                                .time(time.time_ns(), WritePrecision.NS)
                            write_api.write(bucket=INFLUX_BUCKET, org=INFLUX_ORG, record=point)
                            print(f"  [OK] Aktif Komsu: {komsu_sayisi} | Basari Orani: %{basari_orani}")
                        except Exception as e:
                            print(f"  [HATA] InfluxDB yazma hatasi (Komsu/Basari): {e}")
                        continue

                    # 3. AG TRAFIGI (Throughput)
                    match_trafik = re.search(pattern_trafik, line)
                    if match_trafik:
                        pps, bps = match_trafik.groups()
                        try:
                            write_to_csv(writer, file, {
                                "Zaman": zaman_damgasi, "Metrik_Tipi": "AG_TRAFIGI",
                                "Paket_sn": pps, "Bayt_sn": bps
                            })

                            point = Point("mesh_traffic") \
                                .field("packets_per_sec", float(pps)) \
                                .field("bytes_per_sec", float(bps)) \
                                .time(time.time_ns(), WritePrecision.NS)
                            write_api.write(bucket=INFLUX_BUCKET, org=INFLUX_ORG, record=point)
                            print(f"  [OK] Trafik -> {pps} pkt/sn, {bps} bayt/sn")
                        except Exception as e:
                            print(f"  [HATA] InfluxDB yazma hatasi (Trafik): {e}")
                        continue

                    # 4. BOS RAM (HEAP) YUKU
                    match_heap = re.search(pattern_heap, line)
                    if match_heap:
                        bos_ram = match_heap.group(1)
                        try:
                            write_to_csv(writer, file, {
                                "Zaman": zaman_damgasi, "Metrik_Tipi": "SISTEM_DURUMU",
                                "Bos_RAM_Bayt": bos_ram
                            })

                            point = Point("mesh_health") \
                                .field("free_heap_bytes", int(bos_ram)) \
                                .time(time.time_ns(), WritePrecision.NS)
                            write_api.write(bucket=INFLUX_BUCKET, org=INFLUX_ORG, record=point)
                            print(f"  [OK] Bos RAM -> {bos_ram} Bayt")
                        except Exception as e:
                            print(f"  [HATA] InfluxDB yazma hatasi (RAM): {e}")
                        continue

    except serial.SerialException:
        print("\n[HATA] COM portu acilamadi. Arduino IDE Seri Monitoru aciksa kapatin.")
    except KeyboardInterrupt:
        print("\n[SISTEM] Islem durduruldu.")
    except Exception as e:
        print(f"\n[HATA] Beklenmeyen Hata: {e}")
    finally:
        if 'client' in locals():
            client.close()
        if 'ser' in locals() and ser.is_open:
            ser.close()

if __name__ == "__main__":
    start_integrated_bridge()