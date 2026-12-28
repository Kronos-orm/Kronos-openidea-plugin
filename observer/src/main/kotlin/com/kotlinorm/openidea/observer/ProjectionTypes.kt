// Copyright 2026 Kronos ORM contributors. Licensed under Apache-2.0.
package com.kotlinorm.openidea.observer

import org.jetbrains.kotlin.KtSourceElement
import org.jetbrains.kotlin.fir.FirSession
import org.jetbrains.kotlin.fir.expressions.FirFunctionCall
import org.jetbrains.kotlin.fir.expressions.UnresolvedExpressionTypeAccess
import org.jetbrains.kotlin.fir.references.FirResolvedErrorReference
import org.jetbrains.kotlin.fir.references.FirResolvedNamedReference
import org.jetbrains.kotlin.fir.symbols.impl.FirNamedFunctionSymbol
import org.jetbrains.kotlin.fir.types.ConeClassLikeType
import org.jetbrains.kotlin.fir.types.ConeErrorType
import org.jetbrains.kotlin.fir.types.ConeKotlinType
import org.jetbrains.kotlin.fir.types.ConeStarProjection
import org.jetbrains.kotlin.fir.types.constructClassLikeType
import org.jetbrains.kotlin.fir.types.isSubtypeOf
import org.jetbrains.kotlin.name.CallableId
import org.jetbrains.kotlin.name.ClassId
import org.jetbrains.kotlin.name.FqName
import org.jetbrains.kotlin.name.Name
import java.util.IdentityHashMap

private val tableForSelect = ClassId.topLevel(FqName("com.kotlinorm.beans.dsl.KTableForSelect"))
private val selectableQuery = ClassId.topLevel(FqName("com.kotlinorm.beans.dsl.KSelectable"))
    .constructClassLikeType(arrayOf(ConeStarProjection), true)
private val preservingModifiers = setOf("over", "filter", "orderBy", "orderByDesc", "withinGroup")
    .mapTo(mutableSetOf()) { CallableId(tableForSelect, Name.identifier(it)) }
private val alias = CallableId(tableForSelect, Name.identifier("alias"))
private val pair = CallableId(FqName("kotlin"), Name.identifier("to"))

/**
 * A CLI projection can publish members before all alias receivers have types.
 * Keep each alias's resolved receiver by its exact source location, never by its
 * spelling. Two projections using the same label may have unrelated result types.
 */
internal class ProjectionTypes(private val session: FirSession) {
    private val aliases = IdentityHashMap<Any, MutableMap<Pair<Int, Int>, ConeKotlinType>>()
    private val placeholder = session.builtinTypes.nullableAnyType.coneType

    /** Use the type of the aliased expression, before Kotlin widens it for a heterogeneous list. */
    @OptIn(UnresolvedExpressionTypeAccess::class)
    fun collect(call: FirFunctionCall) {
        val reference = call.calleeReference as? FirResolvedNamedReference ?: return
        if (reference is FirResolvedErrorReference) return
        val symbol = reference.resolvedSymbol as? FirNamedFunctionSymbol ?: return
        if (symbol.callableId != alias && symbol.callableId != pair) return

        var value = call.extensionReceiver ?: call.explicitReceiver ?: return
        // A generic <R> R.over(...): R may itself be widened by outer inference.
        // Only peel known type-preserving modifiers, never a user's function of the same name.
        while (value is FirFunctionCall && value.coneTypeOrNull == placeholder) {
            val modifier = value.calleeReference as? FirResolvedNamedReference ?: return
            if (modifier is FirResolvedErrorReference) return
            val function = modifier.resolvedSymbol as? FirNamedFunctionSymbol ?: return
            if (function.callableId !in preservingModifiers) return
            value = value.extensionReceiver ?: value.explicitReceiver ?: return
        }
        val type = value.coneTypeOrNull as? ConeClassLikeType ?: return
        if (type is ConeErrorType || type == placeholder) return
        // Query wrappers need Kronos's scalar and outer join rules. Never substitute
        // the wrapper itself for a scalar output during incomplete resolution.
        if (type.isSubtypeOf(selectableQuery, session)) return
        val source = call.source ?: return
        aliases.getOrPut(source.treeStructure) { mutableMapOf() }[source.startOffset to source.endOffset] = type
    }

    /** Keep established member types, including null extension, ahead of raw receiver types. */
    fun resolve(owner: ClassId, name: Name, declared: ConeKotlinType, source: KtSourceElement?): ConeKotlinType {
        if (declared != placeholder) return declared
        val refined = ProjectionModels.fieldType(session, owner, name)
        if (refined != null && refined !is ConeErrorType && refined != placeholder) return refined
        if (source == null) return declared
        return aliases[source.treeStructure]?.get(source.startOffset to source.endOffset) ?: declared
    }
}

/**
 * Read the model that KronosProjectionRegistry.refineAliasFieldType publishes
 * after replacing its member cache. A symbol from an earlier scope can still
 * reference the first declaration. Keep the optional plugin ABI isolated here.
 */
private object ProjectionModels {
    private val registry = try {
        Class.forName("com.kotlinorm.compiler.fir.projection.KronosProjectionRegistry", false, javaClass.classLoader)
    } catch (_: ClassNotFoundException) {
        null
    }

    /** The result and context views share a model but expose different fields. */
    fun fieldType(session: FirSession, owner: ClassId, name: Name): ConeKotlinType? {
        val api = registry ?: return null
        try {
            val find = api.getMethod("find", FirSession::class.java, ClassId::class.java)
            val model = find.invoke(api.getField("INSTANCE").get(null), session, owner) ?: return null
            val view = when (owner) {
                model.javaClass.getMethod("getClassId").invoke(model) -> "getFields"
                model.javaClass.getMethod("getContextClassId").invoke(model) -> "getContextFields"
                else -> return null
            }
            val fields = model.javaClass.getMethod(view).invoke(model) as? List<*> ?: return null
            for (field in fields.filterNotNull()) {
                if (field.javaClass.getMethod("getName").invoke(field) == name) {
                    return field.javaClass.getMethod("getType").invoke(field) as? ConeKotlinType
                }
            }
        } catch (_: NoSuchMethodException) {
            // An older plugin can expose only the generated declaration.
        }
        return null
    }
}
