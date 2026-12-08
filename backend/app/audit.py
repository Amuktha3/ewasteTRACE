import datetime as dt


def now():
    return dt.datetime.now().replace(microsecond=0)


def log(db, user_id, action, entity_type, entity_id=None, old=None, new=None, ip=None):
    db.insert('AUDIT_LOG', dict(user_id=user_id, action=action, entity_type=entity_type,
                                entity_id=None if entity_id is None else str(entity_id),
                                old_value=old, new_value=new, ip_address=ip, logged_at=now()))
