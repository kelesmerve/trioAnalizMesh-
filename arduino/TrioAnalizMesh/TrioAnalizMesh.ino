#include "painlessMesh.h"
#include <ArduinoJson.h>
#include <map>

#define MESH_PREFIX     "TrioAnalizMesh" 
#define MESH_PASSWORD   "123456789"
#define MESH_PORT       5555
#define CALC_WINDOW     10  

// --- CIHAZ ISIMLENDIRME ---
const char* getNameFromID(uint32_t id) {
    switch(id) {
        case 3724407101: return "Merve";
        case 3711136689: return "Esra";
        case 3724369149: return "Zehra"; 
        default: return "Bilinmeyen_Cihaz";
    }
}

// --- ANALIZ VE HATA TAKIP DEGISKENLERI ---
std::map<uint32_t, uint32_t> node_packet_count; 
std::map<uint32_t, uint32_t> last_seen_id;      
std::map<uint32_t, uint32_t> lost_packet_count; 
uint32_t duplicate_req = 0;                     

Scheduler userScheduler;
painlessMesh mesh;

uint32_t msg_id = 0;
uint32_t rx_packets = 0;      
uint32_t rx_bytes = 0;        
uint32_t window_sent_msgs = 0;
uint32_t window_successful_echos = 0; 
uint32_t prev_latency = 0; 

// --- GERÇEK HOP SAYISI HESAPLAMA FONKSİYONU ---
// Rekürsif (kendi kendini çağıran) bir arama ile ağaçtaki derinliği bulur
int calculateTrueHopCount(String topologyJson, uint32_t targetNode, int currentDepth) {
    JsonDocument doc;
    DeserializationError error = deserializeJson(doc, topologyJson);
    if (error) return -1; // Ağaç okunamadıysa

    // Kendi bağlandığımız düğümler "subs" (alt dallar) dizisinde tutulur
    JsonArray subs = doc["subs"];
    if (subs.isNull()) return -1; 

    for (JsonObject sub : subs) {
        uint32_t subNodeId = sub["nodeId"];
        
        // Eğer aradığımız cihaz doğrudan bu dal ise, derinliği döndür
        if (subNodeId == targetNode) {
            return currentDepth;
        }
        
        // Eğer bu dalın altında başka dallar (subs) varsa, oraya doğru dal (rekürsif)
        if (sub.containsKey("subs")) {
            String subJson;
            serializeJson(sub, subJson);
            int subHop = calculateTrueHopCount(subJson, targetNode, currentDepth + 1);
            if (subHop != -1) return subHop; // Bulduysak geri döndür
        }
    }
    return -1; // Bu dalda bulamadık
}

// --- ANALIZ RAPORLAMA FONKSIYONU ---
void calcThroughput() {
    int nodeCount = mesh.getNodeList().size();
    float pps = rx_packets / (float)CALC_WINDOW;  
    float bps = rx_bytes / (float)CALC_WINDOW;    
    
    uint32_t expected_total_echos = window_sent_msgs * nodeCount;
    float success_rate = (expected_total_echos > 0) ? 
                         ((float)window_successful_echos / expected_total_echos) * 100.0 : 0.0;
    if (success_rate > 100.0) success_rate = 100.0;

    Serial.println("\n===========================================");
    Serial.println("--- GENEL AG PERFORMANSI ---");
    Serial.printf("Aktif Komsu: %d | Basari Orani: %%%.1f\n", nodeCount, success_rate);
    Serial.printf("Trafik: %.1f Pkt/sn | %.1f Bayt/sn\n", pps, bps);
    Serial.printf("Bos RAM: %u Bayt\n", ESP.getFreeHeap());
    
    Serial.println("\n--- DUGUM BAZLI HATA ANALIZI ---");
    if (node_packet_count.empty()) {
        Serial.println(" -> Veri akisi yok.");
    } else {
        for (auto const& [nodeID, count] : node_packet_count) {
            uint32_t lost = lost_packet_count[nodeID];
            Serial.printf(" -> %s [%u]: Alinan: %u | Kayip: %u\n", 
                          getNameFromID(nodeID), nodeID, count, lost);
        }
        if(duplicate_req > 0) {
            Serial.printf(" -> Toplam Tekrar Eden/Sirasiz Paket: %u\n", duplicate_req);
        }
    }
    Serial.println("===========================================\n");

    rx_packets = 0; rx_bytes = 0;
    window_sent_msgs = 0; window_successful_echos = 0;
    node_packet_count.clear(); lost_packet_count.clear(); duplicate_req = 0;
}

// --- TEKIL PAKET GONDERIMI ---
void sendMessage() {
    msg_id++;
    window_sent_msgs++; 
    
    JsonDocument doc;
    doc["id"] = msg_id;
    doc["t"] = mesh.getNodeTime(); 
    // "h" değişkenini JSON'dan kaldırdık, artık otonom hesaplanıyor
    doc["type"] = "REQ";
    doc["sender"] = mesh.getNodeId();

    String msg;
    serializeJson(doc, msg);
    mesh.sendBroadcast(msg);
    Serial.printf("[GONDERILDI] ID: %u\n", msg_id);
}

Task taskSendMessage(TASK_SECOND * 2, TASK_FOREVER, &sendMessage);
Task taskCalcThroughput(TASK_SECOND * CALC_WINDOW, TASK_FOREVER, &calcThroughput);


// --- GELEN PAKET ISLEME ---
void receivedCallback(uint32_t from, String &msg) {
    JsonDocument doc;
    if (deserializeJson(doc, msg)) return;

    rx_packets++;
    rx_bytes += msg.length();

    String type = doc["type"].as<String>();
    uint32_t id = doc["id"];
    uint32_t send_time = doc["t"];
    uint32_t original_sender = doc["sender"];
    uint32_t now = mesh.getNodeTime();
    int rssi = WiFi.RSSI(); 

    if (type == "REQ") {
        node_packet_count[original_sender]++;
        if (last_seen_id.count(original_sender) > 0) {
            uint32_t expected = last_seen_id[original_sender] + 1;
            if (id > expected) lost_packet_count[original_sender] += (id - expected);
            if (id <= last_seen_id[original_sender]) duplicate_req++;
        }
        last_seen_id[original_sender] = id;

        JsonDocument replyDoc;
        replyDoc["id"] = id;
        replyDoc["t"] = send_time;
        replyDoc["type"] = "ECHO";
        replyDoc["sender"] = original_sender;
        
        String replyMsg;
        serializeJson(replyDoc, replyMsg);
        mesh.sendSingle(from, replyMsg);
    } 
    else if (type == "ECHO" && original_sender == mesh.getNodeId()) {
        window_successful_echos++;
        uint32_t rtt = now - send_time;
        uint32_t latency = rtt / 2;
        
        uint32_t jitter = (latency > prev_latency) ? (latency - prev_latency) : (prev_latency - latency);
        prev_latency = latency;

        // --- GERÇEK HOP HESAPLAMASI BURADA YAPILIYOR ---
        String networkTopology = mesh.subConnectionJson(true); 
        int trueHopCount = calculateTrueHopCount(networkTopology, from, 1);
        
        // Eğer cihaz ağaçta bulunamazsa veya topoloji henüz oturmadıysa varsayılan olarak 1 atıyoruz
        if (trueHopCount <= 0) trueHopCount = 1;

        Serial.printf("[ECHO] Paket: %u | Hedef: %s | Gecikme: %uus | Jitter: %uus | RTT: %uus | Hop: %d | RSSI: %d dBm\n", 
              id, getNameFromID(from), latency, jitter, rtt, trueHopCount, rssi);
    }
}

void setup() {
    Serial.begin(115200);
    mesh.setDebugMsgTypes(ERROR | STARTUP);
    mesh.init(MESH_PREFIX, MESH_PASSWORD, &userScheduler, MESH_PORT);
    mesh.onReceive(&receivedCallback);

    userScheduler.addTask(taskSendMessage);
    userScheduler.addTask(taskCalcThroughput);
    taskSendMessage.enable();
    taskCalcThroughput.enable();
}

void loop() {
    mesh.update();
}