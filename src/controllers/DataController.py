from .BaseController import BaseController
from .ProjectController import ProjectController
from fastapi import UploadFile
from models import ResponseSignal, ProcessingEnum
from typing import Optional
import re
import os

# Markdown is accepted by extension as well as by content type. A browser posts text/markdown for a .md
# file, but curl, Postman and PowerShell post application/octet-stream, and the bytes are plain UTF-8 text
# either way. FILE_ALLOWED_TYPES still decides every other format.
MARKDOWN_EXTENSIONS = {ProcessingEnum.MD.value, ProcessingEnum.MARKDOWN.value}

class DataController(BaseController):
    
    def __init__(self):
        super().__init__()
        self.size_scale = 1048576 # convert MB to bytes

    def get_file_extension(self, file: UploadFile) -> str:
        return os.path.splitext(file.filename or "")[-1].lower()

    def is_file_type_allowed(self, file: UploadFile) -> bool:

        if file.content_type in self.app_settings.FILE_ALLOWED_TYPES:
            return True

        return self.get_file_extension(file) in MARKDOWN_EXTENSIONS

    def validate_uploaded_file(self, file: UploadFile):

        if not self.is_file_type_allowed(file):
            return False, ResponseSignal.FILE_TYPE_NOT_SUPPORTED.value

        if file.size > self.app_settings.FILE_MAX_SIZE * self.size_scale:
            return False, ResponseSignal.FILE_SIZE_EXCEEDED.value

        return True, ResponseSignal.FILE_VALIDATED_SUCCESS.value

    def generate_unique_filepath(self, orig_file_name: Optional[str], project_id: str):

        # ensure we have a usable filename when None is provided
        if orig_file_name is None or orig_file_name.strip() == "":
            orig_file_name = "uploaded_file"

        random_key = self.generate_random_string()
        project_path = ProjectController().get_project_path(project_id=project_id)

        cleaned_file_name = self.get_clean_file_name(orig_file_name=orig_file_name)

        new_file_path = os.path.join(
            project_path,
            random_key + "_" + cleaned_file_name
        )

        while os.path.exists(new_file_path):
            random_key = self.generate_random_string()
            new_file_path = os.path.join(
                project_path,
                random_key + "_" + cleaned_file_name
            )

        return new_file_path, random_key + "_" + cleaned_file_name

    def get_clean_file_name(self, orig_file_name: Optional[str]):

        if orig_file_name is None:
            orig_file_name = "file"

        # remove any special characters, except underscore and .
        cleaned_file_name = re.sub(r'[^\w.]', '', orig_file_name.strip())

        # replace spaces with underscore
        cleaned_file_name = cleaned_file_name.replace(" ", "_")

        return cleaned_file_name


