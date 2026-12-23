# Demo PDFs

Put these files here to start the demo library with PDFs attached:

| File name | Attached to |
|-----------|-------------|
| `attention.pdf` | Attention Is All You Need |
| `shannon-1948.pdf` | A Mathematical Theory of Communication |
| `shannon-1940.pdf` | A Symbolic Analysis of Relay and Switching Circuits |
| `pep8.pdf` | PEP 8 – Style Guide for Python Code |

Then reload the demo library from the project root:

```bash
python -m scripts.seed_demo --reset
```

`--reset` deletes **all** data in the library first (it asks for confirmation).

- Missing files are skipped, so any subset works.
- The library links to the files in this folder, so keep them here after loading.
- Git ignores PDFs: copy the files by hand to every computer that needs them.
