#include "espnow.h"
#include <Arduino.h>
#include <WiFi.h>
#include <esp_now.h>
#include <esp_wifi.h>
#include <freertos/FreeRTOS.h>
#include <freertos/queue.h>
#include <cstring>
#include <atomic>
namespace {
struct Packet { uint16_t length; uint8_t bytes[250]; };
QueueHandle_t packets=nullptr;
uint8_t peer_mac[6]{};
uint8_t local_id=1, remote_id=2;
std::atomic<bool> ready{false};
std::atomic<uint32_t> queued{0},delivered{0},undelivered{0},received{0},accepted{0},decoded{0};
void sent(const esp_now_send_info_t*,esp_now_send_status_t status) {
    if(status==ESP_NOW_SEND_SUCCESS) ++delivered; else ++undelivered;
}
void receive(const esp_now_recv_info_t* info,const uint8_t* data,int length) {
    ++received;
    if(!ready || !packets || !info || !info->src_addr || !info->des_addr || !data ||
       length<16 || length>250 || std::memcmp(info->src_addr,peer_mac,6) ||
       (info->des_addr[0]&1)) return;
    Packet packet{};packet.length=static_cast<uint16_t>(length);
    std::memcpy(packet.bytes,data,packet.length);
    if(xQueueSend(packets,&packet,0)==pdTRUE) ++accepted;
}
bool nonzero(const uint8_t* data,size_t size) {
    for(size_t i=0;i<size;++i) if(data[i]) return true;
    return false;
}
}
bool espnow_init(const RadioConfig& c) {
    if(!((c.local_id==1 && c.remote_id==2) || (c.local_id==2 && c.remote_id==1))) return false;
    local_id=c.local_id;remote_id=c.remote_id;
    if(!c.enabled || !c.contract_approved || c.channel<1 || c.channel>11 ||
       (c.peer[0]&1) || !nonzero(c.peer,6) || !nonzero(c.pmk,16) || !nonzero(c.lmk,16)) return false;
    std::memcpy(peer_mac,c.peer,6);
    WiFi.persistent(false);WiFi.setAutoReconnect(false);
    if(!WiFi.mode(WIFI_STA)) return false;
    WiFi.disconnect(false,false);
    if(esp_wifi_set_channel(c.channel,WIFI_SECOND_CHAN_NONE)!=ESP_OK) return false;
    if(esp_wifi_set_ps(WIFI_PS_NONE)!=ESP_OK) return false;
    packets=xQueueCreate(8,sizeof(Packet));if(!packets) return false;
    if(esp_now_init()!=ESP_OK) return false;
    if(esp_now_set_pmk(c.pmk)!=ESP_OK) return false;
    esp_now_peer_info_t peer{};
    std::memcpy(peer.peer_addr,c.peer,6);peer.channel=c.channel;peer.ifidx=WIFI_IF_STA;
    peer.encrypt=true;std::memcpy(peer.lmk,c.lmk,16);
    if(esp_now_add_peer(&peer)!=ESP_OK) return false;
    if(esp_now_register_recv_cb(receive)!=ESP_OK) return false;
    if(esp_now_register_send_cb(sent)!=ESP_OK) return false;
    ready=true;return true;
}
bool espnow_send(const central::Message& m) {
    if(!ready || m.source!=local_id || m.target!=remote_id ||
       (local_id==1 && m.type!="COMMAND") ||
       (local_id==2 && m.type!="ACK" && m.type!="STATUS" && m.type!="COMMAND_RESULT" && m.type!="DOOR_EVENT" && m.type!="ERROR")) return false;
    std::vector<uint8_t> wire;
    if(!central::encode_radio(m,wire)) return false;
    const bool ok=esp_now_send(peer_mac,wire.data(),wire.size())==ESP_OK;
    if(ok) ++queued;
    return ok;
    // ESP_OK only means queued for send. Core still waits for ACK/result/status.
}
std::vector<central::Message> espnow_poll() {
    std::vector<central::Message> result;
    if(!ready) return result;
    Packet packet{};
    for(unsigned i=0;i<8 && xQueueReceive(packets,&packet,0)==pdTRUE;++i) {
        central::Message m;
        if(central::decode_radio(packet.bytes,packet.length,m)) { ++decoded; result.push_back(m); }
    }
    return result;
}
RadioStats espnow_stats() {
    return {queued.load(),delivered.load(),undelivered.load(),received.load(),accepted.load(),decoded.load()};
}
