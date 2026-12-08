"""Password hashing (PBKDF2-SHA256), JWT tokens and role-based access control."""
import base64
import datetime as dt
import hashlib
import hmac
import os
import re

import jwt
from fastapi import Depends, HTTPException, Request, status

from . import config
from .db import get_db

PBKDF2_ITER = 200_000
PASSWORD_RULE = re.compile(r'^(?=.*[a-z])(?=.*[A-Z])(?=.*\d)(?=.*[^A-Za-z0-9]).{8,64}$')
ROLES = ('ADMIN', 'COLLECTION_AGENCY', 'TRANSPORTER', 'RECYCLER', 'AUDITOR')


def hash_password(password):
    salt = os.urandom(16)
    dk = hashlib.pbkdf2_hmac('sha256', password.encode(), salt, PBKDF2_ITER)
    return f'pbkdf2_sha256${PBKDF2_ITER}${salt.hex()}${base64.b64encode(dk).decode()}'


def verify_password(password, stored):
    try:
        algo, iters, salt, digest = stored.split('$')
        if algo != 'pbkdf2_sha256':
            return False
        dk = hashlib.pbkdf2_hmac('sha256', password.encode(), bytes.fromhex(salt), int(iters))
        return hmac.compare_digest(base64.b64encode(dk).decode(), digest)
    except (ValueError, AttributeError):
        return False


def password_is_strong(password):
    return bool(PASSWORD_RULE.match(password or ''))


def create_token(user):
    now = dt.datetime.now(dt.timezone.utc)
    payload = {'sub': str(user['user_id']), 'role': user['role'], 'org': user['organization_id'],
               'iat': now, 'exp': now + dt.timedelta(minutes=config.JWT_EXPIRE_MINUTES)}
    return jwt.encode(payload, config.JWT_SECRET, algorithm='HS256')


def client_ip(request: Request):
    fwd = request.headers.get('x-forwarded-for')
    if fwd:
        return fwd.split(',')[0].strip()[:45]
    return request.client.host[:45] if request.client else None


def get_current_user(request: Request, db=Depends(get_db)):
    auth = request.headers.get('authorization', '')
    if not auth.lower().startswith('bearer '):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, 'Not authenticated')
    try:
        payload = jwt.decode(auth[7:], config.JWT_SECRET, algorithms=['HS256'])
    except jwt.ExpiredSignatureError:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, 'Session expired, please log in again')
    except jwt.InvalidTokenError:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, 'Invalid token')
    user = db.one('SELECT u.user_id, u.full_name, u.email, u.role, u.organization_id, u.is_active, '
                  'o.org_name, o.org_type, o.status AS org_status '
                  'FROM `USER` u LEFT JOIN ORGANIZATION o ON o.organization_id = u.organization_id '
                  'WHERE u.user_id = %s', (int(payload['sub']),))
    if not user or not user['is_active']:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, 'Account disabled')
    user['ip'] = client_ip(request)
    return user


def require_roles(*roles):
    def checker(user=Depends(get_current_user)):
        if user['role'] not in roles:
            raise HTTPException(status.HTTP_403_FORBIDDEN, f"Role {user['role']} is not allowed to do this")
        return user
    return checker


STAFF = ('ADMIN', 'AUDITOR')
