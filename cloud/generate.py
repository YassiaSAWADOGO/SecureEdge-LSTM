# ==============================================================================
#  GENERATE_KEYS.py — Génération d'une paire de clés ECC (P-256) pour ECIES
#
#  À LANCER UNE SEULE FOIS pour créer :
#    - ecc_private.pem  (à GARDER SECRET - sert à déchiffrer)
#    - ecc_public.pem   (peut être partagé - sert à chiffrer)
#
#  Usage:
#    python generate_keys.py
# ==============================================================================
import os
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives import serialization

PRIV_KEY_PATH = "ecc_private.pem"
PUB_KEY_PATH  = "ecc_public.pem"

C_GREEN, C_YELLOW, C_RED, RESET = '\033[92m', '\033[93m', '\033[91m', '\033[0m'


def main():
    # Vérifie si les clés existent déjà
    if os.path.exists(PRIV_KEY_PATH) or os.path.exists(PUB_KEY_PATH):
        print(f"{C_YELLOW}[!] Des clés existent déjà ({PRIV_KEY_PATH} / {PUB_KEY_PATH}).{RESET}")
        confirm = input("    Veux-tu vraiment les écraser ? (oui/non) : ").strip().lower()
        if confirm not in ('oui', 'o', 'yes', 'y'):
            print(f"{C_YELLOW}Annulé. Aucune clé n'a été modifiée.{RESET}")
            return

    # 1. Génération de la clé privée ECC sur la courbe P-256 (NIST recommandée)
    private_key = ec.generate_private_key(ec.SECP256R1())

    # 2. Sérialisation de la clé privée au format PEM (non chiffrée pour ce TP)
    priv_pem = private_key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption()
    )

    # 3. Sérialisation de la clé publique au format PEM
    pub_pem = private_key.public_key().public_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PublicFormat.SubjectPublicKeyInfo
    )

    # 4. Sauvegarde
    with open(PRIV_KEY_PATH, 'wb') as f:
        f.write(priv_pem)
    os.chmod(PRIV_KEY_PATH, 0o600)  # Lecture/écriture pour l'utilisateur uniquement

    with open(PUB_KEY_PATH, 'wb') as f:
        f.write(pub_pem)

    print(f"{C_GREEN}=== Paire de clés ECC P-256 générée avec succès ==={RESET}")
    print(f"{C_GREEN}  Clé privée : {PRIV_KEY_PATH}  (chmod 600, NE PAS PARTAGER){RESET}")
    print(f"{C_GREEN}  Clé publique: {PUB_KEY_PATH}{RESET}")
    print(f"\n{C_YELLOW}Tu peux maintenant lancer master.py — il chiffrera avec ecc_public.pem{RESET}")


if __name__ == '__main__':
    main()
