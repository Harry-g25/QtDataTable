from qtdatatable import DataTable


def test_large_batch_uses_one_insert_and_updates_by_identity(qtbot):
    table = DataTable(columns=["index", "status"], row_key="index", searchable=False)
    qtbot.addWidget(table)
    proxy = table._proxy
    with qtbot.waitSignal(proxy.rowsInserted) as inserted:
        table.add_rows({"index": index, "status": "Open"} for index in range(10_000))
    assert inserted.args[1:] == [0, 9999]
    with qtbot.assertNotEmitted(proxy.modelReset):
        table.set_filter("status", "Closed")
        table.update_row(9999, {"status": "Closed"})
        assert table.get_data("visible") == [{"index": 9999, "status": "Closed"}]
