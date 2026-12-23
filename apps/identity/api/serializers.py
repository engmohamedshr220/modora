from rest_framework import serializers


class RegistrationSerializer(serializers.Serializer):
    email = serializers.CharField(max_length=254, trim_whitespace=False)

    def to_internal_value(self, data):
        if not isinstance(data, dict) or set(data) != set(self.fields):
            raise serializers.ValidationError("Invalid fields")
        if any(not isinstance(value, str) for value in data.values()):
            raise serializers.ValidationError("Invalid fields")
        return super().to_internal_value(data)


class CompletionSerializer(RegistrationSerializer):
    code = serializers.CharField(max_length=64, trim_whitespace=False)
    password = serializers.CharField(max_length=256, trim_whitespace=False, write_only=True)


class SignInSerializer(RegistrationSerializer):
    password = serializers.CharField(max_length=256, trim_whitespace=False, write_only=True)


class SessionActionSerializer(serializers.Serializer):
    def to_internal_value(self, data):
        if not isinstance(data, dict) or data:
            raise serializers.ValidationError("Invalid fields")
        return {}


class RecoveryCompletionSerializer(RegistrationSerializer):
    code = serializers.CharField(
        max_length=64, trim_whitespace=False, allow_blank=True, write_only=True
    )
    password = serializers.CharField(
        max_length=256, trim_whitespace=False, allow_blank=True, write_only=True
    )
    password_confirmation = serializers.CharField(
        max_length=256, trim_whitespace=False, allow_blank=True, write_only=True
    )
