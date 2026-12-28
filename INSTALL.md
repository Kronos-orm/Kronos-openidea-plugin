# Install Kronos ORM for OpenIDEA

1. In OpenIDEA 0.1.63, install **Kotlin Toolchain** by springeye, version 0.1.13.
2. Download [kronos-orm.kotlin-0.5.0.oiplugin](https://github.com/Kronos-orm/Kronos-openidea-plugin/releases/download/0.5.0/kronos-orm.kotlin-0.5.0.oiplugin) and choose **Settings → Plugins → Install Plugin from Disk…**. This local package is unsigned. Review the editor, project and code semantics permissions before confirming.
3. Open your trusted Kotlin/JVM project with the native Kotlin language server enabled. Wait for the Gradle import to complete.

If you previously selected the external `kronos-openidea` server, restore Kotlin language service selection to **Automatic**. Remove any old linked development copy before installing the package. No launcher or Python setup is required.

## Gradle Kotlin DSL

Use Kotlin 2.5.0 and **0.5.1-SNAPSHOT** for both the Kronos plugin and runtime. Add the snapshot repository to both plugin and library resolution. Keep your other repositories.

`settings.gradle.kts`

```kotlin
pluginManagement {
    repositories {
        maven("https://central.sonatype.com/repository/maven-snapshots/") {
            content {
                includeGroup("com.kotlinorm")
                includeGroup("com.kotlinorm.kronos-gradle-plugin")
            }
        }
        gradlePluginPortal()
        mavenCentral()
    }
}
dependencyResolutionManagement {
    repositories {
        maven("https://central.sonatype.com/repository/maven-snapshots/") {
            content { includeGroup("com.kotlinorm") }
        }
        mavenCentral()
    }
}
```

If the module declares its own repositories, include the library snapshot repository there as well.

`build.gradle.kts`

```kotlin
plugins {
    kotlin("jvm") version "2.5.0"
    id("com.kotlinorm.kronos-gradle-plugin") version "0.5.1-SNAPSHOT"
}

kotlin {
    compilerOptions {
        freeCompilerArgs.addAll("-Xcollection-literals", "-Xcontext-parameters", "-Xcontext-sensitive-resolution")
    }
}

dependencies {
    implementation("com.kotlinorm:kronos-core:0.5.1-SNAPSHOT")
}
```

## Verify the import

Open [ProjectionTypes.kt](contracts/inputs/OI-002/editor/ProjectionTypes.kt) in the imported module. Completion after `row.` should include `uid` and `name`. Hover over `uid` to see `Int?`. Search for **Kronos: Go to Projection Source** to select the alias. Type `krselect`, `krdto` or `krwhere` to insert a snippet.

If the editor shows `Person` for `row`, check the selected Kotlin LSP build (271.6135.0) and refresh the Gradle project. Installing the editor extension does not update project dependencies.
