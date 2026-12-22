from scripts.qwen_table.text_channel import pack_text, replace_value


def test_auto_text_ignores_action_explanation():
    table = "D=92 A=99 I=31 G=21"
    assert pack_text("TEXT", "TEXT = The table contains the following information", table, 24) == table
    assert pack_text("WRITE", "WRITE: G=21", table, 24) == "G=21"


def test_text_limit_and_matched_replacement():
    assert pack_text("WRITE", "WRITE: A=56", "", 3) == "A=5"
    assert replace_value("F=21 G=21", "G", 21, 58) == "F=21 G=58"
    assert replace_value("G=210", "G", 21, 58) == "G=210"
