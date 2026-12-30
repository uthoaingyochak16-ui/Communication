from sqlalchemy.orm import Session

from . import models


def device_group_context(
    db: Session, project_id: str
) -> tuple[dict[str, str], dict[str, list[str]]]:
    approved_devices = {
        row.device_id
        for row in db.query(models.RegistrationDeviceApproval.device_id)
        .filter(models.RegistrationDeviceApproval.project_id == project_id)
        .all()
    }
    pending_devices = {
        row.device_id
        for row in db.query(models.Registration.device_id)
        .filter(
            models.Registration.project_id == project_id,
            models.Registration.device_review_pending.is_(True),
            models.Registration.device_id.isnot(None),
        )
        .distinct()
        .all()
    }
    review_devices = approved_devices | pending_devices
    if not review_devices:
        return {}, {}

    registrations = db.query(
        models.Registration.device_id,
        models.Registration.reg_id,
    ).filter(
        models.Registration.project_id == project_id,
        models.Registration.device_id.isnot(None),
        models.Registration.device_id.in_(review_devices),
    )
    registrations = registrations.order_by(
        models.Registration.created_at.asc(),
        models.Registration.id.asc(),
    ).all()

    devices = []
    serials: dict[str, list[str]] = {}
    for row in registrations:
        if row.device_id not in serials:
            devices.append(row.device_id)
            serials[row.device_id] = []
        serials[row.device_id].append(row.reg_id)

    colors = {}
    for index, device_id in enumerate(devices):
        hue = (index * 137.507764) % 360
        saturation = (76, 68, 82, 72)[index % 4]
        lightness = (88, 83, 91, 86)[(index // 4) % 4]
        colors[device_id] = f"hsl({hue:.3f} {saturation}% {lightness}%)"
    return colors, serials
