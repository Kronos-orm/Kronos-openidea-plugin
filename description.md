## Kotlin projections in Kronos ORM

Complete aliases created by `select`, inspect their inferred Kotlin types and navigate to the generated declaration. For example, after `it.id.alias("uid")`, use Quick Documentation on `row.uid` to inspect its type.

Kronos FIR reports SQL diagnostics for aggregate nesting, window functions and scalar subqueries in the editor. Keep Kotlin LSP enabled for ordinary Kotlin code.

### Setup

Requires OpenIDEA 0.1.63+ and **Kotlin Toolchain 0.1.13** (`springeye.kotlin-toolchain`, exact version). Enable it in **Settings → Plugins** before installing Kronos.

Download the [0.5.0 ZIP](https://github.com/Kronos-orm/Kronos-openidea-plugin/releases/download/0.5.0/kronos-openidea-0.5.0.zip), run `setup.py` once for your trusted Kotlin 2.5.0 module and approve the bundled launcher under **Settings → Plugins → Permissions**. OpenIDEA starts it automatically when you open a Kotlin file.
