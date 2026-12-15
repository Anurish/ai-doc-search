from fastapi import HTTPException
from uuid import UUID
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.conversations import Conversation
from app.models.documents import Document
from app.models.identity import Organization, OrganizationMember, OrganizationRole, User, Workspace, WorkspaceMember
from app.models.platform import AuditLog
from app.research.checkpoints import delete_research_checkpoints
from app.research.memory import forget_semantic_memory


async def provision_personal_workspace(session: AsyncSession, user: User) -> None:
    organization = Organization(name="Personal", slug=f"personal-{user.id.hex}")
    session.add(organization)
    await session.flush()
    workspace = Workspace(organization_id=organization.id, name="Personal workspace", slug="personal")
    session.add_all([
        workspace,
        OrganizationMember(organization_id=organization.id, user_id=user.id, role=OrganizationRole.OWNER.value),
    ])
    await session.flush()
    session.add(WorkspaceMember(workspace_id=workspace.id, user_id=user.id, role="admin"))


async def remove_account(session: AsyncSession, user: User) -> None:
    if await session.scalar(select(Document.id).where(Document.uploader_id == user.id).limit(1)):
        raise HTTPException(409, "Delete your uploaded documents before deleting your account")
    organizations = await session.scalars(
        select(Organization.id).join(OrganizationMember).where(
            OrganizationMember.user_id == user.id, OrganizationMember.role == OrganizationRole.OWNER.value,
        ).order_by(Organization.id).with_for_update(of=Organization)
    )
    personal_organizations = []
    for organization_id in organizations:
        other_owner = await session.scalar(select(OrganizationMember.id).join(User).where(
            OrganizationMember.organization_id == organization_id, OrganizationMember.user_id != user.id,
            OrganizationMember.role == OrganizationRole.OWNER.value, User.is_active.is_(True),
        ).limit(1))
        if other_owner:
            continue
        other_member = await session.scalar(select(OrganizationMember.id).where(
            OrganizationMember.organization_id == organization_id, OrganizationMember.user_id != user.id,
        ).limit(1))
        other_workspace_member = await session.scalar(select(WorkspaceMember.id).join(Workspace).where(
            Workspace.organization_id == organization_id, WorkspaceMember.user_id != user.id,
        ).limit(1))
        has_documents = await session.scalar(select(Document.id).where(
            Document.organization_id == organization_id,
        ).limit(1))
        other_conversation = await session.scalar(select(Conversation.id).where(
            Conversation.organization_id == organization_id, Conversation.owner_id != user.id,
        ).limit(1))
        if other_member or other_workspace_member or has_documents or other_conversation:
            raise HTTPException(409, "A shared organization needs another active owner before you can delete your account")
        personal_organizations.append(organization_id)
    await remove_conversation_state(session, user.id)
    if personal_organizations:
        await session.execute(delete(Organization).where(Organization.id.in_(personal_organizations)))
    await session.execute(delete(AuditLog).where(AuditLog.resource_type == "user",
                                                AuditLog.resource_id == str(user.id)))
    await session.execute(delete(User).where(User.id == user.id))
    await session.commit()


async def remove_conversation_state(session: AsyncSession, user_id: UUID) -> None:
    query = select(Conversation).where(Conversation.owner_id == user_id)
    for conversation in await session.scalars(query.order_by(Conversation.id).with_for_update()):
        await forget_semantic_memory(session, conversation)
    await delete_research_checkpoints(session, f"{user_id}:")
