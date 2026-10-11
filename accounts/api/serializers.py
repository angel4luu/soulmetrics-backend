from rest_framework import serializers

from accounts.models import CustomUser
from accounts.services import register_user


class RegisterSerializer(serializers.ModelSerializer):
    password = serializers.CharField(write_only=True)

    class Meta:
        model = CustomUser
        fields = ("id", "username", "email", "password", "age", "occupation")

    def create(self, validated_data):
        return register_user(validated_data)


class ProfileSerializer(serializers.ModelSerializer):
    class Meta:
        model = CustomUser
        fields = ("id", "username", "email", "age", "occupation")


class MessageSerializer(serializers.Serializer):
    message = serializers.CharField()
