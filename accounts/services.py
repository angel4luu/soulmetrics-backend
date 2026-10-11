from rest_framework_simplejwt.tokens import RefreshToken

from accounts.models import CustomUser


def register_user(validated_data):
    return CustomUser.objects.create_user(
        username=validated_data["username"],
        email=validated_data.get("email"),
        password=validated_data["password"],
        age=validated_data.get("age"),
        occupation=validated_data.get("occupation"),
    )


def update_demographics(user, data):
    # Preserve PUT's existing partial-update semantics and ignored extra fields.
    user.age = data.get("age", user.age)
    user.occupation = data.get("occupation", user.occupation)
    user.save()


def blacklist_refresh_token(token):
    RefreshToken(token).blacklist()
