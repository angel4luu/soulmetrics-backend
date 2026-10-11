from django.http import HttpResponse
from rest_framework import generics, status
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from assessments.api.serializers import (
    EmptyPersonalityProfileSerializer,
    PersonalityProfileSerializer,
    PredictionHistorySerializer,
    PredictionInputSerializer,
    PredictionResultSerializer,
)
from assessments.models import PersonalityProfile
from assessments.services.predictions import PredictionService, get_prediction_history
from assessments.services.profiles import get_personality_profile
from assessments.services.questions import get_test_questions
from assessments.services.reports import build_personality_report


class QuestionsView(APIView):
    permission_classes = (AllowAny,)

    def get(self, request):
        return Response(get_test_questions(), status=status.HTTP_200_OK)


class PredictionView(APIView):
    permission_classes = (IsAuthenticated,)

    def post(self, request, *args, **kwargs):
        serializer = PredictionInputSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
        try:
            history = PredictionService().get_prediction(
                request.user, serializer.validated_data
            )
            return Response(
                PredictionResultSerializer(history).data, status=status.HTTP_200_OK
            )
        except Exception as exc:
            return Response({"error": str(exc)}, status=status.HTTP_400_BAD_REQUEST)


class HistoryView(generics.ListAPIView):
    permission_classes = (IsAuthenticated,)
    serializer_class = PredictionHistorySerializer

    def get(self, request):
        history = get_prediction_history(request.user)
        page = self.paginate_queryset(history)
        if page is not None:
            return self.get_paginated_response(
                self.get_serializer(page, many=True).data
            )
        return Response(
            self.get_serializer(history, many=True).data, status=status.HTTP_200_OK
        )


class PersonalityProfileView(APIView):
    permission_classes = (IsAuthenticated,)

    def get(self, request):
        profile = get_personality_profile(request.user)
        serializer = (
            PersonalityProfileSerializer(profile)
            if profile is not None
            else EmptyPersonalityProfileSerializer({})
        )
        return Response(serializer.data, status=status.HTTP_200_OK)


class PersonalityProfileExportView(APIView):
    permission_classes = (IsAuthenticated,)

    def get(self, request):
        try:
            profile = PersonalityProfile.objects.get(user=request.user)
        except PersonalityProfile.DoesNotExist:
            return Response({"error": "Profile not found"}, status=404)
        response = HttpResponse(
            build_personality_report(profile), content_type="application/pdf"
        )
        response["Content-Disposition"] = (
            'attachment; filename="personality_report.pdf"'
        )
        return response
