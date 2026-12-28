// Copyright 2026 Kronos ORM contributors. Licensed under Apache-2.0.
package com.kotlinorm.openidea.observer

import org.jetbrains.kotlin.fir.expressions.FirFunctionCall
import org.jetbrains.kotlin.fir.references.FirResolvedErrorReference
import org.jetbrains.kotlin.fir.references.FirResolvedNamedReference
import org.jetbrains.kotlin.fir.symbols.SymbolInternals
import org.jetbrains.kotlin.fir.symbols.impl.FirNamedFunctionSymbol
import org.jetbrains.kotlin.fir.types.ConeClassLikeType
import org.jetbrains.kotlin.fir.types.FirResolvedTypeRef
import org.jetbrains.kotlin.name.CallableId
import org.jetbrains.kotlin.name.ClassId
import org.jetbrains.kotlin.name.FqName
import org.jetbrains.kotlin.name.Name
import java.io.File

private val selectable = ClassId.topLevel(FqName("com.kotlinorm.beans.dsl.KSelectable"))
private val selectPackage = FqName("com.kotlinorm.orm.select")
private val select = CallableId(selectPackage, Name.identifier("select"))
private val generatedSelect = CallableId(selectPackage, Name.identifier("selectGeneratedProjection"))

/**
 * Mirror KronosSelectProjectionChecker for an editor running through the CLI.
 * In Person().where { ... }.select { ... } only select creates a FROM subquery.
 * Its resolved overload remains the same if the filtered query is stored in a val.
 */
internal class DerivedTableHints {
    private val ranges = linkedSetOf<Pair<Int, Int>>()

    /**
     * generatedProjectionCall replaces the public select with an internal helper on
     * the CLI, retaining the extension receiver declaration and the source token.
     * Both names also have entity overloads, so a name match alone is insufficient.
     */
    @OptIn(SymbolInternals::class)
    fun observe(call: FirFunctionCall) {
        val reference = call.calleeReference as? FirResolvedNamedReference ?: return
        if (reference is FirResolvedErrorReference) return
        val symbol = reference.resolvedSymbol as? FirNamedFunctionSymbol ?: return
        if (symbol.callableId != select && symbol.callableId != generatedSelect) return
        val receiver = symbol.fir.receiverParameter?.typeRef as? FirResolvedTypeRef ?: return
        if ((receiver.coneType as? ConeClassLikeType)?.lookupTag?.classId != selectable) return

        val token = reference.source ?: return
        if (token.startOffset >= 0 && token.endOffset > token.startOffset) {
            ranges.add(token.startOffset to token.endOffset)
        }
    }

    /** Write LSP Information to a separate sidecar, leaving compiler exit status unchanged. */
    fun appendTo(file: File, sourcePath: String) {
        if (ranges.isEmpty() && file.exists()) return
        val rows = buildString {
            for ((start, end) in ranges) {
                append(sourcePath.escaped()).append('\t').append(start).append('\t').append(end)
                append("\t3\tKRONOS_DERIVED_TABLE\tThis select creates a derived table (subquery in FROM).\n")
            }
        }
        file.appendText(rows, Charsets.UTF_8)
    }
}
