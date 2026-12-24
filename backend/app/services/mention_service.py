from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.repositories import mention_repository
from app.schemas.mention import MentionInput


def search_mention_targets(
    db: Session,
    q: str = "",
    current_user_id: int | None = None,
    limit: int = 10,
    allow_all: bool = True,
) -> list[dict]:
    query = q.strip()
    query_lower = query.lower()
    safe_limit = max(1, min(limit, 50))

    results: list[dict] = []

    if allow_all and (
        not query
        or "all".startswith(query_lower)
        or "전체".startswith(query)
    ):
        results.append(
            {
                "target_type": "ALL",
                "target_id": None,
                "label": "all",
                "department_name": None,
            }
        )

    remaining = safe_limit - len(results)
    if remaining <= 0:
        return results

    user_rows = mention_repository.search_active_users(
        db=db,
        query=query,
        exclude_user_id=current_user_id,
        limit=remaining,
    )

    for user_id, user_name, department_name in user_rows:
        results.append(
            {
                "target_type": "USER",
                "target_id": user_id,
                "label": user_name,
                "department_name": department_name,
            }
        )

    remaining = safe_limit - len(results)
    if remaining <= 0:
        return results

    departments = mention_repository.search_active_departments(
        db=db,
        query=query,
        limit=remaining,
    )

    for department in departments:
        results.append(
            {
                "target_type": "DEPARTMENT",
                "target_id": department.id,
                "label": department.name,
                "department_name": None,
            }
        )

    return results[:safe_limit]


def deduplicate_mentions(
    mentions: list[MentionInput],
) -> list[MentionInput]:
    seen: set[tuple[str, int | None]] = set()
    unique: list[MentionInput] = []

    for mention in mentions:
        key = (mention.target_type, mention.target_id)
        if key not in seen:
            seen.add(key)
            unique.append(mention)

    return unique


def resolve_mention_recipients(
    db: Session,
    author_id: int,
    mentions: list[MentionInput],
    allow_all: bool = True,
) -> list[int]:
    if not mentions:
        return []

    unique_mentions = deduplicate_mentions(mentions)
    recipient_ids: set[int] = set()

    for mention in unique_mentions:
        if mention.target_type == "USER":
            if mention.target_id is None:
                raise HTTPException(
                    status_code=400,
                    detail="USER 멘션에는 target_id가 필요합니다.",
                )

            user = mention_repository.find_user_by_id(
                db=db,
                user_id=mention.target_id,
            )

            if user is None:
                raise HTTPException(
                    status_code=400,
                    detail=f"존재하지 않는 사용자입니다: {mention.target_id}",
                )

            if user.is_active:
                recipient_ids.add(user.id)

        elif mention.target_type == "DEPARTMENT":
            if mention.target_id is None:
                raise HTTPException(
                    status_code=400,
                    detail="DEPARTMENT 멘션에는 target_id가 필요합니다.",
                )

            department = mention_repository.find_department_by_id(
                db=db,
                department_id=mention.target_id,
            )

            if department is None:
                raise HTTPException(
                    status_code=400,
                    detail=f"존재하지 않는 부서입니다: {mention.target_id}",
                )

            if department.is_active:
                dept_user_ids = (
                    mention_repository.find_active_user_ids_by_department_id(
                        db=db,
                        department_id=department.id,
                    )
                )
                recipient_ids.update(dept_user_ids)

        elif mention.target_type == "ALL":
            if not allow_all:
                raise HTTPException(
                    status_code=403,
                    detail="전체(@all) 멘션은 관리자만 사용할 수 있습니다.",
                )

            if mention.target_id is not None:
                raise HTTPException(
                    status_code=400,
                    detail="ALL 멘션에는 target_id를 지정할 수 없습니다.",
                )

            all_user_ids = mention_repository.find_all_active_user_ids(db=db)
            recipient_ids.update(all_user_ids)

        else:
            raise HTTPException(
                status_code=400,
                detail=f"지원하지 않는 멘션 유형입니다: {mention.target_type}",
            )

    recipient_ids.discard(author_id)

    return sorted(recipient_ids)
