from frictionless import Resource, Schema, errors, fields
from PySide6.QtCore import Qt
from PySide6.QtGui import QAccessible

from ode.panels.data import CustomTableView, FrictionlessTableModel
from ode.panels.errors import ErrorReport
from ode.shared import COLOR_RED


def _model(data, schema=None):
    resource = Resource(data=data, schema=schema)
    report = resource.validate()
    assert not report.valid
    validation_errors = report.tasks[0].errors
    return FrictionlessTableModel(
        resource.read_cells(), validation_errors
    ), validation_errors


def _accessible_cell(table, row, column):
    interface = QAccessible.queryAccessibleInterface(table)
    for i in range(interface.childCount()):
        child = interface.child(i)
        cell = child.tableCellInterface()
        if cell and (cell.rowIndex(), cell.columnIndex()) == (row, column):
            return child
    raise AssertionError(f"No accessible cell at {row}, {column}")


def test_error_description_is_exposed_to_qt_accessibility(qtbot):
    model, _ = _model([["name", "name"], ["Alice", "Bob"]])
    table = CustomTableView()
    qtbot.addWidget(table)
    table.setModel(model)
    table.show()
    qtbot.waitUntil(table.isVisible)

    cell = _accessible_cell(table, 0, 1)
    assert cell.text(QAccessible.Text.Name) == "name"
    assert cell.text(QAccessible.Text.Description) == (
        "Two or more columns share the same name. Column names must be unique."
    )
    assert model.data(model.index(0, 1), Qt.ItemDataRole.BackgroundRole) == COLOR_RED
    assert _accessible_cell(table, 0, 0).text(QAccessible.Text.Description) == ""
    assert _accessible_cell(table, 1, 1).text(QAccessible.Text.Description) == ""


def test_blank_row_and_missing_cell_descriptions_follow_background(qapp):
    model, _ = _model([["name", "age"], ["", ""], ["Alice"]])
    for column in range(2):
        index = model.index(1, column)
        assert model.data(index, Qt.ItemDataRole.BackgroundRole) == COLOR_RED
        assert model.data(index, Qt.ItemDataRole.AccessibleDescriptionRole) == (
            "This row has no data. Rows should contain at least one cell with data."
        )
    missing_cell = model.index(2, 1)
    assert (
        model.data(missing_cell, Qt.ItemDataRole.AccessibleDescriptionRole)
        == "This cell is missing data"
    )
    assert model.data(missing_cell, Qt.ItemDataRole.DisplayRole) is None
    assert (
        model.data(model.index(2, 0), Qt.ItemDataRole.AccessibleDescriptionRole) is None
    )


def test_unknown_error_type_uses_frictionless_message(qapp):
    schema = Schema(
        fields=[
            fields.StringField(name="name"),
            fields.IntegerField(name="age", constraints={"minimum": 0}),
        ]
    )
    model, validation_errors = _model([["name", "age"], ["Alice", -1]], schema)
    assert validation_errors[0].type == "constraint-error"
    assert (
        model.data(model.index(1, 1), Qt.ItemDataRole.AccessibleDescriptionRole)
        == validation_errors[0].message
    )
    assert model.data(model.index(1, 1), Qt.ItemDataRole.DisplayRole) == "-1"


def test_multiple_errors_and_error_report_filter(qtbot):
    schema = Schema(
        fields=[fields.IntegerField(name="first"), fields.IntegerField(name="second")]
    )
    data = [["first", "second"], ["oops", "also wrong"]]
    model, validation_errors = _model(data, schema)
    # A second error on the first cell, with no custom ODE description.
    second_error = errors.ConstraintError(
        note="minimum is 0",
        cells=data[1],
        row_number=2,
        cell="oops",
        field_name="first",
        field_number=1,
    )
    model = FrictionlessTableModel(data, [*validation_errors, second_error])
    type_description = (
        "A cell value doesn't match the expected data type or format for the column."
    )
    assert model.data(model.index(1, 0), Qt.ItemDataRole.AccessibleDescriptionRole) == (
        type_description + "\n" + second_error.message
    )
    assert (
        model.data(model.index(1, 1), Qt.ItemDataRole.AccessibleDescriptionRole)
        == type_description
    )

    report = ErrorReport([second_error], model)
    qtbot.addWidget(report)
    report.show()
    qtbot.waitUntil(report.table.isVisible)
    proxy = report.proxy_model
    assert proxy.rowCount() == 1
    assert proxy.data(proxy.index(0, 0), Qt.ItemDataRole.BackgroundRole) == COLOR_RED
    assert (
        _accessible_cell(report.table, 0, 0).text(QAccessible.Text.Description)
        == second_error.message
    )
    assert proxy.data(proxy.index(0, 1), Qt.ItemDataRole.BackgroundRole) is None
    assert _accessible_cell(report.table, 0, 1).text(QAccessible.Text.Description) == ""


def test_open_csv_exposes_error_descriptions_in_both_views(
    qtbot, window, project_folder
):
    filepath = project_folder / "duplicate-header.csv"
    filepath.write_text("name,name\nAlice,Bob", encoding="utf-8")
    window.on_tree_click(window.sidebar.file_model.index(str(filepath)))
    qtbot.waitUntil(
        lambda: window.content.toolbar.button_errors.error_label.text() == "1"
    )

    table = window.content.data_view.table_view
    qtbot.waitUntil(table.isVisible)
    description = (
        "Two or more columns share the same name. Column names must be unique."
    )
    assert (
        _accessible_cell(table, 0, 1).text(QAccessible.Text.Description) == description
    )
    assert _accessible_cell(table, 0, 0).text(QAccessible.Text.Description) == ""

    window.content.toolbar.button_errors.click()
    report = window.content.errors_view.reports_layout.itemAt(0).widget()
    qtbot.waitUntil(report.table.isVisible)
    assert (
        _accessible_cell(report.table, 0, 1).text(QAccessible.Text.Description)
        == description
    )
    assert _accessible_cell(report.table, 0, 0).text(QAccessible.Text.Description) == ""
