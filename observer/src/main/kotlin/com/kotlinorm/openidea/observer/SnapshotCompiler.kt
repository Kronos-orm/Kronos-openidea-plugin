// Copyright 2026 Kronos ORM contributors. Licensed under Apache-2.0.
package com.kotlinorm.openidea.observer

import org.jetbrains.kotlin.cli.common.messages.CompilerMessageSeverity
import org.jetbrains.kotlin.cli.common.messages.CompilerMessageSourceLocation
import org.jetbrains.kotlin.cli.common.messages.MessageCollector
import org.jetbrains.kotlin.cli.common.messages.MessageRenderer
import org.jetbrains.kotlin.cli.common.messages.PrintingMessageCollector
import org.jetbrains.kotlin.cli.jvm.K2JVMCompiler
import org.jetbrains.kotlin.config.Services
import java.io.File
import java.io.DataInputStream
import java.io.PrintStream
import kotlin.system.exitProcess

/** Run the real compiler with the same CLI arguments while retaining FIR diagnostic end positions. */
object SnapshotCompiler {
    /**
     * Reuse the loaded compiler classes for one editor session. Each request gets
     * a fresh compiler, plugin registrations, diagnostic sink and private files.
     * The launcher supplies paths and arguments over a private pipe, never LSP.
     */
    @JvmStatic
    fun main(args: Array<String>) {
        if (args.singleOrNull() != "--worker") exitProcess(compile(args))
        val input = DataInputStream(System.`in`.buffered())
        val replies = System.out
        while (true) {
            val size = try {
                input.readInt()
            } catch (_: java.io.EOFException) {
                return
            }
            require(size in 1..8388608)
            val bytes = ByteArray(size)
            input.readFully(bytes)
            val fields = bytes.toString(Charsets.UTF_8).split('\u0000')
            val directory = File(fields.first())
            require(directory.isAbsolute && directory.isDirectory)
            System.setProperty("kronos.openidea.output", File(directory, "observations.tsv").path)
            System.setProperty("kronos.openidea.diagnostics", File(directory, "diagnostics.tsv").path)
            System.setProperty("kronos.openidea.ranges", File(directory, "ranges.tsv").path)
            val status = PrintStream(File(directory, "compiler.log").outputStream(), true, "UTF-8").use { stream ->
                System.setOut(stream)
                System.setErr(stream)
                compile(fields.drop(1).toTypedArray())
            }
            replies.write(status)
            replies.flush()
        }
    }

    private fun compile(args: Array<String>): Int {
        val output = File(requireNotNull(System.getProperty("kronos.openidea.ranges")))
        require(output.isAbsolute && output.createNewFile()) { "Expected a fresh compiler range file" }
        val console = PrintingMessageCollector(System.err, MessageRenderer.PLAIN_FULL_PATHS, false)
        val compiler = K2JVMCompiler()
        val options = compiler.createArguments()
        compiler.parseArguments(args, options)
        return compiler.exec(SnapshotMessages(console, output), Services.EMPTY, options).code
    }
}

/**
 * Preserve the compiler's original start and exclusive end before the console drops the end.
 * A multiline call can span a receiver, filters and a terminal on entirely different lines.
 * Forward all messages so warnings, configuration failures and process status remain unchanged.
 */
private class SnapshotMessages(private val console: MessageCollector, private val output: File) :
    MessageCollector by console {

    @Synchronized
    override fun report(severity: CompilerMessageSeverity, message: String, location: CompilerMessageSourceLocation?) {
        console.report(severity, message, location)
        if (location == null || location.line <= 0 || location.column <= 0) return
        val level = when {
            severity.isError -> 1
            severity.isWarning -> 2
            severity == CompilerMessageSeverity.INFO -> 3
            else -> return
        }
        val row = listOf(
            location.path.escaped(), location.line, location.column, location.lineEnd, location.columnEnd,
            level, message.escaped()
        ).joinToString("\t", postfix = "\n")
        output.appendText(row, Charsets.UTF_8)
    }
}
