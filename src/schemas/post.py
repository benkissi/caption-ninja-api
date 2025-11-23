from pydantic import BaseModel


class PostCreate(BaseModel):
    title: str
    content: str


class Post(BaseModel):
    title: str
    content: str


class PostCreateRes(BaseModel):
    data: Post
