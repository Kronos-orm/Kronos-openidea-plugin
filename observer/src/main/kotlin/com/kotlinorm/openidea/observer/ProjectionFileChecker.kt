// Copyright 2026 Kronos ORM contributors. Licensed under Apache-2.0.
package com.kotlinorm.openidea.observer

import org.jetbrains.kotlin.KtSourceElement
import org.jetbrains.kotlin.com.intellij.lang.LighterASTNode
import org.jetbrains.kotlin.com.intellij.openapi.util.Ref
import org.jetbrains.kotlin.fir.declarations.FirProperty
import org.jetbrains.kotlin.fir.types.ConeKotlinType
import org.jetbrains.kotlin.lexer.KtTokens
import org.jetbrains.kotlin.descriptors.Visibilities
import org.jetbrains.kotlin.diagnostics.DiagnosticReporter
import org.jetbrains.kotlin.fir.FirElement
import org.jetbrains.kotlin.fir.FirSession
import org.jetbrains.kotlin.fir.analysis.checkers.MppCheckerKind
import org.jetbrains.kotlin.fir.analysis.checkers.context.CheckerContext
import org.jetbrains.kotlin.fir.analysis.checkers.declaration.FirDeclarationChecker
import org.jetbrains.kotlin.fir.declarations.FirAnonymousFunction
import org.jetbrains.kotlin.fir.declarations.FirDeclaration
import org.jetbrains.kotlin.fir.declarations.FirFile
import org.jetbrains.kotlin.fir.declarations.FirResolvePhase
import org.jetbrains.kotlin.fir.declarations.processAllDeclarations
import org.jetbrains.kotlin.fir.expressions.FirBlock
import org.jetbrains.kotlin.fir.expressions.FirExpression
import org.jetbrains.kotlin.fir.expressions.FirFunctionCall
import org.jetbrains.kotlin.fir.expressions.FirQualifiedAccessExpression
import org.jetbrains.kotlin.fir.expressions.UnresolvedExpressionTypeAccess
import org.jetbrains.kotlin.fir.resolve.toClassSymbol
import org.jetbrains.kotlin.fir.symbols.SymbolInternals
import org.jetbrains.kotlin.fir.symbols.impl.FirClassSymbol
import org.jetbrains.kotlin.fir.symbols.impl.FirPropertySymbol
import org.jetbrains.kotlin.fir.types.FirResolvedTypeRef
import org.jetbrains.kotlin.fir.types.classId
import org.jetbrains.kotlin.fir.types.renderReadable
import org.jetbrains.kotlin.fir.visitors.FirDefaultVisitorVoid
import java.io.File
import java.util.IdentityHashMap

/** Read a resolved file even when the selector after a valid receiver is unresolved. */
internal class ProjectionFileChecker(private val output: ProjectionOutput) :
    FirDeclarationChecker<FirFile>(MppCheckerKind.Common) {
    context(context: CheckerContext, reporter: DiagnosticReporter)
    override fun check(declaration: FirFile) {
        val path = declaration.sourceFile?.path ?: return
        val hints = output.newHints()
        val visitor = ReceiverVisitor(context.session, hints)
        declaration.accept(visitor)
        output.record(File(path).absolutePath, visitor.trees.keys, visitor.resolvedReceivers(), hints, visitor.optInScopes)
    }
}

internal data class Receiver(val start: Int, val end: Int, val type: String)
internal data class Member(val name: String, val type: String, val source: KtSourceElement?)

/**
 * For `row.__kronos_caret__`, the selector can be an error reference. The inner
 * access to row still resolves, just as in a complete `row.uid` or standalone row.
 * Capture it independently of the selector and use each generated class's own scope.
 */
private class ReceiverVisitor(
    private val session: FirSession,
    private val hints: DerivedTableHints?
) : FirDefaultVisitorVoid() {
    val optInScopes = OptInScopes(session)
    val trees = IdentityHashMap<Any, Boolean>()
    private val receivers = linkedMapOf<Receiver, FirClassSymbol<*>>()
    private val types = ProjectionTypes(session)
    private val scopes = mutableMapOf<FirClassSymbol<*>, List<Member>>()

    override fun visitElement(element: FirElement) {
        // The light parser can give a nested lambda a distinct syntax tree.
        element.source?.let { trees[it.treeStructure] = true }
        if (element is FirFunctionCall) {
            hints?.observe(element)
            types.collect(element)
        }
        if (element is FirDeclaration) optInScopes.collect(element)
        if (element is FirProperty) observeDeclaration(element)
        if (element is FirQualifiedAccessExpression) observe(element)
        element.acceptChildren(this)
    }

    override fun visitAnonymousFunction(anonymousFunction: FirAnonymousFunction) {
        val sourceBody = OriginalCallback.body(anonymousFunction)
        if (sourceBody != null && sourceBody !== anonymousFunction.body) {
            sourceBody.accept(this)
        } else {
            anonymousFunction.acceptChildren(this)
        }
    }

    /** Reject unrelated, unresolved and source-less synthetic accesses before consulting member scopes. */
    @OptIn(UnresolvedExpressionTypeAccess::class)
    private fun observe(expression: FirExpression) {
        val source = expression.source ?: return
        record(expression.coneTypeOrNull ?: return, source.startOffset, source.endOffset)
    }

    /**
     * In `val row = query.first()`, FIR describes the declaration and each use
     * separately. Bind only the identifier token to the resolved property type.
     * Looking at direct children avoids accidentally binding a receiver, name
     * inside a comment, or the initializer. The light tree may be lambda-local.
     */
    private fun observeDeclaration(property: FirProperty) {
        val type = (property.returnTypeRef as? FirResolvedTypeRef)?.coneType ?: return
        if (type.classId?.packageFqName?.asString() != "com.kotlinorm.generated.projection") return
        val source = property.source ?: return
        val node = source.lighterASTNode
        val tree = source.treeStructure
        val children = Ref<Array<LighterASTNode>>()
        val count = tree.getChildren(node, children)
        val nodes = children.get() ?: return
        try {
            val token = (0 until count).map { nodes[it] }.lastOrNull { it.tokenType == KtTokens.IDENTIFIER }
                ?: return
            val base = source.startOffset - node.startOffset
            record(type, base + token.startOffset, base + token.endOffset)
        } finally {
            tree.disposeChildren(nodes, count)
        }
    }

    /** Resolve the same projection class for its declaration, references and member lookup. */
    private fun record(type: ConeKotlinType, start: Int, end: Int) {
        val id = type.classId ?: return
        if (id.packageFqName.asString() != "com.kotlinorm.generated.projection") return
        val name = id.shortClassName.asString()
        if (!name.startsWith("KronosSelectResult_") && !name.startsWith("KronosSelectContext_")) return
        if (start < 0 || end <= start) return
        val symbol = type.toClassSymbol(session) ?: return
        val display = if (type.renderReadable().endsWith("?")) "$name?" else name
        receivers[Receiver(start, end, display)] = symbol
    }

    /** Resolve after visiting all callbacks, even if the access precedes the alias in source order. */
    fun resolvedReceivers(): Map<Receiver, List<Member>> = receivers.mapValues { (_, symbol) ->
        scopes.getOrPut(symbol) { publicProperties(symbol) }
    }

    /** Include generated properties on demand, excluding storage-only cascade keys and synthetic methods. */
    @OptIn(SymbolInternals::class)
    private fun publicProperties(owner: FirClassSymbol<*>): List<Member> {
        val properties = linkedMapOf<String, Member>()
        owner.processAllDeclarations(session, FirResolvePhase.STATUS) { symbol ->
            val property = (symbol as? FirPropertySymbol)?.fir ?: return@processAllDeclarations
            if (property.status.visibility != Visibilities.Public) return@processAllDeclarations
            val name = property.name.asString()
            val type = (property.returnTypeRef as? FirResolvedTypeRef)?.coneType ?: return@processAllDeclarations
            val resolved = types.resolve(owner.classId, property.name, type, property.source)
            properties[name] = Member(name, resolved.renderReadable(), property.source)
        }
        return properties.values.toList()
    }
}

/**
 * Kotlin CLI can already have replaced `orderBy { it.rn.asc() }` with SQL recording
 * calls. Read the FIR body retained for Kronos's own checkers when the companion
 * plugin is present. No dependency on its implementation classes is packaged here.
 */
private object OriginalCallback {
    private val getter = try {
        Class.forName("com.kotlinorm.compiler.fir.utils.FirCallbackUtilsKt", false, javaClass.classLoader)
            .getMethod("getDslBody", FirAnonymousFunction::class.java)
    } catch (_: ReflectiveOperationException) {
        null
    }

    fun body(function: FirAnonymousFunction): FirBlock? = getter?.invoke(null, function) as? FirBlock
}
