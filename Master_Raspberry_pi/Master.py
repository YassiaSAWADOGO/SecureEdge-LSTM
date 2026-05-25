from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
import os
import sys
import types
import importlib.util

# --- COMPATIBILITÉ PYTHON 3.13 (PATCH IMP.FIND_MODULE) ---
if 'imp' not in sys.modules:
    imp_mock = types.ModuleType('imp')
    imp_mock.new_module = lambda name: types.ModuleType(name)

    def dummy_find_module(name, path=None):
        spec = importlib.util.find_spec(name, path)
        if spec is None:
            raise ImportError(f"No module named '{name}'")
        return (None, None, None)

    imp_mock.find_module = dummy_find_module
    sys.modules['imp'] = imp_mock
# ----------------------------------------------------------

import struct
import csv
import json
import base64
import time
import smbus2 as smbus
import numpy as np
import pandas as pd
import tensorflow as tf
import joblib
import matplotlib.pyplot as plt
from RPLCD.i2c import CharLCD
import paho.mqtt.client as mqtt
import warnings
warnings.filterwarnings('ignore')

# --- CONFIGURATION MATÉRIELLE & IA ---
I2C_BUS       = 1
ADDR_ARDUINO  = 0x09
ADDR_LCD      = 0x27
MODEL_PATH    = "lstm.keras"
SCALER_PATH   = "scaler.pkl"
HISTORIC_FILE = "historic_data.csv"

# --- CONFIGURATION CLOUD MQTT ---
MQTT_BROKER    = "192.168.11.202"   # IP du broker sur le Cloud
MQTT_PORT      = 1883
MQTT_TOPIC_KEY = "tp23/keys/public"
MQTT_TOPIC_IN  = "tp23/encrypted"

# --- COMMANDES I2C ---
CMD_LIRE_CAPTEURS = 0x01
CMD_SLEEP_DEEP    = 0x02

# --- COULEURS LOGS ---
C_CYAN, C_GREEN, C_YELLOW, C_RED, RESET = '\033[96m', '\033[92m', '\033[93m', '\033[91m', '\033[0m'

bus, lcd, model, scaler = None, None, None, None
fig, ax, line_all       = None, None, None
mqtt_client             = None
x_data, y_data          = [], []

# Clé publique du Cloud (reçue via MQTT)
cloud_public_key = None


# --- CRYPTOGRAPHIE : CHIFFREMENT ECIES ---
def ecies_encrypt(data_dict):
    """Chiffre un dictionnaire avec la clé publique du Cloud (ECIES/AES-GCM)."""
    global cloud_public_key
    if cloud_public_key is None:
        print(f"{C_RED}[CRYPTO] Pas de clé publique. Impossible de chiffrer !{RESET}")
        return None

    # 1. Clés éphémères RPi
    ephemeral_private = ec.generate_private_key(ec.SECP256R1())
    eph_pub_pem = ephemeral_private.public_key().public_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PublicFormat.SubjectPublicKeyInfo
    ).decode('ascii')

    # 2. Secret partagé ECDH
    shared_secret = ephemeral_private.exchange(ec.ECDH(), cloud_public_key)

    # 3. Dérivation clé AES-256
    derived_key = HKDF(
        algorithm=hashes.SHA256(), length=32, salt=None, info=b'tp23-lstm-ecies'
    ).derive(shared_secret)

    # 4. Chiffrement AES-GCM
    aesgcm    = AESGCM(derived_key)
    nonce     = os.urandom(12)
    plaintext = json.dumps(
        data_dict,
        default=lambda o: float(o) if isinstance(o, (np.float32, np.float64)) else o
    ).encode('utf-8')
    ciphertext = aesgcm.encrypt(nonce, plaintext, associated_data=None)

    return {
        "eph_pub": eph_pub_pem,
        "nonce":   base64.b64encode(nonce).decode('utf-8'),
        "ct":      base64.b64encode(ciphertext).decode('utf-8'),
        "ts":      str(time.time())
    }


# --- MQTT CALLBACKS ---
def on_connect(client, userdata, flags, rc, properties=None):
    if rc == 0:
        print(f"{C_GREEN}[MQTT] Connecté au broker {MQTT_BROKER}. En attente de la clé publique...{RESET}")
        client.subscribe(MQTT_TOPIC_KEY)
    else:
        print(f"{C_RED}[MQTT] Échec de connexion (rc={rc}){RESET}")

def on_message(client, userdata, msg):
    global cloud_public_key
    if msg.topic == MQTT_TOPIC_KEY:
        payload = msg.payload
        
        if not payload:
            return
            
        try:
            # 1. Nettoyage de base
            clean_payload = payload.replace(b'\x00', b'').strip()
            
            # 2. Extraction manuelle du Base64 (on vire les "-----BEGIN..." et "-----END...")
            lines = clean_payload.split(b'\n')
            b64_data = b''.join([line.strip() for line in lines if b'-----' not in line])
            
            # 3. Décodage en bytes DER bruts
            import base64
            der_bytes = base64.b64decode(b64_data)
            
            # 4. Chargement direct avec la méthode DER (celle qui a réussi le test)
            cloud_public_key = serialization.load_der_public_key(der_bytes)
            print("[CRYPTO] Clé publique Cloud chargée avec succès (via extraction DER) !")
            
        except Exception as e:
            print(f"[CRYPTO] Erreur chargement clé : {e}")
            print(f"[DEBUG] Base64 extrait : {b64_data if 'b64_data' in locals() else 'Echec avant extraction'}")
# --- INITIALISATION ---
def setApp():
    global bus, lcd, model, scaler, fig, ax, line_all, mqtt_client
    print(f"{C_GREEN}=== INIT MASTER (RPi) ==={RESET}")

    bus = smbus.SMBus(I2C_BUS)
    lcd = CharLCD(i2c_expander='PCF8574', address=ADDR_LCD, port=1, cols=20, rows=4)
    lcd.clear()

    model  = tf.keras.models.load_model(MODEL_PATH)
    scaler = joblib.load(SCALER_PATH)

    with open(HISTORIC_FILE, mode='w', newline='') as file:
        csv.writer(file).writerow(["Temp", "Humidity"])

    try:
        mqtt_client = mqtt.Client(callback_api_version=mqtt.CallbackAPIVersion.VERSION2)
    except AttributeError:
        mqtt_client = mqtt.Client()

    mqtt_client.on_connect = on_connect
    mqtt_client.on_message = on_message

    try:
        mqtt_client.connect(MQTT_BROKER, MQTT_PORT, 60)
        mqtt_client.loop_start()
        print(f"{C_GREEN}[MQTT] Connexion lancée vers {MQTT_BROKER}:{MQTT_PORT}{RESET}")
    except Exception as e:
        print(f"{C_RED}[MQTT] Connexion impossible : {e}{RESET}")

    plt.ion()
    fig, ax = plt.subplots(figsize=(10, 5))
    ax.set_title("Nœud IoT : Capteur DHT11 vs Prédictions IA (LSTM)")
    ax.set_xlabel("Itérations")
    ax.set_ylabel("Température (°C)")
    ax.grid(True)
    line_all, = ax.plot([], [], color='gray', linestyle='-', linewidth=1, zorder=1)
    ax.scatter([], [], color='blue',   s=60,             label='Capteur Actif')
    ax.scatter([], [], color='orange', marker='X', s=80, label='Capteur Endormi (IA)')
    ax.legend(loc="upper left")
    plt.show(block=False)
    plt.pause(0.1)


# --- LECTURE CAPTEURS ---
def collect_data_real():
    try:
        bus.write_byte(ADDR_ARDUINO, CMD_LIRE_CAPTEURS)
        time.sleep(0.1)
        data    = bus.read_i2c_block_data(ADDR_ARDUINO, 0, 8)
        payload = struct.unpack('<bBhBBH', bytes(data))
        return payload[0], payload[1], payload[2], payload[5]  # temp, hum, lum, mq2
    except Exception as e:
        print(f"Erreur I2C: {e}")
        return None, None, None, None

def sleep_slave():
    try:
        bus.write_byte(ADDR_ARDUINO, CMD_SLEEP_DEEP)
    except:
        pass


# --- ENVOI CHIFFRÉ ---
def encrypt_and_send(payload_dict):
    """Chiffre en ECIES et publie sur le topic chiffré."""
    if mqtt_client and mqtt_client.is_connected() and cloud_public_key:
        encrypted_packet = ecies_encrypt(payload_dict)
        if encrypted_packet:
            mqtt_client.publish(MQTT_TOPIC_IN, json.dumps(encrypted_packet))
    else:
        print(f"{C_YELLOW}[MQTT/CRYPTO] Envoi impossible (connexion ou clé manquante){RESET}")


# --- GRAPHIQUE ---
def update_graph(iteration, temp, is_pred):
    global x_data, y_data
    x_data.append(iteration)
    y_data.append(temp)
    line_all.set_data(x_data, y_data)
    ax.scatter(iteration, temp,
               color='orange' if is_pred else 'blue',
               marker='X' if is_pred else 'o',
               s=80 if is_pred else 60,
               zorder=3 if is_pred else 2)
    ax.relim()
    ax.autoscale_view()
    fig.canvas.draw()
    fig.canvas.flush_events()


# --- BOUCLE PRINCIPALE ---
def loopApp():
    iteration_globale = 0

    while True:
        # ---- PHASE COLLECTE : 10 mesures réelles ----
        print(f"\n{C_CYAN}>>> RÉVEIL CAPTEUR : COLLECTE DES 10 ÉCHANTILLONS <<<{RESET}")

        for n in range(1, 11):
            iteration_globale += 1
            temp, hum, lum, mq2_val = collect_data_real()

            if temp is not None:
                print(f"[{iteration_globale}] PHYSIQUE -> Temp: {temp}°C | Hum: {hum}% | Lum: {lum} | MQ2: {mq2_val}")
                encrypt_and_send({"mode": "PHYSIQUE", "temp": temp, "hum": hum, "lum": lum, "mq2": mq2_val})
                pd.DataFrame([[temp, hum]]).to_csv(HISTORIC_FILE, mode='a', header=False, index=False)
                update_graph(iteration_globale, temp, False)
                lcd.clear()
                lcd.write_string(f"Physique {n}/10\r\nT:{temp}C  H:{hum}%")

            time.sleep(2)

        # ---- PHASE VEILLE ARDUINO ----
        print(f"\n{C_YELLOW}>>> ENVOI COMMANDE SLEEP_MODE À L'ARDUINO <<<{RESET}")
        sleep_slave()

        # ---- PHASE PRÉDICTION IA : 5 prédictions ----
        print(f"{C_YELLOW}>>> CAPTEUR ENDORMI : PRÉDICTIONS EDGE AI <<<{RESET}")

        for i in range(1, 6):
            iteration_globale += 1

            df_hist  = pd.read_csv(HISTORIC_FILE, names=['Temp', 'Humidity'])
            last_10  = df_hist.iloc[-10:].values
            scaled   = scaler.transform(last_10)
            tensor   = np.reshape(scaled, (1, 10, 2))

            pred_scaled = model.predict(tensor, verbose=0)
            pred_real   = scaler.inverse_transform(pred_scaled)
            pred_temp   = round(float(pred_real[0][0]), 1)
            pred_hum    = round(float(pred_real[0][1]), 1)

            print(f"[{iteration_globale}] IA PREDICT -> Temp: {pred_temp}°C | Hum: {pred_hum}%")
            encrypt_and_send({"mode": "IA_PREDICT", "temp_pred": pred_temp, "hum_pred": pred_hum})
            pd.DataFrame([[pred_temp, pred_hum]]).to_csv(HISTORIC_FILE, mode='a', header=False, index=False)
            update_graph(iteration_globale, pred_temp, True)
            lcd.clear()
            lcd.write_string(f"IA Predict {i}/5\r\nT:{pred_temp}C H:{pred_hum}%")

            time.sleep(2)


def destroyApp():
    print(f"\n{C_RED}=== ARRÊT ==={RESET}")
    lcd.clear()
    lcd.write_string("Systeme Hors Ligne")
    if mqtt_client:
        mqtt_client.loop_stop()
        mqtt_client.disconnect()
    plt.ioff()
    plt.show()


if __name__ == '__main__':
    try:
        setApp()
        loopApp()
    except KeyboardInterrupt:
        destroyApp()
