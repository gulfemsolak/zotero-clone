from app.models import Creator, Item
from app.services.ris import export_ris, import_ris

SAMPLE = """\ufeffProvider: Some database
TY  - JOUR
T1  - Deep learning
AU  - LeCun, Yann
AU  - Bengio, Yoshua
PY  - 2015
DA  - 2015/05/28/
JO  - Nature
VL  - 521
IS  - 7553
SP  - 436
EP  - 444
SN  - 1476-4687
AB  - First line
second line
KW  - ai
KW  - ai
DO  - https://doi.org/10.1038/nature14539
ER  -

TY  - THES
TI  - Tezim
A1  - Öztürk, Şule
A2  - Advisor, Some
PB  - METU
M3  - PhD thesis
PY  - 2020///
ER  - 
"""


def test_import_sample():
    article, thesis = import_ris(SAMPLE.replace("\n", "\r\n"))
    assert article.item_type == "journalArticle" and article.title == "Deep learning"
    assert article.creators == [Creator("LeCun", "Yann"), Creator("Bengio", "Yoshua")]
    assert (article.date, article.publication, article.pages) == ("2015-05-28", "Nature", "436-444")
    assert (article.volume, article.issue) == ("521", "7553")
    assert article.doi == "10.1038/nature14539"
    assert article.abstract == "First line\nsecond line"
    assert article.tags == ["ai"]
    assert article.isbn == "" and article.extra == "ISSN: 1476-4687"
    assert thesis.item_type == "thesis" and thesis.university == "METU"
    assert thesis.creators == [Creator("Öztürk", "Şule")] and thesis.date == "2020"


def test_every_type_survives_a_round_trip():
    people = [Creator("Şahin", "Ayşe"), Creator("Kaya", "Ali", "editor")]
    items = [
        Item("journalArticle", "A", people, "2020-05-14", "J", volume="1", issue="2", pages="3-9",
             doi="10.1/x", tags=["x", "y z"], extra="one\ntwo"),
        Item("book", "B", people, "2019", publisher="P", place="C", isbn="9780262035613"),
        Item("webpage", "W", people, "2021-02", "Site", url="https://e.org", access_date="2022-01-05"),
        Item("thesis", "T", people, "2018", university="U", thesis_type="Master's thesis"),
        Item("conferencePaper", "C", people, "2017", "Proc", pages="12", publisher="ACM"),
        Item("bookSection", "S", people, "2016", "Book", pages="A-1-A-9", publisher="P"),
    ]
    assert import_ris(export_ris(items)) == items


def test_odd_input_does_not_crash():
    assert import_ris("") == [] and import_ris("hello\nAU  - Nobody") == []
    [item] = import_ris("TY  - GEN\nUR  - https://x.org\nXX  - ?")
    assert item.item_type == "webpage" and item.title == ""
    assert import_ris("TY  - BOOK\nTI  - No end\nTY  - BOOK\nTI  - Two")[1].title == "Two"


def test_line_breaks_cannot_break_the_file():
    [item] = import_ris(export_ris([Item("book", "T", abstract="a\nER  - \nTY  - JOUR")]))
    assert item.abstract == "a ER - TY - JOUR"
