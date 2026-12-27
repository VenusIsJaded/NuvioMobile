package com.nuvio.app.core.ui

import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.remember
import java.util.concurrent.ConcurrentHashMap
import org.jetbrains.compose.resources.ExperimentalResourceApi
import org.jetbrains.compose.resources.LocalResourceReader
import org.jetbrains.compose.resources.ResourceReader

/**
 * Strings are packaged as small compressed files (see splitStringResources). This keeps each
 * file in memory after its first use, so it is inflated once rather than once per string.
 * All the files of one language together are a few hundred KB.
 */
@OptIn(ExperimentalResourceApi::class)
@Composable
fun CachedStringResources(content: @Composable () -> Unit) {
    val base = LocalResourceReader.current
    val reader = remember(base) { StringFileCachingReader(base) }
    CompositionLocalProvider(LocalResourceReader provides reader) {
        content()
    }
}

@OptIn(ExperimentalResourceApi::class)
private class StringFileCachingReader(private val base: ResourceReader) : ResourceReader by base {
    private val files = ConcurrentHashMap<String, ByteArray>()

    override suspend fun readPart(path: String, offset: Long, size: Long): ByteArray {
        if (!path.endsWith(".cvr")) return base.readPart(path, offset, size)
        val file = files[path] ?: base.read(path).also { files[path] = it }
        return file.copyOfRange(offset.toInt(), (offset + size).toInt())
    }
}
