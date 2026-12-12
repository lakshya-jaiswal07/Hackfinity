package com.crisisnet.app.security

import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyProperties
import com.crisisnet.app.model.MeshMessage
import java.security.KeyPair
import java.security.KeyPairGenerator
import java.security.KeyStore
import java.security.spec.ECGenParameterSpec

/**
 * This phone's signing key. It is created once inside the Android Keystore and the
 * private half never leaves it. Every SOS this phone creates is signed, so the
 * control room can tell that nobody changed it on the way.
 */
class DeviceKeys {
    private val alias = "crisisnet-device-key"

    @Synchronized
    private fun keyPair(): KeyPair {
        val ks = KeyStore.getInstance("AndroidKeyStore").apply { load(null) }
        (ks.getEntry(alias, null) as? KeyStore.PrivateKeyEntry)?.let {
            return KeyPair(it.certificate.publicKey, it.privateKey)
        }
        val gen = KeyPairGenerator.getInstance(KeyProperties.KEY_ALGORITHM_EC, "AndroidKeyStore")
        gen.initialize(
            KeyGenParameterSpec.Builder(alias, KeyProperties.PURPOSE_SIGN)
                .setAlgorithmParameterSpec(ECGenParameterSpec("secp256r1"))
                .setDigests(KeyProperties.DIGEST_SHA256)
                .build()
        )
        return gen.generateKeyPair()
    }

    fun sign(m: MeshMessage): MeshMessage {
        val kp = keyPair()
        return m.copy(
            publicKey = Ecdsa.publicKeyBase64(kp.public),
            signature = Ecdsa.sign(kp.private, Canonical.bytes(Canonical.messageFields(m))),
        )
    }
}
