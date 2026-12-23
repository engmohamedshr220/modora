from kombu.exceptions import OperationalError

from apps.identity.application.ports import DependencyUnavailable


class CeleryPublisher:
    def publish(self, generation):
        from apps.identity.tasks import deliver

        try:
            deliver.apply_async(args=[generation], expires=60, ignore_result=True, retry=False)
        except (OperationalError, OSError) as error:
            raise DependencyUnavailable from error


class RecoveryPublisher:
    def publish(self, generation):
        from apps.identity.tasks import deliver_recovery

        try:
            deliver_recovery.apply_async(
                args=[generation], expires=60, ignore_result=True, retry=False
            )
        except (OperationalError, OSError) as error:
            raise DependencyUnavailable from error
