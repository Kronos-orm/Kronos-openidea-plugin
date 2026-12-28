// Copyright 2026 Kronos ORM contributors. Licensed under Apache-2.0.
package com.kotlinorm.openidea.observer

import java.io.File
import java.util.IdentityHashMap

/** Per-invocation snapshot index. A synthetic member anchor can belong to another source file. */
internal class ProjectionOutput(private val output: File) {
    private val diagnostics = System.getProperty("kronos.openidea.diagnostics")?.let(::File)?.also {
        require(it.isAbsolute && it != output) { "Diagnostics require a separate absolute output path" }
    }

    fun newHints(): DerivedTableHints? = diagnostics?.let { DerivedTableHints() }

    private val paths = IdentityHashMap<Any, String>()
    private val pending = mutableListOf<Row>()

    private data class Row(val file: String, val receiver: Receiver, val member: Member?)

    /**
     * Publish local data immediately, including incomplete files with diagnostics.
     * Defer foreign anchors until their syntax tree has a known snapshot path.
     * Offsets alone cannot identify a file, especially in edited multi-file projects.
     */
    @Synchronized
    fun record(
        file: String, trees: Set<Any>, receivers: Map<Receiver, List<Member>>,
        hints: DerivedTableHints?, scopes: OptInScopes
    ) {
        scopes.appendTo(output.resolveSibling("scopes.tsv"), file)
        if (diagnostics != null) hints?.appendTo(diagnostics, file)
        for (tree in trees) paths[tree] = file
        val rows = StringBuilder()
        for ((receiver, members) in receivers) {
            if (members.isEmpty()) rows.writeRow(Row(file, receiver, null))
            for (member in members) {
                val row = Row(file, receiver, member)
                val tree = member.source?.treeStructure
                if (tree != null && tree !in paths) pending.add(row) else rows.writeRow(row)
            }
        }
        // An empty file distinguishes an analysed snapshot without projections from an absent plugin.
        if (rows.isNotEmpty() || !output.exists()) output.appendText(rows.toString(), Charsets.UTF_8)
    }

    /** Binary or detached sources retain their type information without a guessed navigation target. */
    @Synchronized
    fun finish() {
        if (pending.isNotEmpty()) {
            output.appendText(buildString { for (row in pending) writeRow(row) }, Charsets.UTF_8)
            pending.clear()
        }
        paths.clear()
    }

    /** Preserve Kotlin's UTF-16 offsets, with exclusive ends, in the nine-column CLI protocol. */
    private fun StringBuilder.writeRow(row: Row) {
        val source = row.member?.source?.takeIf { it.startOffset >= 0 && it.endOffset > it.startOffset }
        val path = source?.let { paths[it.treeStructure] }
        val anchor = source?.takeIf { path != null }
        append(row.file.escaped()).append('\t')
        append(row.receiver.start).append('\t').append(row.receiver.end).append('\t')
        append(row.receiver.type.escaped()).append('\t')
        append(row.member?.name.orEmpty().escaped()).append('\t')
        append(row.member?.type.orEmpty().escaped()).append('\t')
        append(path.orEmpty().escaped()).append('\t')
        append(anchor?.startOffset ?: -1).append('\t').append(anchor?.endOffset ?: -1).append('\n')
    }
}

/** Encode both observer TSV streams identically, escaping backslashes first. */
internal fun String.escaped(): String = replace("\\", "\\\\")
    .replace("\t", "\\t").replace("\r", "\\r").replace("\n", "\\n")
