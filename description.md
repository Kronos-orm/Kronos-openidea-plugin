## Kotlin projections in Kronos ORM

Complete aliases created by `select`, inspect their inferred Kotlin types and navigate to the generated declaration. For example, after `it.id.alias("uid")`, use Quick Documentation on `row.uid` to inspect its type.

Kronos FIR reports SQL diagnostics for aggregate nesting, window functions and scalar subqueries in the editor. Keep Kotlin LSP enabled for ordinary Kotlin code.

### Setup

Install the **0.5.0** launcher and configure a trusted Kotlin 2.5.0 module with the matching Kronos compiler plugin. Grant **process:kronos-openidea** and select the launcher executable under **Settings → Plugins**. Check that **kronos-openidea** is running in the language server menu.
