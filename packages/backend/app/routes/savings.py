"""Routes for goal-based savings tracking."""

from datetime import date, datetime, timezone

from flask import Blueprint, jsonify, request
from flask_jwt_extended import jwt_required, get_jwt_identity

from ..extensions import db
from ..models import SavingsGoal, SavingsMilestone, SavingsContribution

bp = Blueprint("savings", __name__)


def _goal_to_dict(g: SavingsGoal) -> dict:
    target = float(g.target_amount)
    current = float(g.current_amount)
    progress_pct = round(current / target * 100, 1) if target > 0 else 0.0
    milestones = SavingsMilestone.query.filter_by(goal_id=g.id).order_by(
        SavingsMilestone.target_pct
    ).all()
    return {
        "id": g.id,
        "name": g.name,
        "target_amount": target,
        "current_amount": current,
        "currency": g.currency,
        "progress_pct": progress_pct,
        "target_date": g.target_date.isoformat() if g.target_date else None,
        "achieved": g.achieved,
        "created_at": g.created_at.isoformat(),
        "milestones": [
            {
                "id": m.id,
                "name": m.name,
                "target_pct": m.target_pct,
                "reached": m.reached,
                "reached_at": m.reached_at.isoformat() if m.reached_at else None,
            }
            for m in milestones
        ],
    }


# ---------------------------------------------------------------------------
# Goals CRUD
# ---------------------------------------------------------------------------

@bp.post("")
@jwt_required()
def create_goal():
    uid = int(get_jwt_identity())
    data = request.get_json() or {}
    name = data.get("name")
    target_amount = data.get("target_amount")
    if not name or not target_amount:
        return jsonify(error="name and target_amount are required"), 400

    target_date = None
    if data.get("target_date"):
        try:
            target_date = date.fromisoformat(data["target_date"])
        except ValueError:
            return jsonify(error="invalid target_date format"), 400

    goal = SavingsGoal(
        user_id=uid,
        name=name,
        target_amount=target_amount,
        currency=data.get("currency", "INR"),
        target_date=target_date,
    )
    db.session.add(goal)
    db.session.flush()

    # Auto-create default milestones at 25%, 50%, 75%, 100%
    for pct in (25, 50, 75, 100):
        ms = SavingsMilestone(
            goal_id=goal.id, name=f"{pct}% milestone", target_pct=pct
        )
        db.session.add(ms)

    db.session.commit()
    return jsonify(_goal_to_dict(goal)), 201


@bp.get("")
@jwt_required()
def list_goals():
    uid = int(get_jwt_identity())
    goals = SavingsGoal.query.filter_by(user_id=uid).order_by(
        SavingsGoal.created_at.desc()
    ).all()
    return jsonify(goals=[_goal_to_dict(g) for g in goals])


@bp.get("/<int:gid>")
@jwt_required()
def get_goal(gid: int):
    uid = int(get_jwt_identity())
    goal = SavingsGoal.query.filter_by(id=gid, user_id=uid).first()
    if not goal:
        return jsonify(error="goal not found"), 404
    return jsonify(_goal_to_dict(goal))


@bp.delete("/<int:gid>")
@jwt_required()
def delete_goal(gid: int):
    uid = int(get_jwt_identity())
    goal = SavingsGoal.query.filter_by(id=gid, user_id=uid).first()
    if not goal:
        return jsonify(error="goal not found"), 404
    SavingsContribution.query.filter_by(goal_id=gid).delete()
    SavingsMilestone.query.filter_by(goal_id=gid).delete()
    db.session.delete(goal)
    db.session.commit()
    return jsonify(message="goal deleted")


# ---------------------------------------------------------------------------
# Contributions
# ---------------------------------------------------------------------------

@bp.post("/<int:gid>/contribute")
@jwt_required()
def contribute(gid: int):
    uid = int(get_jwt_identity())
    goal = SavingsGoal.query.filter_by(id=gid, user_id=uid).first()
    if not goal:
        return jsonify(error="goal not found"), 404

    data = request.get_json() or {}
    amount = data.get("amount")
    if not amount or float(amount) <= 0:
        return jsonify(error="positive amount is required"), 400

    contribution = SavingsContribution(
        goal_id=gid, amount=amount, notes=data.get("notes")
    )
    db.session.add(contribution)

    goal.current_amount = float(goal.current_amount) + float(amount)

    # Check milestones
    progress_pct = (
        float(goal.current_amount) / float(goal.target_amount) * 100
        if float(goal.target_amount) > 0
        else 0
    )
    milestones = SavingsMilestone.query.filter_by(goal_id=gid, reached=False).all()
    newly_reached = []
    for ms in milestones:
        if progress_pct >= ms.target_pct:
            ms.reached = True
            ms.reached_at = datetime.now(timezone.utc)
            newly_reached.append(ms.name)

    # Mark goal as achieved if 100%
    if progress_pct >= 100:
        goal.achieved = True

    db.session.commit()

    return jsonify(
        current_amount=float(goal.current_amount),
        progress_pct=round(progress_pct, 1),
        achieved=goal.achieved,
        milestones_reached=newly_reached,
    )


@bp.get("/<int:gid>/contributions")
@jwt_required()
def list_contributions(gid: int):
    uid = int(get_jwt_identity())
    goal = SavingsGoal.query.filter_by(id=gid, user_id=uid).first()
    if not goal:
        return jsonify(error="goal not found"), 404

    contributions = (
        SavingsContribution.query.filter_by(goal_id=gid)
        .order_by(SavingsContribution.created_at.desc())
        .all()
    )
    return jsonify(
        contributions=[
            {
                "id": c.id,
                "amount": float(c.amount),
                "notes": c.notes,
                "created_at": c.created_at.isoformat(),
            }
            for c in contributions
        ]
    )
