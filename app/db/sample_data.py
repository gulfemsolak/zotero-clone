"""Sample data shared by the fake and the real repository.

Both repositories call load() from their seed_sample_data(), so the demo data
is defined only once.
"""

from __future__ import annotations

from types import ModuleType

from app.models import Attachment, Collection, Creator, Item, Note


def load(repo: ModuleType) -> None:
    """Add ~8 realistic items, nested collections, tags and notes to repo.

    repo is a repository module (fake_repository or repository). It should be
    empty; call repo.reset() first.
    """
    research = repo.add_collection(Collection("Thesis Research"))
    ml = repo.add_collection(Collection("Machine Learning", parent_id=research))
    nlp = repo.add_collection(Collection("NLP", parent_id=ml))
    programming = repo.add_collection(Collection("Programming"))

    samples = [
        (
            Item(
                "journalArticle",
                "Attention Is All You Need",
                creators=[
                    Creator("Vaswani", "Ashish"),
                    Creator("Shazeer", "Noam"),
                    Creator("Parmar", "Niki"),
                ],
                date="2017",
                publication="Advances in Neural Information Processing Systems",
                volume="30",
                pages="5998-6008",
                tags=["transformers", "deep learning"],
            ),
            [nlp],
        ),
        (
            Item(
                "journalArticle",
                "Deep Learning",
                creators=[
                    Creator("LeCun", "Yann"),
                    Creator("Bengio", "Yoshua"),
                    Creator("Hinton", "Geoffrey"),
                ],
                date="2015",
                publication="Nature",
                volume="521",
                issue="7553",
                pages="436-444",
                doi="10.1038/nature14539",
                tags=["deep learning", "review"],
            ),
            [ml],
        ),
        (
            Item(
                "journalArticle",
                "Array programming with NumPy",
                creators=[
                    Creator("Harris", "Charles R."),
                    Creator("Millman", "K. Jarrod"),
                    Creator("van der Walt", "Stéfan J."),
                ],
                date="2020",
                publication="Nature",
                volume="585",
                issue="7825",
                pages="357-362",
                doi="10.1038/s41586-020-2649-2",
                tags=["python", "scientific computing"],
            ),
            [programming],
        ),
        (
            Item(
                "book",
                "Fluent Python",
                creators=[Creator("Ramalho", "Luciano")],
                date="2022",
                publisher="O'Reilly Media",
                place="Sebastopol, CA",
                isbn="978-1-4920-5635-5",
                extra="2nd edition",
                tags=["python"],
            ),
            [programming],
        ),
        (
            Item(
                "book",
                "Speech and Language Processing",
                creators=[Creator("Jurafsky", "Daniel"), Creator("Martin", "James H.")],
                date="2009",
                publisher="Pearson Prentice Hall",
                place="Upper Saddle River, NJ",
                isbn="978-0-13-187321-6",
                tags=["nlp", "textbook"],
            ),
            [nlp],
        ),
        (
            Item(
                "webpage",
                "PEP 8 – Style Guide for Python Code",
                creators=[
                    Creator("van Rossum", "Guido"),
                    Creator("Warsaw", "Barry"),
                    Creator("Coghlan", "Alyssa"),
                ],
                date="2001-07-05",
                publication="Python Enhancement Proposals",
                url="https://peps.python.org/pep-0008/",
                access_date="2026-12-16",
                tags=["python", "style"],
            ),
            [programming],
        ),
        (
            Item(
                "webpage",
                "Zotero Documentation",
                creators=[],
                publication="Zotero",
                url="https://www.zotero.org/support/",
                access_date="2026-12-16",
                tags=["reference management"],
            ),
            [research],
        ),
        (
            Item(
                "thesis",
                "Neural Machine Translation for Low-Resource Languages",
                creators=[
                    Creator("Yılmaz", "Ayşe"),
                    Creator("Demir", "Mehmet", role="editor"),
                ],
                date="2021",
                university="Boğaziçi University",
                place="Istanbul",
                thesis_type="PhD thesis",
                tags=["nlp", "translation"],
            ),
            [research, nlp],
        ),
    ]
    item_ids = []
    for item, collection_ids in samples:
        item_id = repo.add_item(item)
        item_ids.append(item_id)
        for collection_id in collection_ids:
            repo.add_item_to_collection(item_id, collection_id)

    repo.add_note(Note(item_ids[0], "Introduces the Transformer architecture. Key paper for chapter 2."))
    repo.add_note(Note(item_ids[1], "Good overview to cite in the introduction."))
    repo.add_attachment(Attachment(item_ids[1], "data/attachments/lecun2015.pdf", "Full Text PDF"))
