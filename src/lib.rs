//! The project compiler plugin owns projection semantics. Ask the active Kotlin
//! server for both the type and the source range, including after an alias edit.
use openidea_plugin::{Error, Invocation, Location, Plugin, host, register_plugin};

#[derive(Default)]
struct Kronos;

const SOURCE: &str = "kronos.source";
const INSPECT: &str = "kronos.inspect";
const SELECT_FIELD: &str =
    "Place the caret on a projected Kotlin field, for example uid in row.uid.";
const NO_SOURCE: &str =
    "No unique source found. Check the Gradle import and Kronos compiler plugin.";

impl Plugin for Kronos {
    fn run_command(
        &mut self,
        id: &str,
        ctx: &Invocation,
        _: Option<&str>,
    ) -> Result<Option<String>, Error> {
        if !matches!(id, SOURCE | INSPECT) {
            return Err(Error::NotFound(id.into()));
        }
        let editor = ctx.editor().ok_or(SELECT_FIELD)?;
        if !editor.language().eq_ignore_ascii_case("kotlin") {
            return Ok(Some(SELECT_FIELD.into()));
        }
        let project = ctx.project().ok_or("Open a Kotlin project first.")?;
        let path = editor.path();
        let at = editor.selections()?.first().ok_or(SELECT_FIELD)?.start;
        let before = editor.document()?;
        let targets = project.lsp_definition(&path, at)?;
        let hover = if id == INSPECT {
            project.lsp_hover_info(&path, at)?
        } else {
            None
        };
        // A slow import may finish after the user edits the projection.
        if editor.document()?.version != before.version {
            return Err(Error::Stale);
        }
        let [Location { path: file, range }] = targets.as_slice() else {
            return Ok(Some(
                hover.as_deref().map(signature).unwrap_or(NO_SOURCE).into(),
            ));
        };
        if id == SOURCE {
            if file == &path {
                editor.set_selections(&[*range])?;
                editor.reveal(*range)?;
            } else {
                host::open_editor(file, Some(*range))?;
            }
            return Ok(None);
        }
        let source = if file == &path {
            before
        } else {
            match project.document(file) {
                Ok(doc) => doc,
                // Closed files have no editor snapshot. Keep the live server's
                // signature instead of applying a range to stale disk content.
                Err(Error::NotFound(_)) => {
                    return Ok(hover
                        .as_deref()
                        .map(signature)
                        .map(str::to_owned)
                        .or_else(|| Some(NO_SOURCE.into())));
                }
                Err(error) => return Err(error),
            }
        };
        let expression = source.text_in(*range).ok_or(Error::Stale)?;
        let label = hover.as_deref().map(signature).unwrap_or("Kotlin");
        Ok(Some(format!("{label}\n{}", expression.trim())))
    }
}

// Kotlin LSP returns a fenced Markdown signature. Preserve its exact nullability
// and generic arguments when displaying it in a plain-text command result.
fn signature(markdown: &str) -> &str {
    markdown
        .lines()
        .map(str::trim)
        .find(|line| !line.is_empty() && !line.starts_with("```"))
        .unwrap_or("Kotlin")
}

register_plugin!(Kronos);

#[cfg(test)]
mod tests;
