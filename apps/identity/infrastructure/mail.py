import smtplib

from django.conf import settings
from django.core.mail import send_mail

from apps.identity.application.ports import DependencyUnavailable


class DjangoMail:
    def send(self, address, code, locale):
        if not settings.REGISTRATION_MAIL_ENABLED:
            raise DependencyUnavailable
        if locale == "ar":
            subject = "رمز التحقق من حساب مودورا"
            body = f"رمز التحقق الخاص بك:\n\n{code}\n\nينتهي الرمز بعد 15 دقيقة."
        else:
            subject = "Your Modora verification code"
            body = f"Your verification code:\n\n{code}\n\nThis code expires in 15 minutes."
        try:
            send_mail(subject, body, settings.DEFAULT_FROM_EMAIL, [address], fail_silently=False)
        except (OSError, smtplib.SMTPException) as error:
            raise DependencyUnavailable from error

    def send_recovery_code(self, address, code, locale):
        if locale == "ar":
            subject = "رمز استعادة حساب مودورا"
            body = f"رمز استعادة كلمة المرور:\n\n{code}\n\nينتهي الرمز بعد 15 دقيقة. تجاهل الرسالة إذا لم تطلبها."
        else:
            subject = "Your Modora recovery code"
            body = f"Your password recovery code:\n\n{code}\n\nThis code expires in 15 minutes. Ignore this email if you did not request it."
        self.send_message(subject, body, address)

    def send_reset_notice(self, address, locale, reset_at):
        from datetime import UTC

        from apps.identity.infrastructure.recovery_config import report_address

        reply_to = report_address()
        if not reply_to:
            raise DependencyUnavailable
        timestamp = reset_at.astimezone(UTC).strftime("%Y-%m-%d %H:%M UTC")
        if locale == "ar":
            subject = "تم تغيير كلمة مرور مودورا"
            body = f"تم تغيير كلمة مرور حسابك في {timestamp}. إذا لم تطلب ذلك، رد على هذه الرسالة للإبلاغ."
        else:
            subject = "Your Modora password was reset"
            body = f"Your account password was reset at {timestamp}. If this was unexpected, reply to this email to report it."
        self.send_message(subject, body, address, reply_to=[reply_to])

    @staticmethod
    def send_message(subject, body, address, reply_to=None):
        from django.core.mail import EmailMessage

        if not settings.REGISTRATION_MAIL_ENABLED:
            raise DependencyUnavailable
        try:
            EmailMessage(
                subject, body, settings.DEFAULT_FROM_EMAIL, [address], reply_to=reply_to
            ).send(fail_silently=False)
        except (OSError, smtplib.SMTPException) as error:
            raise DependencyUnavailable from error
