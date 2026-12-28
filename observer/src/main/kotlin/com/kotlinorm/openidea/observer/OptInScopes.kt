// Copyright 2026 Kronos ORM contributors. Licensed under Apache-2.0.
package com.kotlinorm.openidea.observer

import org.jetbrains.kotlin.fir.FirSession
import org.jetbrains.kotlin.fir.declarations.FirDeclaration
import org.jetbrains.kotlin.fir.declarations.FirNamedFunction
import org.jetbrains.kotlin.fir.declarations.FirRegularClass
import org.jetbrains.kotlin.fir.declarations.toAnnotationClassIdSafe
import java.io.File

/**
 * Record the real enclosing declarations for a quick fix such as
 * `@OptIn(UnsafeProjectionOverride::class) fun duplicate() { ... }`.
 * Source ranges stay in UTF-16. Anonymous DSL callbacks have no declaration to annotate.
 */
internal class OptInScopes(private val session: FirSession) {
    private val rows = linkedSetOf<String>()

    /** Resolve existing @OptIn by class ID, including imports with an alias. */
    fun collect(declaration: FirDeclaration) {
        val source = declaration.source ?: return
        val name = when (declaration) {
            is FirNamedFunction -> declaration.name
            is FirRegularClass -> declaration.name
            else -> return
        }
        if (name.isSpecial || source.startOffset < 0 || source.endOffset <= source.startOffset) return
        val annotations = declaration.annotations.filter {
            it.toAnnotationClassIdSafe(session)?.asSingleFqName()?.asString() == "kotlin.OptIn"
        }
        if (annotations.size > 1) return
        val annotation = annotations.firstOrNull()?.source
        if (annotations.isNotEmpty() && annotation == null) return
        rows += listOf(
            source.startOffset, source.endOffset, if (declaration is FirNamedFunction) "function" else "class",
            name.asString().escaped(), annotation?.startOffset ?: -1, annotation?.endOffset ?: -1
        ).joinToString("\t")
    }

    /** Keep location data in the same private invocation directory as the diagnostic stream. */
    fun appendTo(output: File, path: String) {
        if (rows.isEmpty()) return
        output.appendText(buildString {
            for (row in rows) append(path.escaped()).append('\t').append(row).append('\n')
        }, Charsets.UTF_8)
    }
}
