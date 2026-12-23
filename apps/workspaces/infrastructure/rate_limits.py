from django.conf import settings
from django.utils.crypto import salted_hmac
from redis import Redis
from redis.exceptions import RedisError

from apps.workspaces.application.ports import Admission, Unavailable
from modora.redis_admission import ADMIT


class WorkspaceAdmission:
    def __init__(self, url, namespace):
        self.client = Redis.from_url(url, socket_connect_timeout=2, socket_timeout=2)
        self.namespace = namespace

    def admit(self, account_id, source):
        values = (("account", str(account_id)), ("source", source))
        keys = [
            f"{self.namespace}:{scope}:{salted_hmac('workspace.provision.limit', value).hexdigest()}"
            for scope, value in values
        ]
        args = [number for scope, _ in values for number in settings.WORKSPACE_CREATE_LIMITS[scope]]
        try:
            retry = int(self.client.eval(ADMIT, len(keys), *keys, *args))
        except RedisError as error:
            raise Unavailable from error
        return Admission(not retry, retry)


class SettingsAdmission:
    def __init__(self, url, namespace):
        self.client = Redis.from_url(url, socket_connect_timeout=2, socket_timeout=2)
        self.namespace = namespace

    def admit(self, account_id, workspace_id, source):
        values = (("account_workspace", f"{account_id}:{workspace_id}"), ("source", source))
        keys = [
            f"{self.namespace}:{scope}:{salted_hmac('workspace.settings.limit', value).hexdigest()}"
            for scope, value in values
        ]
        args = [
            number for scope, _ in values for number in settings.WORKSPACE_SETTINGS_LIMITS[scope]
        ]
        try:
            retry = int(self.client.eval(ADMIT, len(keys), *keys, *args))
        except RedisError as error:
            raise Unavailable from error
        return Admission(not retry, retry)
