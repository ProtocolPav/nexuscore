from datetime import date

from pydantic import Field, BaseModel
from typing_extensions import Annotated, Optional

from src.models.discord import DiscordID
from src.models.projects.status import Status, StatusSince
from src.models.users import user


ProjectID = Annotated[int, Field(
    description="The ID of the project",
    examples=[12]
)]
PageID = Annotated[int, Field(
    description="The ID of the project's wiki page",
    examples=[432]
)]
WikiSlug = Annotated[str, Field(
    description="The slug of the project's wiki page",
    examples=['my_project']
)]
CoverImage = Annotated[str, Field(
    description="The cover image of the project, taken from its wiki page",
    examples=['https://example.com/cover.png']
)]
ThreadID = Annotated[DiscordID, Field(
    description="The discord thread ID of the project",
)]
GuildID = Annotated[DiscordID, Field(
    description="The discord guild ID this project is a part of",
)]
ProjectName = Annotated[str, Field(
    description="The name of the project",
    examples=['My Project']
)]
ProjectDescription = Annotated[str, Field(
    description="A short description of the project",
    examples=['This project will have houses']
)]
ProjectCoordinates = Annotated[list[int], Field(
    description="The coordinates of the project",
    examples=[[132, 65, 33]]
)]
ProjectOwnerID = Annotated[int, Field(
    description="The project owner ID",
    examples=[1]
)]
ProjectDimension = Annotated[str, Field(
    description="The dimension of the project",
    examples=['minecraft:overworld']
)]
ProjectPinID = Annotated[int, Field(
    description="If set, the project will not show up as a project but rather as a pin.",
    examples=[1]
)]
StartedOn = Annotated[date, Field(
    description="The date the project was started on",
    examples=['2024-01-01']
)]
CompletedOn = Annotated[date, Field(
    description="The date the project was completed on",
    examples=['2024-01-01']
)]
Owner = Annotated[user.UserOut, Field(
    description="The owner of the project, in the form of a User object",
)]


class ProjectBase(BaseModel):
    project_id: ProjectID
    name: ProjectName
    thread_id: Optional[ThreadID]
    coordinates: ProjectCoordinates
    description: ProjectDescription
    completed_on: Optional[CompletedOn]
    pin_id: Optional[ProjectPinID]
    dimension: ProjectDimension
    started_on: Optional[StartedOn]

class ProjectDB(ProjectBase):
    owner_id: ProjectOwnerID
    guild_id: GuildID
    page_id: PageID

class ProjectOut(ProjectBase):
    status: Status
    status_since: StatusSince
    owner: Owner
    wiki_slug: WikiSlug
    cover_image: Optional[CoverImage]

class ProjectIn(BaseModel):
    owner_id: ProjectOwnerID
    coordinates: ProjectCoordinates
    description: ProjectDescription
    dimension: ProjectDimension
    name: ProjectName
    pin_id: Optional[ProjectPinID]

class ProjectUpdate(BaseModel):
    name: Optional[ProjectName] = None
    thread_id: Optional[ThreadID] = None
    coordinates: Optional[ProjectCoordinates] = None
    description: Optional[ProjectDescription] = None
    completed_on: Optional[CompletedOn] = None
    pin_id: Optional[ProjectPinID] = None
    dimension: Optional[ProjectDimension] = None
    owner_id: Optional[ProjectOwnerID] = None
