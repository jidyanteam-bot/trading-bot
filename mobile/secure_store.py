"""Encrypted storage for the Binance API key.

Android: AES-256-GCM with a key generated inside the Android Keystore (the key material never
leaves secure hardware; the file alone is useless). If the Keystore is unavailable nothing is saved.
Desktop (development only): a file readable by the current user only.
"""
import base64
import json
import os

ALIAS = "trade_falcons_binance"
FILE = "binance_key.bin"
IS_ANDROID = "ANDROID_ARGUMENT" in os.environ


def _android_key():
    from jnius import autoclass
    KeyStore = autoclass("java.security.KeyStore")
    ks = KeyStore.getInstance("AndroidKeyStore")
    ks.load(None)
    if not ks.containsAlias(ALIAS):
        KeyGenerator = autoclass("javax.crypto.KeyGenerator")
        Builder = autoclass("android.security.keystore.KeyGenParameterSpec$Builder")
        Props = autoclass("android.security.keystore.KeyProperties")
        spec = (Builder(ALIAS, Props.PURPOSE_ENCRYPT | Props.PURPOSE_DECRYPT)
                .setBlockModes([Props.BLOCK_MODE_GCM])
                .setEncryptionPaddings([Props.ENCRYPTION_PADDING_NONE])
                .setKeySize(256).build())
        gen = KeyGenerator.getInstance("AES", "AndroidKeyStore")
        gen.init(spec)
        gen.generateKey()
    return ks.getKey(ALIAS, None)


def _encrypt(data: bytes) -> dict:
    from jnius import autoclass
    Cipher = autoclass("javax.crypto.Cipher")
    c = Cipher.getInstance("AES/GCM/NoPadding")
    c.init(Cipher.ENCRYPT_MODE, _android_key())
    ct = bytes(bytearray(b & 0xFF for b in c.doFinal(bytearray(data))))
    iv = bytes(bytearray(b & 0xFF for b in c.getIV()))
    return {"iv": base64.b64encode(iv).decode(), "ct": base64.b64encode(ct).decode()}


def _decrypt(blob: dict) -> bytes:
    from jnius import autoclass
    Cipher = autoclass("javax.crypto.Cipher")
    Spec = autoclass("javax.crypto.spec.GCMParameterSpec")
    c = Cipher.getInstance("AES/GCM/NoPadding")
    c.init(Cipher.DECRYPT_MODE, _android_key(), Spec(128, bytearray(base64.b64decode(blob["iv"]))))
    return bytes(bytearray(b & 0xFF for b in c.doFinal(bytearray(base64.b64decode(blob["ct"])))))


def save(data_dir: str, creds: dict) -> None:
    raw = json.dumps(creds).encode()
    path = os.path.join(data_dir, FILE)
    blob = {"v": 1, **_encrypt(raw)} if IS_ANDROID else {"v": 0, "plain": raw.decode()}
    tmp = path + ".tmp"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        json.dump(blob, f)
    os.replace(tmp, path)


def load(data_dir: str):
    path = os.path.join(data_dir, FILE)
    try:
        with open(path) as f:
            blob = json.load(f)
        raw = _decrypt(blob) if blob.get("v") == 1 else blob["plain"].encode()
        return json.loads(raw)
    except Exception:
        return None


def clear(data_dir: str) -> None:
    try:
        os.remove(os.path.join(data_dir, FILE))
    except OSError:
        pass
    if IS_ANDROID:
        try:
            from jnius import autoclass
            ks = autoclass("java.security.KeyStore").getInstance("AndroidKeyStore")
            ks.load(None)
            if ks.containsAlias(ALIAS):
                ks.deleteEntry(ALIAS)
        except Exception:
            pass
