from app.models import ITEM_TYPES, Attachment, Collection, Creator, Item, Note


def test_item_types():
    assert set(ITEM_TYPES) == {
        "journalArticle", "book", "webpage", "thesis", "conferencePaper", "bookSection",
    }


def test_item_defaults():
    item = Item("book", "A Title")
    assert item.creators == []
    assert item.tags == []
    assert item.doi == ""
    assert item.id is None


def test_item_lists_are_not_shared():
    a = Item("book", "A")
    b = Item("book", "B")
    a.tags.append("x")
    a.creators.append(Creator("Smith"))
    assert b.tags == []
    assert b.creators == []


def test_creator_defaults():
    creator = Creator("Smith")
    assert creator.first_name == ""
    assert creator.role == "author"


def test_other_models_defaults():
    assert Collection("C").parent_id is None
    assert Note(1, "text").id is None
    assert Attachment(1, "a.pdf").title == ""
