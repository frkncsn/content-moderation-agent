from typing import List, Optional

from pydantic import BaseModel, Field


class ContentSubmitRequest(BaseModel):
    id: str
    source_platform: str = "unknown"
    body: Optional[str] = None
    caption: Optional[str] = None
    media: List[str] = Field(default_factory=list)
    user_id: str
    report_count: int = 0
    timestamp: Optional[str] = None
    velocity: Optional[str] = None  # e.g. "viral"

    class Config:
        extra = "allow"  # tolerate additional platform-specific fields


class ContentSubmitResponse(BaseModel):
    status: str
    content_id: str
    priority: Optional[int] = None
    result: dict = Field(default_factory=dict)


class ResolveReviewRequest(BaseModel):
    decision: str  # e.g. remove_content | shadow_limit | warn_user | temporary_ban | permanent_ban | no_action
    notes: Optional[str] = None
    enforce: bool = True


class AppealRequest(BaseModel):
    author_id: Optional[str] = None
    message: Optional[str] = None
