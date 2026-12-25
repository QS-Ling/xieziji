"""Account-bound multi-AI workbench access; documents stay machine-shared."""
import hashlib
import json
import os
import pathlib
import secrets
import threading
import time
import uuid


class AccessDenied(ValueError):
    pass


def digest(value):
    return hashlib.sha256(value.encode('utf8')).hexdigest()


def empty_draft(font_id):
    from backend.mcp_bridge import NUMBERS, GRID, HUMAN, ENUMS
    from backend.humanization import settings
    fields = {field: str(default) for field, default in (*NUMBERS.values(), *GRID.values())}
    fields.update({field: default for field, _, default in ENUMS.values()})
    fields.update(lineSizing='size', smartBalance=False, allowOverlap=False, gridDrawLines=False,
                  humanStrength='custom')
    for key, field in HUMAN.items():
        value = settings({})[key]
        fields[field] = value if type(value) is bool else str(value)
    return dict(layoutMode='notebook', pages=[''], fields=fields, font_mix=[dict(font_id=font_id, weight=100, scope='all')],
        modeDrafts={}, sourceIndex=0, outputIndex=0, selectedPreset='', selectedFontPreset='',
        previewValid=False, previewStale=False)


class Workbench:
    def __init__(self, jobs):
        self.root = pathlib.Path(jobs) / '.workbench'
        self.root.mkdir(exist_ok=True)
        self.file = self.root / 'access.json'
        self.lock = threading.RLock()
        self.attempts = []
        if self.file.exists():
            self.data = json.loads(self.file.read_text(encoding='utf8'))
        else:
            self.data = {}
        self.data.setdefault('profiles', {})
        self.data.setdefault('grants', {})
        self.data.setdefault('pairings', {})
        # Migrate legacy single pairing if present
        legacy_pair = self.data.pop('pairing', None)
        if isinstance(legacy_pair, dict) and legacy_pair.get('hash'):
            self.data['pairings'][legacy_pair['hash']] = legacy_pair
        # Clear legacy exclusive owner field so old slot lock no longer blocks anyone
        self.data['owner'] = None

    def save(self):
        temp = self.file.with_suffix('.tmp')
        with temp.open('w', encoding='utf8') as stream:
            json.dump(self.data, stream, ensure_ascii=False, allow_nan=False)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp, self.file)

    def _prune_pairings(self):
        now = time.time()
        pairings = self.data.setdefault('pairings', {})
        expired = [k for k, v in pairings.items() if not isinstance(v, dict) or v.get('expires', 0) < now]
        for k in expired:
            pairings.pop(k, None)

    def _account_user_id(self, account):
        return 'acct:' + account.strip()

    def grant(self, key):
        return self.data['grants'].get(digest(key)) if key else None

    def web_allowed(self, profile_key, account=''):
        if account:
            return True
        profile = self.data['profiles'].get(digest(profile_key)) if profile_key else None
        return bool(profile and profile.get('web_access'))

    def require(self, key, browser=False, account=''):
        if account and not key:
            return dict(user=self._account_user_id(account), name=account, account=account, role='browser')
        grant = self.grant(key)
        if not grant:
            raise AccessDenied('当前 AI 凭证无效或已断开，请在网页重新生成配对码连接')
        if browser and grant['role'] != 'browser':
            raise AccessDenied('此操作需在已登录的网页中执行')
        return grant

    def status(self, key='', account=''):
        account = (account or '').strip()
        grant = self.grant(key)
        ai_grants = [g for g in self.data['grants'].values() if g.get('role') == 'ai']
        active_accounts = sorted({g.get('name') or g.get('account') or '未知账户' for g in ai_grants})
        my_user = self._account_user_id(account) if account else (grant['user'] if grant else None)
        my_ai_count = sum(1 for g in ai_grants if my_user and g.get('user') == my_user)
        mine = bool(account or grant)
        owner_name = account or (grant.get('name') if grant else (active_accounts[0] if active_accounts else None))
        return dict(
            required=True,
            multi_ai=True,
            account=account or None,
            occupied=bool(ai_grants),
            mine=mine,
            owner_name=owner_name,
            session_id=my_user,
            role='browser' if account else (grant['role'] if grant else None),
            user_id=my_user,
            active_ai_count=len(ai_grants),
            my_ai_count=my_ai_count,
            active_accounts=active_accounts,
        )

    def new_grant(self, user, role, name='', account=''):
        key = secrets.token_urlsafe(32)
        self.data['grants'][digest(key)] = dict(
            user=user,
            role=role,
            name=name or account or user,
            account=account or name or '',
            created_at=time.time(),
        )
        return key

    def claim(self, name, profile_key='', role='browser', account=''):
        account = (account or '').strip()
        if role not in ('browser', 'ai'):
            raise ValueError('客户端类型无效')
        display_name = account or (name.strip() if isinstance(name, str) else '')
        if not 1 <= len(display_name) <= 40 or any(ord(c) < 32 for c in display_name):
            raise ValueError('请填写 1–40 字的使用者名称')
        if account:
            user_id = self._account_user_id(account)
            if not profile_key or digest(profile_key) not in self.data['profiles']:
                profile_key = secrets.token_urlsafe(32)
                self.data['profiles'][digest(profile_key)] = dict(user=user_id, name=display_name, web_access=True)
            key = self.new_grant(user_id, role, name=display_name, account=account)
            self.save()
            return dict(key=key, profile_key=profile_key, **self.status(key, account=account))
        profile = self.data['profiles'].get(digest(profile_key)) if profile_key else None
        if not profile:
            profile_key = secrets.token_urlsafe(32)
            profile = dict(user=uuid.uuid4().hex, name=display_name, web_access=role == 'browser')
            self.data['profiles'][digest(profile_key)] = profile
        else:
            profile['name'] = display_name
            if role == 'browser':
                profile['web_access'] = True
        key = self.new_grant(profile['user'], role, name=display_name)
        self.save()
        return dict(key=key, profile_key=profile_key, **self.status(key, account=account))

    def pair(self, key, kind='ai', account=''):
        account = (account or '').strip()
        if kind not in ('ai', 'browser'):
            raise ValueError('配对类型无效')
        if account:
            user_id = self._account_user_id(account)
            owner_name = account
        else:
            grant = self.require(key)
            user_id = grant['user']
            owner_name = grant.get('name') or '未命名用户'
        self._prune_pairings()
        code = secrets.token_hex(6).upper()
        expires = time.time() + 300
        self.data['pairings'][digest(code)] = dict(
            hash=digest(code),
            expires=expires,
            kind=kind,
            user=user_id,
            name=owner_name,
            account=account or owner_name,
        )
        self.save()
        return dict(code=code, expires_at=expires, kind=kind, account=owner_name)

    def redeem(self, code, expected_kind=None):
        now = time.time()
        self.attempts = [t for t in self.attempts if t > now - 60]
        if len(self.attempts) >= 20:
            raise AccessDenied('配对尝试过多，请一分钟后重试')
        self.attempts.append(now)
        self._prune_pairings()
        if not isinstance(code, str) or not code.strip():
            raise AccessDenied('配对码无效、已使用或已过期，请重新生成')
        code_hash = digest(code.strip().upper())
        pair = self.data['pairings'].get(code_hash)
        if not pair or pair.get('expires', 0) < now:
            raise AccessDenied('配对码无效、已使用或已过期，请重新生成')
        kind = pair['kind']
        if expected_kind and kind != expected_kind:
            raise AccessDenied('配对码用途不符，请生成用于 ' + expected_kind + ' 的配对码')
        user = pair['user']
        name = pair.get('name') or pair.get('account') or '未知账户'
        account = pair.get('account') or name
        key = self.new_grant(user, kind, name=name, account=account)
        self.data['pairings'].pop(code_hash, None)
        profile_key = secrets.token_urlsafe(32)
        self.data['profiles'][digest(profile_key)] = dict(user=user, name=name, web_access=kind == 'browser')
        self.save()
        result = dict(key=key, profile_key=profile_key, **self.status(key, account=account if kind == 'browser' else ''))
        return result

    def release(self, key, profile_key='', account=''):
        account = (account or '').strip()
        target_user = None
        if account:
            target_user = self._account_user_id(account)
        else:
            grant = self.grant(key)
            if grant:
                target_user = grant['user']
            elif profile_key:
                profile = self.data['profiles'].get(digest(profile_key))
                if profile:
                    target_user = profile['user']
        if not target_user:
            return self.status(account=account)
        # Only revoke grants & pending pairings belonging to THIS account/user
        self.data['grants'] = {
            h: g for h, g in self.data['grants'].items()
            if g.get('user') != target_user
        }
        self.data['pairings'] = {
            h: p for h, p in self.data.get('pairings', {}).items()
            if p.get('user') != target_user
        }
        self.save()
        return self.status(account=account)

    def library(self, key):
        directory = self.root / 'library'
        directory.mkdir(parents=True, exist_ok=True)
        return directory

    def list_documents(self, key):
        records = [json.loads(p.read_text(encoding='utf8')) for p in self.library(key).glob('*.json')]
        return dict(documents=[dict(id=r['id'], title=r['title'], saved_at=r['saved_at'],
                                    source_pages=len(r['workspace']['draft']['pages']))
                               for r in sorted(records, key=lambda r: r['saved_at'], reverse=True)])

    def snapshot(self, key, workspace, title=''):
        if not isinstance(title, str) or len(title) > 80:
            raise ValueError('文档名称最多 80 字')
        record = dict(id=uuid.uuid4().hex, title=title.strip() or '未命名文档',
                      saved_at=time.time(), workspace=workspace)
        path = self.library(key) / (record['id'] + '.json')
        temp = path.with_suffix('.tmp')
        temp.write_text(json.dumps(record, ensure_ascii=False, allow_nan=False), encoding='utf8')
        os.replace(temp, path)
        return dict(id=record['id'], title=record['title'], saved_at=record['saved_at'])

    def read_document(self, key, document_id):
        if not isinstance(document_id, str) or len(document_id) != 32 or any(c not in '0123456789abcdef' for c in document_id):
            raise ValueError('文档编号无效')
        path = self.library(key) / (document_id + '.json')
        if not path.exists():
            raise AccessDenied('找不到本机共享文档，请刷新文档列表')
        return json.loads(path.read_text(encoding='utf8'))

