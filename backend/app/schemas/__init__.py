from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class Creds(BaseModel):
    username: str = Field(min_length=3, max_length=64, pattern=r"^[A-Za-z0-9_.-]+$")
    password: str = Field(min_length=10, max_length=256)

class ProfileIn(BaseModel):
    display_name: str = Field(min_length=1, max_length=100)
    relationship_label: str | None = Field(default=None, max_length=50)

class ProfileOut(ProfileIn):
    model_config = ConfigDict(from_attributes=True)
    id: str
    created_at: datetime

class DocumentIn(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    category: str = "Unknown"
    tags: list[str] = []
    document_date: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")

class DocumentOut(BaseModel):
    id: str
    profile_id: str
    title: str
    category: str
    tags: list[str]
    status: str
    document_date: str | None
    created_at: datetime
