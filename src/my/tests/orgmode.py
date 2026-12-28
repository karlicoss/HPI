import orgparse

from my.orgmode import to_note


def test_tags_order() -> None:
    """
    Tags should be sorted, both a heading's own and the ones inherited from its parent.
    `orgparse` returns them as a set, so otherwise their order would vary between Python processes.
    """
    root = orgparse.loads("""
* parent :zebra:apple:
** child :mango:kiwi:banana:
""")
    [parent] = root.children
    [child] = parent.children
    assert to_note(parent).tags == ['apple', 'zebra']
    # includes the tags inherited from the parent
    assert to_note(child).tags == ['apple', 'banana', 'kiwi', 'mango', 'zebra']
