import os
import json
import base64
import paho.mqtt.client as mqtt
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

# --- CONFIGURATION ---
# Les fichiers seront créés dans le MÊME dossier que ce script
PRIV_KEY_PATH = "ecc_private.pem"
PUB_KEY_PATH  = "ecc_public.pem"
DECRYPTED_LOG = "data_decrypted.jsonl"

MQTT_BROKER_IP = "192.168.11.202" # L'IP de Mosquitto sur le Cloud
MQTT_TOPIC_KEY = "tp23/keys/public"
MQTT_TOPIC_IN  = "tp23/encrypted"
MQTT_TOPIC_OUT = "tp23/decrypted"

# Couleurs pour le terminal Cloud
C_BLUE  = '\033[94m'
C_RED   = '\033[91m'
C_GREEN = '\033[92m'
C_CYAN  = '\033[96m'
C_RESET = '\033[0m'

# --- 1. GESTION DES CLÉS ---
def ensure_keys_exist():
    if not os.path.exists(PRIV_KEY_PATH) or not os.path.exists(PUB_KEY_PATH):
        print(f"{C_GREEN}[*] Génération des clés ECC P-256 sur le Cloud...{C_RESET}")
        private_key = ec.generate_private_key(ec.SECP256R1())
        with open(PRIV_KEY_PATH, 'wb') as f:
            f.write(private_key.private_bytes(
                encoding=serialization.Encoding.PEM,
                format=serialization.PrivateFormat.PKCS8,
                encryption_algorithm=serialization.NoEncryption()
            ))
        with open(PUB_KEY_PATH, 'wb') as f:
            f.write(private_key.public_key().public_bytes(
                encoding=serialization.Encoding.PEM,
                format=serialization.PublicFormat.SubjectPublicKeyInfo
            ))
    print(f"{C_GREEN}[OK] Clés ECC prêtes. Prêt à déchiffrer.{C_RESET}")

ensure_keys_exist()

with open(PRIV_KEY_PATH, 'rb') as f:
    priv_key = serialization.load_pem_private_key(f.read(), password=None)
with open(PUB_KEY_PATH, 'rb') as f:
    pub_key_pem = f.read()

# --- 2. DÉCHIFFREMENT ---
def ecies_decrypt(encrypted_obj):
    ephemeral_pub = serialization.load_pem_public_key(encrypted_obj['eph_pub'].encode('ascii'))
    shared_secret = priv_key.exchange(ec.ECDH(), ephemeral_pub)
    derived_key = HKDF(algorithm=hashes.SHA256(), length=32, salt=None, info=b'tp23-lstm-ecies').derive(shared_secret)
    aesgcm = AESGCM(derived_key)
    nonce = base64.b64decode(encrypted_obj['nonce'])
    ciphertext = base64.b64decode(encrypted_obj['ct'])
    return json.loads(aesgcm.decrypt(nonce, ciphertext, associated_data=None).decode('utf-8'))

# --- 3. MQTT & AFFICHAGE ---
def on_connect(client, userdata, flags, rc, properties=None):
    if rc == 0:
        # On donne la clé publique à la Raspberry Pi
        client.publish(MQTT_TOPIC_KEY, pub_key_pem, retain=True)
        print(f"{C_CYAN}[*] Clé publique provisionnée sur '{MQTT_TOPIC_KEY}'.{C_RESET}")
        
        client.subscribe(MQTT_TOPIC_IN)
        print(f"{C_CYAN}[*] En écoute des données chiffrées sur '{MQTT_TOPIC_IN}'...{C_RESET}")

def on_message(client, userdata, msg):
    if msg.topic == MQTT_TOPIC_IN:
        try:
            # 1. Déchiffrement
            encrypted_obj = json.loads(msg.payload.decode('utf-8'))
            record = ecies_decrypt(encrypted_obj)
            record['_ts'] = encrypted_obj.get('ts', '')
            
            # 2. Sauvegarde dans le fichier JSON (Même dossier)
            with open(DECRYPTED_LOG, 'a') as f:
                f.write(json.dumps(record) + '\n')
            
            # --- CORRECTION ET ADAPTATION POUR NODE-RED ---
            mode = record.get('mode', '?')
            if mode == 'PHYSIQUE':
                record['type'] = 'reel'
                record['temperature'] = record.get('temp')
                record['humidite'] = record.get('hum')
                record['luminosite'] = record.get('lum')  # Lie l'I2C à la gauge Node-RED
            elif mode == 'IA_PREDICT':
                record['type'] = 'prediction'
                record['temperature'] = record.get('temp_pred')
                record['humidite'] = record.get('hum_pred')
            # -----------------------------------------------
            
            # 3. Envoi à Node-RED via MQTT (Payload standardisé)
            client.publish(MQTT_TOPIC_OUT, json.dumps(record))
            
            # 4. Affichage Console Cloud (Bleu ou Rouge)
            if mode == 'PHYSIQUE':
                print(f"{C_BLUE}[CAPTEUR RÉEL] T: {record.get('temp')}°C | H: {record.get('hum')}% | Lum: {record.get('lum')}{C_RESET}")
            elif mode == 'IA_PREDICT':
                print(f"{C_RED}[PRÉDICTION IA] T: {record.get('temp_pred')}°C | H: {record.get('hum_pred')}%{C_RESET}")
            
        except Exception as e:
            print(f"{C_RED}[Erreur] {e}{C_RESET}")

try:
    client = mqtt.Client(callback_api_version=mqtt.CallbackAPIVersion.VERSION2)
except AttributeError:
    client = mqtt.Client()

client.on_connect = on_connect
client.on_message = on_message
client.connect(MQTT_BROKER_IP, 1883, 60)

if __name__ == '__main__':
    print(f"{C_GREEN}=== DÉMARRAGE CLOUD MANAGER ==={C_RESET}")
    client.loop_forever()
