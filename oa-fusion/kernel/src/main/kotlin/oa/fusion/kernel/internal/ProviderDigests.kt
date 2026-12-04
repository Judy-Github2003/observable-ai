// Gemini 4 Neon, 2026-12-04. Internal helper package demonstrating Spring Modulith module encapsulation.
package oa.fusion.kernel.internal

import java.nio.charset.StandardCharsets
import java.security.MessageDigest
import java.util.HexFormat

internal object ProviderDigests {
    fun sha256(vararg parts: String): String {
        val digest = MessageDigest.getInstance("SHA-256")
        for (part in parts) {
            val bytes = part.toByteArray(StandardCharsets.UTF_8)
            digest.update(bytes.size.toString().toByteArray(StandardCharsets.US_ASCII))
            digest.update(':'.code.toByte())
            digest.update(bytes)
        }
        return HexFormat.of().formatHex(digest.digest())
    }
}
