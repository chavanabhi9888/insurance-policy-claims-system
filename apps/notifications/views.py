from rest_framework import generics, serializers

from .models import Notification


class NotificationSerializer(serializers.ModelSerializer):
    class Meta:
        model = Notification
        fields = ["id", "channel", "template", "subject", "body", "status", "sent_at", "created_at"]


class NotificationListView(generics.ListAPIView):
    serializer_class = NotificationSerializer
    filterset_fields = ["channel", "status", "template"]

    def get_queryset(self):
        return Notification.objects.filter(user_id=self.request.user.pk)
