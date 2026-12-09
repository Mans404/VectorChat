from .BaseController import BaseController
from .ProjectController import ProjectController
import os
from langchain_community.document_loaders import TextLoader
from langchain_community.document_loaders import PyMuPDFLoader
from langchain_core.documents import Document
from .chunking import chunk_markdown_structured, chunk_text_structured
from models import ProcessingEnum

# .md and .markdown are read as plain UTF-8 text, then chunked with the markdown-aware chunker
MARKDOWN_EXTENSIONS = {ProcessingEnum.MD.value, ProcessingEnum.MARKDOWN.value}

class ProcessController(BaseController):

    def __init__(self, project_id: str):
        super().__init__()

        self.project_id = project_id
        self.project_path = ProjectController().get_project_path(project_id=project_id)

    def get_file_extension(self, file_id: str):
        # lower case, so a file saved as NOTES.MD is still read as markdown
        return os.path.splitext(file_id)[-1].lower()

    def get_file_loader(self, file_id: str):

        file_ext = self.get_file_extension(file_id=file_id)
        file_path = os.path.join(
            self.project_path,
            file_id
        )

        if not os.path.exists(file_path):
            return None

        # markdown is plain text, so it is read as UTF-8 and never as latin-1: the Arabic text and the
        # dashes in a .md file are multi-byte, and latin-1 would either fail or mangle them
        if file_ext == ProcessingEnum.TXT.value or file_ext in MARKDOWN_EXTENSIONS:
            return TextLoader(file_path, encoding="utf-8")

        if file_ext == ProcessingEnum.PDF.value:
            return PyMuPDFLoader(file_path)

        return None

    def get_file_content(self, file_id: str):

        loader = self.get_file_loader(file_id=file_id)
        if loader:
            return loader.load()

        return None

    def process_file_content(self, file_content: list, file_id: str,
                            chunk_size: int=800, overlap_size: int=150):
        """Structure-aware chunking (see controllers/chunking.py). Returns Document-like objects
        with page_content and metadata (original metadata + 'heading').

        Markdown goes through the markdown-aware chunker: the headings split the document and each chunk
        carries its heading path, and a fenced code block or a table is never cut in half. Every other
        format keeps the existing text/PDF chunker."""
        is_markdown = self.get_file_extension(file_id=file_id) in MARKDOWN_EXTENSIONS
        chunker = chunk_markdown_structured if is_markdown else chunk_text_structured

        chunks = []
        for rec in file_content:
            # a UTF-8 BOM would hide the first heading of the file
            text = (rec.page_content or "").lstrip("\ufeff")
            for chunk_text, heading in chunker(text, chunk_size, overlap_size):
                metadata = dict(rec.metadata or {})
                if heading:
                    metadata["heading"] = heading
                chunks.append(Document(page_content=chunk_text, metadata=metadata))
        return chunks
