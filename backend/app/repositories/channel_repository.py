from sqlalchemy import and_, case, func, or_, select, tuple_
from sqlalchemy.orm import Session, aliased

from app.models.channel import Channel
from app.models.channel_member import ChannelMember
from app.models.code_group import CodeGroup
from app.models.common_code import CommonCode
from app.models.department import Department
from app.models.message import Message
from app.models.user import User


def find_common_code(
    db: Session,
    group_code: str,
    code: str,
) -> CommonCode | None:
    stmt = (
        select(CommonCode)
        .join(CodeGroup, CodeGroup.id == CommonCode.group_id)
        .where(
            CodeGroup.code == group_code,
            CodeGroup.is_active.is_(True),
            CommonCode.code == code,
            CommonCode.is_active.is_(True),
        )
    )
    return db.scalar(stmt)


def find_active_user_by_id(
    db: Session,
    user_id: int,
) -> User | None:
    stmt = select(User).where(
        User.id == user_id,
        User.is_active.is_(True),
    )
    return db.scalar(stmt)


def add_channel(db: Session, channel: Channel) -> Channel:
    db.add(channel)
    db.flush()
    return channel


def add_channel_member(
    db: Session,
    member: ChannelMember,
) -> ChannelMember:
    db.add(member)
    db.flush()
    return member


def find_active_channel_with_type(
    db: Session,
    channel_id: int,
):
    stmt = (
        select(
            Channel,
            CommonCode.code.label("channel_type"),
            CommonCode.name.label("channel_type_name"),
        )
        .join(CommonCode, CommonCode.id == Channel.channel_type_id)
        .where(
            Channel.id == channel_id,
            Channel.is_active.is_(True),
        )
    )
    return db.execute(stmt).first()


def find_active_channel_for_update(
    db: Session,
    channel_id: int,
) -> Channel | None:
    stmt = (
        select(Channel)
        .where(
            Channel.id == channel_id,
            Channel.is_active.is_(True),
        )
        .with_for_update()
    )
    return db.scalar(stmt)


def find_active_channel_for_share(
    db: Session,
    channel_id: int,
) -> Channel | None:
    stmt = (
        select(Channel)
        .where(
            Channel.id == channel_id,
            Channel.is_active.is_(True),
        )
        .with_for_update(read=True)
    )
    return db.scalar(stmt)


def find_active_member_for_share(
    db: Session,
    channel_id: int,
    user_id: int,
) -> ChannelMember | None:
    stmt = (
        select(ChannelMember)
        .where(
            ChannelMember.channel_id == channel_id,
            ChannelMember.user_id == user_id,
            ChannelMember.is_active.is_(True),
        )
        .with_for_update(read=True)
    )
    return db.scalar(stmt)


def find_active_member_for_update(
    db: Session,
    channel_id: int,
    user_id: int,
) -> ChannelMember | None:
    stmt = (
        select(ChannelMember)
        .where(
            ChannelMember.channel_id == channel_id,
            ChannelMember.user_id == user_id,
            ChannelMember.is_active.is_(True),
        )
        .with_for_update()
    )
    return db.scalar(stmt)


def find_common_code_by_id(
    db: Session,
    code_id: int,
) -> CommonCode | None:
    return db.get(CommonCode, code_id)


def count_active_members(
    db: Session,
    channel_id: int,
) -> int:
    stmt = select(func.count(ChannelMember.id)).where(
        ChannelMember.channel_id == channel_id,
        ChannelMember.is_active.is_(True),
    )
    return int(db.scalar(stmt) or 0)


def find_active_member_user_ids(
    db: Session,
    channel_id: int,
) -> list[int]:
    """
    활성 채널 + 활성 멤버십 + 활성 사용자 조건을 모두 만족하는
    수신 권한자 user_id 목록을 조회한다.
    """
    stmt = (
        select(ChannelMember.user_id)
        .join(Channel, Channel.id == ChannelMember.channel_id)
        .join(User, User.id == ChannelMember.user_id)
        .where(
            Channel.id == channel_id,
            Channel.is_active.is_(True),
            ChannelMember.is_active.is_(True),
            User.is_active.is_(True),
        )
    )
    return [int(uid) for uid in db.scalars(stmt).all()]


def count_unread_messages_for_member(
    db: Session,
    channel_id: int,
    viewer_id: int,
) -> int:
    member_stmt = select(ChannelMember).where(
        ChannelMember.channel_id == channel_id,
        ChannelMember.user_id == viewer_id,
        ChannelMember.is_active.is_(True),
    )
    member = db.scalar(member_stmt)
    if member is None:
        return 0

    stmt = select(func.count(Message.id)).where(
        Message.channel_id == channel_id,
        Message.parent_message_id.is_(None),
        Message.is_active.is_(True),
        Message.is_deleted.is_(False),
        Message.sender_id != viewer_id,
    )

    if member.last_read_message_id is not None:
        last_read_msg = db.get(Message, member.last_read_message_id)
        if last_read_msg is not None and last_read_msg.channel_id == channel_id:
            stmt = stmt.where(
                tuple_(Message.created_at, Message.id)
                > (last_read_msg.created_at, last_read_msg.id)
            )

    return int(db.scalar(stmt) or 0)


def find_active_member_with_role(
    db: Session,
    channel_id: int,
    user_id: int,
):
    stmt = (
        select(
            ChannelMember,
            CommonCode.code.label("role_code"),
            CommonCode.name.label("role_name"),
        )
        .join(CommonCode, CommonCode.id == ChannelMember.role_id)
        .where(
            ChannelMember.channel_id == channel_id,
            ChannelMember.user_id == user_id,
            ChannelMember.is_active.is_(True),
        )
    )
    return db.execute(stmt).first()


def find_member_any_state_for_update(
    db: Session,
    channel_id: int,
    user_id: int,
) -> ChannelMember | None:
    stmt = (
        select(ChannelMember)
        .where(
            ChannelMember.channel_id == channel_id,
            ChannelMember.user_id == user_id,
        )
        .with_for_update()
    )
    return db.scalar(stmt)


def find_active_members_for_update(
    db: Session,
    channel_id: int,
):
    stmt = (
        select(
            ChannelMember,
            CommonCode.code.label("role_code"),
        )
        .join(CommonCode, CommonCode.id == ChannelMember.role_id)
        .where(
            ChannelMember.channel_id == channel_id,
            ChannelMember.is_active.is_(True),
        )
        .order_by(ChannelMember.id.asc())
        .with_for_update(of=ChannelMember)
    )
    return db.execute(stmt).all()


def find_visible_channels(
    db: Session,
    viewer_id: int,
    channel_type_code: str | None = None,
    joined_only: bool = False,
    include_archived: bool = False,
):
    type_code = aliased(CommonCode)
    my_member = aliased(ChannelMember)
    my_role_code = aliased(CommonCode)
    last_read_msg = aliased(Message)
    unread_msg = aliased(Message)

    member_count_subq = (
        select(
            ChannelMember.channel_id.label("channel_id"),
            func.count(ChannelMember.id).label("member_count"),
        )
        .where(ChannelMember.is_active.is_(True))
        .group_by(ChannelMember.channel_id)
        .subquery()
    )

    unread_count_subq = (
        select(func.count(unread_msg.id))
        .where(
            unread_msg.channel_id == Channel.id,
            unread_msg.parent_message_id.is_(None),
            unread_msg.is_active.is_(True),
            unread_msg.is_deleted.is_(False),
            unread_msg.sender_id != viewer_id,
            or_(
                my_member.last_read_message_id.is_(None),
                tuple_(unread_msg.created_at, unread_msg.id)
                > tuple_(last_read_msg.created_at, last_read_msg.id),
            ),
        )
        .correlate(Channel, my_member, last_read_msg)
        .scalar_subquery()
    )

    unread_count_col = case(
        (my_member.id.is_(None), 0),
        else_=func.coalesce(unread_count_subq, 0),
    ).label("unread_count")

    stmt = (
        select(
            Channel,
            type_code.code.label("channel_type"),
            type_code.name.label("channel_type_name"),
            func.coalesce(member_count_subq.c.member_count, 0).label("member_count"),
            my_member.id.label("my_member_id"),
            my_role_code.code.label("my_role"),
            my_member.last_read_message_id.label("last_read_message_id"),
            unread_count_col,
        )
        .join(type_code, type_code.id == Channel.channel_type_id)
        .outerjoin(
            member_count_subq,
            member_count_subq.c.channel_id == Channel.id,
        )
        .outerjoin(
            my_member,
            and_(
                my_member.channel_id == Channel.id,
                my_member.user_id == viewer_id,
                my_member.is_active.is_(True),
            ),
        )
        .outerjoin(
            my_role_code,
            my_role_code.id == my_member.role_id,
        )
        .outerjoin(
            last_read_msg,
            last_read_msg.id == my_member.last_read_message_id,
        )
        .where(Channel.is_active.is_(True))
    )

    if not include_archived:
        stmt = stmt.where(Channel.is_archived.is_(False))

    if channel_type_code is not None:
        stmt = stmt.where(type_code.code == channel_type_code)

    if joined_only:
        stmt = stmt.where(my_member.id.is_not(None))
    else:
        stmt = stmt.where(
            or_(
                type_code.code == "PUBLIC",
                my_member.id.is_not(None),
            )
        )

    stmt = stmt.order_by(Channel.created_at.desc(), Channel.id.desc())
    return db.execute(stmt).all()


def find_active_member_rows(
    db: Session,
    channel_id: int,
):
    role_code = aliased(CommonCode)

    stmt = (
        select(
            ChannelMember,
            User.name.label("user_name"),
            User.employee_no.label("employee_no"),
            Department.name.label("department_name"),
            role_code.code.label("role"),
            role_code.name.label("role_name"),
        )
        .join(User, User.id == ChannelMember.user_id)
        .outerjoin(Department, Department.id == User.department_id)
        .join(role_code, role_code.id == ChannelMember.role_id)
        .where(
            ChannelMember.channel_id == channel_id,
            ChannelMember.is_active.is_(True),
        )
        .order_by(
            role_code.sort_order.asc(),
            ChannelMember.joined_at.asc(),
            ChannelMember.id.asc(),
        )
    )
    return db.execute(stmt).all()
