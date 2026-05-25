// ============================================================
//   SLAVE 1 — Arduino Uno (Adapté pour Duty Cycling LSTM)
//   Adresse I2C : 0x09
// ============================================================
#include <Wire.h>
#include <DHT.h>
#include <avr/sleep.h>
#include <avr/power.h>

// ── Pins & I2C ───────────────────────────────────────────────
#define DHT_PIN       7
#define LED_JAUNE     8
#define LED_VERTE     9
#define LED_ROUGE    10
#define PHOTO_PIN    A0
#define MQ2_PIN      A1 // <-- Nouveau : Capteur MQ2 sur la broche A1

#define I2C_SLAVE_ADDR    0x09
#define CMD_LIRE_CAPTEURS 0x01
#define CMD_SLEEP_DEEP    0x02 // Nouvelle commande pour la Phase 3

#define DHT_TYPE DHT11
DHT dht(DHT_PIN, DHT_TYPE);

#define SEUIL_SOMBRE 300
#define SEUIL_MOYEN  650

// ── Paquet I2C (Passé de 6 à 8 octets suite à l'ajout du MQ2) ──
struct __attribute__((packed)) Packet {
  int8_t  temperature;
  uint8_t humidite;
  int16_t lumiere;
  uint8_t led_active;
  uint8_t dht_ok;
  int16_t gaz_mq2;     // <-- Nouveau : Stocke la valeur brute (0-1023) du MQ2
};

volatile Packet packet;
volatile bool   doLecture = false;
volatile bool   doDeepSleep = false;

// ════════════════════════════════════════════════════════════
//  LEDS & CAPTEURS
// ════════════════════════════════════════════════════════════
void eteindreLeds() {
  digitalWrite(LED_ROUGE, LOW);
  digitalWrite(LED_JAUNE, LOW);
  digitalWrite(LED_VERTE, LOW);
}

void mettreAJourLeds(int16_t lum) {
  eteindreLeds();
  if (lum < SEUIL_SOMBRE) { digitalWrite(LED_ROUGE, HIGH); packet.led_active = 0; }
  else if (lum < SEUIL_MOYEN) { digitalWrite(LED_JAUNE, HIGH); packet.led_active = 1; }
  else { digitalWrite(LED_VERTE, HIGH); packet.led_active = 2; }
}

void lireCapteurs() {
  float temp = dht.readTemperature();
  float humi = dht.readHumidity();

  if (isnan(temp) || isnan(humi)) {
    packet.dht_ok = 0; packet.temperature = 0; packet.humidite = 0;
  } else {
    packet.dht_ok = 1;
    packet.temperature = (int8_t)constrain((int)temp, -128, 127);
    packet.humidite    = (uint8_t)constrain((int)humi, 0, 100);
  }
  packet.lumiere = (int16_t)analogRead(PHOTO_PIN);
  
  // <-- Nouveau : Lecture analogique du MQ-2
  packet.gaz_mq2 = (int16_t)analogRead(MQ2_PIN); 
  
  mettreAJourLeds(packet.lumiere);
}

// ════════════════════════════════════════════════════════════
//  MODES DE SOMMEIL
// ════════════════════════════════════════════════════════════
void entrerEnIDLE() {
  set_sleep_mode(SLEEP_MODE_IDLE); // Maintient l'I2C actif pour recevoir 0x01
  sleep_enable();
  sleep_cpu();
  sleep_disable();
}

void entrerEnDeepSleep() {
  Serial.println(F("[SLEEP] Entrée en veille profonde..."));
  Serial.flush();
  eteindreLeds(); // Economie d'énergie
  
  // Désactive l'ADC
  ADCSRA &= ~(1 << ADEN);
  
  set_sleep_mode(SLEEP_MODE_PWR_DOWN); // Extinction maximale
  sleep_enable();
  sleep_cpu(); // L'Arduino dort ici. Le module matériel TWI (I2C) le réveillera.
  sleep_disable();
  
  // Réactive l'ADC au réveil
  ADCSRA |= (1 << ADEN);
  Serial.println(F("[SLEEP] Réveil !"));
}

// ════════════════════════════════════════════════════════════
//  CALLBACKS I2C
// ════════════════════════════════════════════════════════════
void onReceive(int nbytes) {
  if (nbytes > 0) {
    uint8_t cmd = Wire.read();
    if (cmd == CMD_LIRE_CAPTEURS) {
      doLecture = true;
    } else if (cmd == CMD_SLEEP_DEEP) {
      doDeepSleep = true;
    }
  }
  while (Wire.available()) Wire.read();
}

void onRequest() {
  Wire.write((const uint8_t*)&packet, sizeof(packet));
}

// ════════════════════════════════════════════════════════════
//  SETUP & LOOP
// ════════════════════════════════════════════════════════════
void setup() {
  Serial.begin(9600);
  pinMode(LED_ROUGE, OUTPUT); pinMode(LED_JAUNE, OUTPUT); pinMode(LED_VERTE, OUTPUT);
  
  // Note: La broche A1 se configure automatiquement en entrée lors d'un analogRead(),
  // mais expliciter l'état de la broche reste une bonne pratique.
  pinMode(MQ2_PIN, INPUT); 
  
  dht.begin(); delay(1000);
  
  Wire.begin(I2C_SLAVE_ADDR);
  Wire.onReceive(onReceive);
  Wire.onRequest(onRequest);
  memset((void*)&packet, 0, sizeof(packet));
}

void loop() {
  if (doLecture) {
    doLecture = false;
    lireCapteurs();
  }
  
  if (doDeepSleep) {
    doDeepSleep = false;
    entrerEnDeepSleep();
  } else {
    entrerEnIDLE();
  }
}
