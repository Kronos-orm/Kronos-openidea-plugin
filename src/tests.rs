use super::*;
use openidea_plugin::{Position, Range, mock::MockHost};

const FILE: &str = "/project/Person.kt";
const FIELD: Position = Position::new(1, 5);
const EXPR: &str = "it.id.alias(\"uid\")";

fn session() -> MockHost {
    let mock =
        MockHost::install().with_capabilities(&["code.semantics", "editor.read", "project.read"]);
    mock.set_project_root(Some("/project"));
    // The leading emoji occupies two UTF-16 code units.
    mock.open_editor(
        FILE,
        "kotlin",
        &format!("🌐{EXPR}\nrow.uid"),
        &[(1, 5, 1, 5)],
    );
    mock
}

fn target() -> Location {
    let start = Position::new(0, 2);
    let end = Position::new(0, 2 + EXPR.encode_utf16().count() as u32);
    Location {
        path: FILE.into(),
        range: Range::new(start, end),
    }
}

#[test]
fn inspection_shows_native_signature_and_source_without_moving_the_caret() {
    let mock = session();
    mock.set_lsp_definition("/project", FILE, FIELD, vec![target()]);
    mock.set_lsp_hover("/project", FILE, FIELD, "````kotlin\nvar uid: Int?\n````\n");
    let message = Kronos
        .run_command(INSPECT, &mock.invocation(), None)
        .unwrap();
    assert_eq!(message, Some(format!("var uid: Int?\n{EXPR}")));
    assert!(mock.revealed_ranges().is_empty());
}

#[test]
fn navigation_uses_only_the_current_server_response() {
    let mock = session();
    mock.set_lsp_definition("/project", FILE, FIELD, vec![target(), target()]);
    assert_eq!(
        Kronos
            .run_command(SOURCE, &mock.invocation(), None)
            .unwrap()
            .as_deref(),
        Some(NO_SOURCE)
    );
    assert!(mock.revealed_ranges().is_empty());
    mock.set_lsp_definition("/project", FILE, FIELD, vec![target()]);
    assert_eq!(
        Kronos
            .run_command(SOURCE, &mock.invocation(), None)
            .unwrap(),
        None
    );
    assert_eq!(mock.revealed_ranges(), vec![target().range]);
}

#[test]
fn untrusted_projects_cannot_query_the_language_server() {
    let mock = session();
    mock.set_restricted(true);
    assert!(matches!(
        Kronos.run_command(INSPECT, &mock.invocation(), None),
        Err(Error::Denied(_))
    ));
}

#[test]
fn missing_symbols_do_not_fabricate_types() {
    let mock = session();
    assert_eq!(
        Kronos
            .run_command(INSPECT, &mock.invocation(), None)
            .unwrap()
            .as_deref(),
        Some(NO_SOURCE)
    );
}

#[test]
fn unrelated_editors_are_ignored() {
    let mock = session();
    mock.open_editor("/project/readme.md", "markdown", "row.uid", &[(0, 4, 0, 4)]);
    assert_eq!(
        Kronos
            .run_command(SOURCE, &mock.invocation(), None)
            .unwrap()
            .as_deref(),
        Some(SELECT_FIELD)
    );
}
