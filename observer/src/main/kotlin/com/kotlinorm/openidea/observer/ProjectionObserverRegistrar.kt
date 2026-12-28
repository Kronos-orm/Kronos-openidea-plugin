// Copyright 2026 Kronos ORM contributors. Licensed under Apache-2.0.
package com.kotlinorm.openidea.observer

import org.jetbrains.kotlin.compiler.plugin.CompilerPluginRegistrar
import org.jetbrains.kotlin.compiler.plugin.ExperimentalCompilerApi
import org.jetbrains.kotlin.compiler.plugin.registerExtension
import org.jetbrains.kotlin.config.CompilerConfiguration
import org.jetbrains.kotlin.fir.FirSession
import org.jetbrains.kotlin.fir.analysis.checkers.declaration.DeclarationCheckers
import org.jetbrains.kotlin.fir.analysis.checkers.declaration.FirDeclarationChecker
import org.jetbrains.kotlin.fir.analysis.extensions.FirAdditionalCheckersExtension
import org.jetbrains.kotlin.fir.declarations.FirFile
import org.jetbrains.kotlin.fir.extensions.FirExtensionRegistrar
import java.io.File

/** Opt in per CLI invocation. The observer never changes diagnostics or installs backend extensions. */
@OptIn(ExperimentalCompilerApi::class)
class ProjectionObserverRegistrar : CompilerPluginRegistrar() {
    override val pluginId: String = "com.kotlinorm.openidea.observer"
    override val supportsK2: Boolean = true

    override fun ExtensionStorage.registerExtensions(configuration: CompilerConfiguration) {
        val output = System.getProperty("kronos.openidea.output")?.let(::File) ?: return
        require(output.isAbsolute) { "kronos.openidea.output requires an absolute file path" }
        val observations = ProjectionOutput(output)
        FirExtensionRegistrar.registerExtension(ObserverExtensions(observations))
        registerDisposable(object : CompilerPluginRegistrar.PluginDisposable {
            override fun dispose() = observations.finish()
        })
    }
}

private class ObserverExtensions(private val output: ProjectionOutput) : FirExtensionRegistrar() {
    override fun ExtensionRegistrarContext.configurePlugin() {
        +{ session: FirSession -> ObserverCheckers(session, output) }
    }
}

private class ObserverCheckers(session: FirSession, output: ProjectionOutput) : FirAdditionalCheckersExtension(session) {
    override val declarationCheckers: DeclarationCheckers = object : DeclarationCheckers() {
        override val fileCheckers: Set<FirDeclarationChecker<FirFile>> = setOf(ProjectionFileChecker(output))
    }
}
