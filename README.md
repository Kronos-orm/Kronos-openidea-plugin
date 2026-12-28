# Kronos ORM for OpenIDEA

[Download the plugin](https://github.com/Kronos-orm/Kronos-openidea-plugin/releases/download/0.5.0/kronos-orm.kotlin-0.5.0.oiplugin) · [Project setup](INSTALL.md) · [Kronos ORM](https://github.com/Kronos-orm/Kronos-orm)

OpenIDEA uses the Kotlin language server and the Kronos FIR extension from your Gradle project. The plugin adds source navigation, field inspection and Kotlin query snippets.

```kotlin
val row = Person().select { [it.id.alias("uid"), it.name] }.first()
val uid: Int? = row.uid
```

Place the caret on `uid` in `row.uid` and search for **Kronos: Inspect Projected Field** to see `var uid: Int?` and `it.id.alias("uid")`. **Kronos: Go to Projection Source** selects the original expression. Kotlin completion and Go to Type Definition use the project's compiler plugin directly.

| Component | Version |
| --- | --- |
| OpenIDEA | 0.1.63 (API 1.26) |
| Kotlin Toolchain extension | springeye.kotlin-toolchain 0.1.13 |
| JetBrains Kotlin LSP | 271.6135.0 |
| Kotlin/JVM | 2.5.0 |
| Kronos Gradle plugin and runtime | 0.5.1-SNAPSHOT |

Install the `.oiplugin` from disk in **Settings → Plugins** and import the project. If upgrading from the previous external provider, see [installation](INSTALL.md).

## Development

The build uses the OpenIDEA SDK at the release revision pinned in [package.yml](.github/workflows/package.yml). Check out that revision in `upstream/` and run `cargo test --locked` and `openidea-plugin build`. The portable WebAssembly component needs read access to the editor, project and active language server. It starts no processes and makes no network requests.

[Native Kotlin probes](tests/native/README.md) and [desktop acceptance](tests/host/README.md) are independent of the installed package.
