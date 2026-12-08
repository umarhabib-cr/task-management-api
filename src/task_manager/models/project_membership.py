import enum
import uuid

from sqlalchemy import text, DateTime, Enum, ForeignKey, Index, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from task_manager.db.base import Base


class MembershipRole(str, enum.Enum):
    owner = "owner"
    member = "member"


class ProjectMembership(Base):
    __tablename__ = "project_memberships"
    __table_args__ = (
        UniqueConstraint("project_id", "user_id", name="uq_project_memberships_project_user"),
        Index("ix_project_memberships_user_id", "user_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4, server_default=text('gen_random_uuid()'))
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE", name="fk_project_memberships_project_id_projects"), nullable=False)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE", name="fk_project_memberships_user_id_users"), nullable=False)
    role: Mapped[MembershipRole] = mapped_column(
        "membership_role",
        Enum(MembershipRole, name="membership_role", values_callable=lambda cls: [item.value for item in cls]),
        default=MembershipRole.member,
        server_default="member",
    )
    joined_at: Mapped[object] = mapped_column(DateTime(timezone=True), server_default=func.now())

    project = relationship("Project", back_populates="memberships")
    user = relationship("User", back_populates="memberships")
