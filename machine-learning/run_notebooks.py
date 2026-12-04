"""Execute research notebooks with the same interpreter as this command."""

import asyncio
import os
import sys
from pathlib import Path

import nbformat
from nbclient import NotebookClient


def main():
    if sys.platform == "win32":
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    folder = Path(__file__).resolve().parent
    expected = folder.parent / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    if Path(sys.executable).resolve() != expected.resolve():
        raise RuntimeError("Run with the repository's main .venv Python.")
    os.environ["IPYTHONDIR"] = str(folder.parent / ".venv" / "ipython")
    for path in sorted(folder.glob("01_*.ipynb")):
        notebook = nbformat.read(path, as_version=4)
        nbformat.validate(notebook)

        def started(cell, cell_index, **kwargs):
            if cell.cell_type == "code":
                print(f"{path.name}: cell {cell_index}", flush=True)

        client = NotebookClient(
            notebook,
            timeout=1800,
            kernel_name="python3",
            resources={"metadata": {"path": str(folder)}},
            on_cell_start=started,
        )
        client.km = client.create_kernel_manager()
        client.km.kernel_spec.argv = [
            sys.executable,
            "-m",
            "ipykernel_launcher",
            "-f",
            "{connection_file}",
        ]
        try:
            client.execute()
        finally:
            nbformat.write(notebook, path)
        errors = [
            output
            for cell in notebook.cells
            if cell.cell_type == "code"
            for output in cell.outputs
            if output.output_type == "error"
        ]
        assert not errors
        print(f"Completed {path.name}: no cell errors", flush=True)


if __name__ == "__main__":
    main()
