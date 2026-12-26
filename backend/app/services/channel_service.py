from datetime import datetime

from fastapi import HTTPException, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.socketio_server import (
    emit_chat_read_updated_after_commit,
    remove_user_from_channel_rooms_after_commit,
)
from app.models.channel import Channel
from app.models.channel_member import ChannelMember
from app.repositories import channel_repository, message_repository
from app.schemas.channel import (
    ChannelCreate,
    ChannelMemberAddRequest,
    ChannelReadUpdateRequest,
)


SUPPORTED_CREATE_CHANNEL_TYPES = frozenset({"PUBLIC", "PRIVATE"})
MANAGER_CHANNEL_ROLES = frozenset({"OWNER", "ADMIN"})


def _normalize_code(value: str) -> str:
    return value.strip().upper()


def _serialize_channel(
    channel: Channel,
    channel_type: str,
    channel_type_name: str,
    member_count: int,
    is_member: bool,
    my_role: str | None,
    last_read_message_id: int | None = None,
    unread_count: int = 0,
) -> dict:
    return {
        "id": channel.id,
        "name": channel.name,
        "description": channel.description,
        "channel_type": channel_type,
        "channel_type_name": channel_type_name,
        "is_archived": channel.is_archived,
        "archived_at": channel.archived_at,
        "is_active": channel.is_active,
        "member_count": member_count,
        "is_member": is_member,
        "my_role": my_role,
        "last_read_message_id": last_read_message_id,
        "unread_count": unread_count,
        "created_by": channel.created_by,
        "created_at": channel.created_at,
        "updated_at": channel.updated_at,
    }


def _serialize_member_row(row) -> dict:
    member, user_name, employee_no, department_name, role, role_name = row
    return {
        "id": member.id,
        "channel_id": member.channel_id,
        "user_id": member.user_id,
        "user_name": user_name,
        "employee_no": employee_no,
        "department_name": department_name,
        "role": role,
        "role_name": role_name,
        "joined_at": member.joined_at,
        "last_read_message_id": member.last_read_message_id,
        "last_read_at": member.last_read_at,
    }


def create_channel(
    db: Session,
    creator_id: int,
    request: ChannelCreate,
) -> dict:
    try:
        name = request.name.strip()
        if not name:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="채널 이름을 입력해주세요.",
            )

        normalized_type = _normalize_code(request.channel_type)
        if normalized_type not in SUPPORTED_CREATE_CHANNEL_TYPES:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="현재 PUBLIC 또는 PRIVATE 채널만 생성할 수 있습니다.",
            )

        channel_type_code = channel_repository.find_common_code(
            db, "CHANNEL_TYPE", normalized_type
        )
        owner_role = channel_repository.find_common_code(
            db, "CHANNEL_ROLE", "OWNER"
        )
        member_role = channel_repository.find_common_code(
            db, "CHANNEL_ROLE", "MEMBER"
        )

        if channel_type_code is None or owner_role is None or member_role is None:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="채팅 공통코드가 초기화되지 않았습니다.",
            )

        now = datetime.now()
        channel = Channel(
            name=name,
            description=(
                request.description.strip()
                if request.description and request.description.strip()
                else None
            ),
            channel_type_id=channel_type_code.id,
            is_archived=False,
            archived_at=None,
            is_active=True,
            created_by=creator_id,
            created_at=now,
            updated_by=creator_id,
            updated_at=now,
        )
        channel_repository.add_channel(db, channel)

        owner_member = ChannelMember(
            channel_id=channel.id,
            user_id=creator_id,
            role_id=owner_role.id,
            joined_at=now,
            left_at=None,
            last_read_message_id=None,
            last_read_at=None,
            is_active=True,
            created_by=creator_id,
            created_at=now,
            updated_by=creator_id,
            updated_at=now,
        )
        channel_repository.add_channel_member(db, owner_member)

        # 초기 초대 멤버(선택): 중복 제거 및 생성자 제외, 활성 사용자 검증
        added_count = 1
        seen_ids = {creator_id}
        for target_user_id in request.member_ids:
            if target_user_id in seen_ids:
                continue
            seen_ids.add(target_user_id)

            target_user = channel_repository.find_active_user_by_id(
                db, target_user_id
            )
            if target_user is None:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"유효하지 않거나 비활성화된 사용자입니다: {target_user_id}",
                )

            member = ChannelMember(
                channel_id=channel.id,
                user_id=target_user_id,
                role_id=member_role.id,
                joined_at=now,
                left_at=None,
                last_read_message_id=None,
                last_read_at=None,
                is_active=True,
                created_by=creator_id,
                created_at=now,
                updated_by=creator_id,
                updated_at=now,
            )
            channel_repository.add_channel_member(db, member)
            added_count += 1

        db.commit()
        db.refresh(channel)

        return _serialize_channel(
            channel=channel,
            channel_type=channel_type_code.code,
            channel_type_name=channel_type_code.name,
            member_count=added_count,
            is_member=True,
            my_role="OWNER",
        )

    except HTTPException:
        db.rollback()
        raise

    except Exception as e:
        db.rollback()
        print("CREATE CHANNEL ERROR:", repr(e))
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="채널 생성 처리 중 오류가 발생했습니다.",
        )


def get_channels(
    db: Session,
    viewer_id: int,
    channel_type: str | None = None,
    joined_only: bool = False,
    include_archived: bool = False,
) -> list[dict]:
    normalized_type: str | None = None
    if channel_type is not None:
        normalized_type = _normalize_code(channel_type)
        code_obj = channel_repository.find_common_code(
            db, "CHANNEL_TYPE", normalized_type
        )
        if code_obj is None:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"유효하지 않은 채널 유형입니다: {channel_type}",
            )

    rows = channel_repository.find_visible_channels(
        db=db,
        viewer_id=viewer_id,
        channel_type_code=normalized_type,
        joined_only=joined_only,
        include_archived=include_archived,
    )

    return [
        _serialize_channel(
            channel=channel,
            channel_type=ch_type,
            channel_type_name=ch_type_name,
            member_count=int(member_count),
            is_member=my_member_id is not None,
            my_role=my_role,
            last_read_message_id=last_read_message_id,
            unread_count=int(unread_count or 0),
        )
        for (
            channel,
            ch_type,
            ch_type_name,
            member_count,
            my_member_id,
            my_role,
            last_read_message_id,
            unread_count,
        ) in rows
    ]


def get_channel(
    db: Session,
    channel_id: int,
    viewer_id: int,
) -> dict:
    row = channel_repository.find_active_channel_with_type(db, channel_id)
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="채널을 찾을 수 없습니다.",
        )

    channel, ch_type, ch_type_name = row
    membership = channel_repository.find_active_member_with_role(
        db, channel_id, viewer_id
    )

    if ch_type != "PUBLIC" and membership is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="해당 비공개 채널에 접근 권한이 없습니다.",
        )

    member_count = channel_repository.count_active_members(db, channel_id)
    unread_count = (
        channel_repository.count_unread_messages_for_member(
            db, channel_id, viewer_id
        )
        if membership is not None
        else 0
    )
    return _serialize_channel(
        channel=channel,
        channel_type=ch_type,
        channel_type_name=ch_type_name,
        member_count=member_count,
        is_member=membership is not None,
        my_role=membership[1] if membership is not None else None,
        last_read_message_id=(
            membership[0].last_read_message_id if membership is not None else None
        ),
        unread_count=unread_count,
    )


def get_channel_members(
    db: Session,
    channel_id: int,
    viewer_id: int,
) -> list[dict]:
    row = channel_repository.find_active_channel_with_type(db, channel_id)
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="채널을 찾을 수 없습니다.",
        )

    _, ch_type, _ = row
    if ch_type != "PUBLIC":
        membership = channel_repository.find_active_member_with_role(
            db, channel_id, viewer_id
        )
        if membership is None:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="해당 비공개 채널의 멤버 목록을 조회할 권한이 없습니다.",
            )

    rows = channel_repository.find_active_member_rows(db, channel_id)
    return [_serialize_member_row(item) for item in rows]


def add_channel_member(
    db: Session,
    channel_id: int,
    actor_id: int,
    request: ChannelMemberAddRequest,
) -> dict:
    """
    동시 가입 요청 제어:
      1. channels Row Lock (FOR UPDATE)
      2. channel_members 기존 레코드 조회 (FOR UPDATE, 탈퇴 후 재가입 포함)
      3. uq_channel_members_channel_user UNIQUE 제약조건으로 이중 방어
    """
    try:
        channel = channel_repository.find_active_channel_for_update(db, channel_id)
        if channel is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="채널을 찾을 수 없습니다.",
            )

        if channel.is_archived:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="보관된 채널에는 멤버를 추가할 수 없습니다.",
            )

        ch_type_obj = channel_repository.find_common_code_by_id(
            db, channel.channel_type_id
        )
        ch_type = ch_type_obj.code if ch_type_obj is not None else ""

        target_user_id = (
            request.user_id if request.user_id is not None else actor_id
        )
        requested_role = _normalize_code(request.role)

        if requested_role not in {"ADMIN", "MEMBER"}:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="추가할 멤버 역할은 ADMIN 또는 MEMBER만 지정할 수 있습니다.",
            )

        actor_membership = channel_repository.find_active_member_with_role(
            db, channel_id, actor_id
        )
        actor_role = actor_membership[1] if actor_membership is not None else None

        is_self_join = target_user_id == actor_id

        if is_self_join:
            if ch_type != "PUBLIC":
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="비공개 채널은 초대를 통해서만 참여할 수 있습니다.",
                )
            if requested_role != "MEMBER":
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="공개 채널 셀프 참여 시에는 MEMBER 역할만 허용됩니다.",
                )
        else:
            if actor_role not in MANAGER_CHANNEL_ROLES:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="채널 소유자 또는 관리자만 다른 사용자를 초대할 수 있습니다.",
                )
            if requested_role == "ADMIN" and actor_role != "OWNER":
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="관리자(ADMIN) 역할 부여는 채널 소유자만 가능합니다.",
                )

        target_user = channel_repository.find_active_user_by_id(
            db, target_user_id
        )
        if target_user is None:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="유효하지 않거나 비활성화된 사용자입니다.",
            )

        role_code_obj = channel_repository.find_common_code(
            db, "CHANNEL_ROLE", requested_role
        )
        if role_code_obj is None:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="채널 역할 공통코드를 찾을 수 없습니다.",
            )

        existing = channel_repository.find_member_any_state_for_update(
            db, channel_id, target_user_id
        )

        now = datetime.now()
        if existing is not None:
            if existing.is_active:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="이미 채널에 참여 중인 사용자입니다.",
                )
            # 탈퇴 후 재가입: 기존 레코드 재활성화
            existing.is_active = True
            existing.role_id = role_code_obj.id
            existing.joined_at = now
            existing.left_at = None
            existing.updated_by = actor_id
            existing.updated_at = now
            db.flush()
        else:
            member = ChannelMember(
                channel_id=channel_id,
                user_id=target_user_id,
                role_id=role_code_obj.id,
                joined_at=now,
                left_at=None,
                last_read_message_id=None,
                last_read_at=None,
                is_active=True,
                created_by=actor_id,
                created_at=now,
                updated_by=actor_id,
                updated_at=now,
            )
            channel_repository.add_channel_member(db, member)

        db.commit()

        rows = channel_repository.find_active_member_rows(db, channel_id)
        target_row = next(
            (item for item in rows if item[0].user_id == target_user_id),
            None,
        )
        if target_row is None:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="추가된 멤버 정보를 조회할 수 없습니다.",
            )

        return _serialize_member_row(target_row)

    except HTTPException:
        db.rollback()
        raise

    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="이미 채널에 참여 중인 사용자입니다.",
        )

    except Exception as e:
        db.rollback()
        print("ADD CHANNEL MEMBER ERROR:", repr(e))
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="채널 멤버 추가 중 오류가 발생했습니다.",
        )


def remove_channel_member(
    db: Session,
    channel_id: int,
    actor_id: int,
    target_user_id: int,
) -> dict:
    try:
        channel = channel_repository.find_active_channel_for_update(db, channel_id)
        if channel is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="채널을 찾을 수 없습니다.",
            )

        if channel.is_archived:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="보관된 채널의 멤버는 변경할 수 없습니다.",
            )

        active_members = channel_repository.find_active_members_for_update(
            db, channel_id
        )

        actor_entry = next(
            ((m, r) for m, r in active_members if m.user_id == actor_id),
            None,
        )
        if actor_entry is None:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="채널 멤버만 탈퇴 또는 멤버 관리를 수행할 수 있습니다.",
            )
        _, actor_role = actor_entry

        target_entry = next(
            ((m, r) for m, r in active_members if m.user_id == target_user_id),
            None,
        )
        if target_entry is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="채널에 참여 중인 대상 멤버를 찾을 수 없습니다.",
            )
        target_member, target_role = target_entry

        is_self_leave = actor_id == target_user_id

        if is_self_leave:
            if actor_role in MANAGER_CHANNEL_ROLES:
                other_members = [
                    (m, r) for m, r in active_members if m.user_id != actor_id
                ]
                other_managers = [
                    (m, r)
                    for m, r in other_members
                    if r in MANAGER_CHANNEL_ROLES
                ]
                if len(other_members) > 0 and len(other_managers) == 0:
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail=(
                            "채널에 다른 멤버가 남아 있어 유일한 관리자는 탈퇴할 수 없습니다. "
                            "다른 멤버에게 관리자 권한을 부여한 후 탈퇴해주세요."
                        ),
                    )
        else:
            if actor_role not in MANAGER_CHANNEL_ROLES:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="채널 소유자 또는 관리자만 다른 멤버를 내보낼 수 있습니다.",
                )
            if target_role == "OWNER":
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="채널 소유자는 내보낼 수 없습니다.",
                )
            if actor_role == "ADMIN" and target_role == "ADMIN":
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="관리자는 다른 관리자를 내보낼 수 없습니다.",
                )

        now = datetime.now()
        target_member.is_active = False
        target_member.left_at = now
        target_member.updated_by = actor_id
        target_member.updated_at = now

        # 마지막 1인 탈퇴 시 관리자 없는 채널이 되는 것을 방지하기 위해 자동 보관 처리
        remaining_active_count = len(active_members) - 1
        channel_archived = False
        if remaining_active_count == 0:
            channel.is_archived = True
            channel.archived_at = now
            channel.updated_by = actor_id
            channel.updated_at = now
            channel_archived = True

        db.commit()

        response = {
            "channel_id": channel_id,
            "user_id": target_user_id,
            "removed": True,
            "left_at": now,
            "channel_archived": channel_archived,
        }

    except HTTPException:
        db.rollback()
        raise

    except Exception as e:
        db.rollback()
        print("REMOVE CHANNEL MEMBER ERROR:", repr(e))
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="채널 멤버 탈퇴/제거 중 오류가 발생했습니다.",
        )

    # DB commit 이후 해당 사용자의 모든 Socket 세션에서 채널 Room 제거
    remove_user_from_channel_rooms_after_commit(channel_id, target_user_id)
    return response


def update_read_position(
    db: Session,
    channel_id: int,
    user_id: int,
    request: ChannelReadUpdateRequest,
) -> dict:
    """
    동시 읽음 위치 갱신 및 역행 방지:
      1. channels (FOR SHARE) -> channel_members (FOR UPDATE) 일관된 락 순서
      2. 동일 채널 내 활성 메시지인지 검증
      3. (created_at, id) 튜플 비교로 기존 읽음 위치보다 최신인 경우에만 전진 갱신
    """
    try:
        channel = channel_repository.find_active_channel_for_share(
            db, channel_id
        )
        if channel is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="채널을 찾을 수 없습니다.",
            )

        member = channel_repository.find_active_member_for_update(
            db, channel_id, user_id
        )
        if member is None:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="채널에 참여한 멤버만 읽음 위치를 갱신할 수 있습니다.",
            )

        target_message = message_repository.find_active_message_in_channel(
            db=db,
            channel_id=channel_id,
            message_id=request.message_id,
        )
        if target_message is None:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="현재 채널에 존재하는 메시지만 읽음 위치로 지정할 수 있습니다.",
            )
        if target_message.parent_message_id is not None:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="스레드 답글은 일반 채널 읽음 위치로 지정할 수 없습니다.",
            )

        should_advance = True
        if member.last_read_message_id is not None:
            if member.last_read_message_id == target_message.id:
                should_advance = False
            else:
                current_read_msg = (
                    message_repository.find_active_message_in_channel(
                        db=db,
                        channel_id=channel_id,
                        message_id=member.last_read_message_id,
                    )
                )
                if current_read_msg is not None and (
                    (target_message.created_at, target_message.id)
                    <= (current_read_msg.created_at, current_read_msg.id)
                ):
                    should_advance = False

        now = datetime.now()
        if should_advance:
            member.last_read_message_id = target_message.id
            member.last_read_at = now
            member.updated_by = user_id
            member.updated_at = now
            db.commit()
            db.refresh(member)
            result = {
                "channel_id": channel_id,
                "user_id": user_id,
                "last_read_message_id": member.last_read_message_id,
                "last_read_at": member.last_read_at,
                "updated": True,
            }
        else:
            db.commit()
            result = {
                "channel_id": channel_id,
                "user_id": user_id,
                "last_read_message_id": member.last_read_message_id,
                "last_read_at": member.last_read_at or now,
                "updated": False,
            }

    except HTTPException:
        db.rollback()
        raise

    except Exception as e:
        db.rollback()
        print("UPDATE READ POSITION ERROR:", repr(e))
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="읽음 위치 갱신 중 오류가 발생했습니다.",
        )

    if result["updated"] and result["last_read_message_id"] is not None:
        emit_chat_read_updated_after_commit(
            user_id=user_id,
            channel_id=channel_id,
            last_read_message_id=result["last_read_message_id"],
        )

    return result
