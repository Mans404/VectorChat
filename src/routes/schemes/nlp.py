from pydantic import BaseModel, Field, field_validator
from typing import Optional

class PushRequest(BaseModel):
    file_id: str = None
    chunk_size: Optional[int] = 800
    overlap_size: Optional[int] = 150
    do_reset: Optional[int] = 0

class SearchRequest(BaseModel):
    text: str
    top_k: Optional[int] = 5
    # /search only: minimum cosine score to keep. None or absent = use RETRIEVAL_SCORE_THRESHOLD.
    score_threshold: Optional[float] = Field(default=None, ge=0.0, le=1.0)