from rest_framework import serializers

from .models import AccessAttempt, AccessPolicy, Attendance, AttendanceEvent


class EntryRequestSerializer(serializers.Serializer):
    establishment_id = serializers.UUIDField()
    client_id = serializers.UUIDField()
    method = serializers.ChoiceField(
        choices=Attendance.EntryMethod.choices,
        default=Attendance.EntryMethod.MANUAL,
    )
    idempotency_key = serializers.CharField(max_length=100)
    comment = serializers.CharField(max_length=1000, required=False, allow_blank=True)


class ExceptionalEntryRequestSerializer(EntryRequestSerializer):
    exceptional_reason = serializers.CharField(
        max_length=500,
        required=False,
        allow_blank=True,
    )


class AccessCheckRequestSerializer(serializers.Serializer):
    establishment_id = serializers.UUIDField()
    client_id = serializers.UUIDField()
    method = serializers.ChoiceField(
        choices=Attendance.EntryMethod.choices,
        default=Attendance.EntryMethod.MANUAL,
    )


class ExitRequestSerializer(serializers.Serializer):
    establishment_id = serializers.UUIDField()
    client_id = serializers.UUIDField()


class AttendanceCorrectionSerializer(serializers.Serializer):
    checked_out_at = serializers.DateTimeField()
    reason = serializers.CharField(max_length=500)

    def validate_reason(self, value):
        value = value.strip()
        if not value:
            raise serializers.ValidationError("Un motif est obligatoire.")
        return value


class AttendanceListSerializer(serializers.ModelSerializer):
    organization_id = serializers.UUIDField(read_only=True)
    client_id = serializers.UUIDField(read_only=True)
    subscription_id = serializers.UUIDField(read_only=True, allow_null=True)
    client_code = serializers.CharField(source="client.code", read_only=True)
    client_first_name = serializers.CharField(
        source="client.first_name",
        read_only=True,
    )
    client_last_name = serializers.CharField(
        source="client.last_name",
        read_only=True,
    )
    establishment_id = serializers.UUIDField(read_only=True)
    establishment_name = serializers.CharField(
        source="establishment.name",
        read_only=True,
    )
    entry_agent_name = serializers.CharField(
        source="entry_agent.get_full_name",
        read_only=True,
        allow_null=True,
    )
    exit_agent_name = serializers.CharField(
        source="exit_agent.get_full_name",
        read_only=True,
        allow_null=True,
    )

    class Meta:
        model = Attendance
        fields = [
            "id",
            "organization_id",
            "establishment_id",
            "establishment_name",
            "client_id",
            "client_code",
            "client_first_name",
            "client_last_name",
            "subscription_id",
            "checked_in_at",
            "checked_out_at",
            "status",
            "entry_method",
            "entry_agent",
            "entry_agent_name",
            "exit_agent",
            "exit_agent_name",
            "is_exceptional",
            "exceptional_reason",
            "comment",
            "created_at",
            "updated_at",
        ]


class AccessAttemptSerializer(serializers.ModelSerializer):
    organization_id = serializers.UUIDField(read_only=True)
    establishment_id = serializers.UUIDField(read_only=True)
    client_id = serializers.UUIDField(read_only=True, allow_null=True)
    attendance_id = serializers.UUIDField(read_only=True, allow_null=True)
    actor_id = serializers.UUIDField(read_only=True, allow_null=True)
    client_code = serializers.CharField(
        source="client.code",
        read_only=True,
        allow_null=True,
    )
    client_first_name = serializers.CharField(
        source="client.first_name",
        read_only=True,
        allow_null=True,
    )
    client_last_name = serializers.CharField(
        source="client.last_name",
        read_only=True,
        allow_null=True,
    )
    establishment_name = serializers.CharField(
        source="establishment.name",
        read_only=True,
    )

    class Meta:
        model = AccessAttempt
        fields = [
            "id",
            "organization_id",
            "establishment_id",
            "establishment_name",
            "client_id",
            "client_code",
            "client_first_name",
            "client_last_name",
            "attendance_id",
            "attempted_at",
            "result",
            "attempt_type",
            "reason",
            "message",
            "method",
            "is_exceptional",
            "actor_id",
            "metadata",
        ]


class AttendanceEventSerializer(serializers.ModelSerializer):
    actor_id = serializers.UUIDField(read_only=True, allow_null=True)

    class Meta:
        model = AttendanceEvent
        fields = [
            "id",
            "event_type",
            "actor_id",
            "old_values",
            "new_values",
            "reason",
            "occurred_at",
        ]


class AccessPolicySerializer(serializers.ModelSerializer):
    establishment_id = serializers.UUIDField(read_only=True)

    class Meta:
        model = AccessPolicy
        fields = [
            "id",
            "establishment_id",
            "allow_multiple_daily_entries",
            "minimum_minutes_between_entries",
            "allow_exceptional_entries",
            "exceptional_reason_required",
            "require_exit_recording",
            "max_presence_minutes",
            "enforce_opening_hours",
            "opening_time",
            "closing_time",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "establishment_id", "created_at", "updated_at"]

    def validate(self, attrs):
        attrs = super().validate(attrs)
        enforce_hours = attrs.get(
            "enforce_opening_hours",
            getattr(self.instance, "enforce_opening_hours", False),
        )
        opening_time = attrs.get(
            "opening_time",
            getattr(self.instance, "opening_time", None),
        )
        closing_time = attrs.get(
            "closing_time",
            getattr(self.instance, "closing_time", None),
        )
        if enforce_hours and (opening_time is None or closing_time is None):
            raise serializers.ValidationError(
                {"opening_time": "Les deux heures sont requises pour activer la règle."}
            )
        if not enforce_hours:
            if (
                attrs.get("opening_time", opening_time) is not None
                or attrs.get("closing_time", closing_time) is not None
            ):
                if "enforce_opening_hours" not in attrs:
                    raise serializers.ValidationError(
                        {"enforce_opening_hours": "Activez la règle avant de configurer les heures."}
                    )
                attrs["opening_time"] = None
                attrs["closing_time"] = None
        return attrs


class MemberSearchSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    code = serializers.CharField()
    first_name = serializers.CharField()
    last_name = serializers.CharField()
    profile_photo = serializers.CharField(allow_null=True)
    status = serializers.CharField()
    subscription_status = serializers.CharField(allow_null=True)
    subscription_end_date = serializers.DateField(allow_null=True)
    currently_present = serializers.BooleanField()
    access_allowed = serializers.BooleanField()
    access_reason = serializers.CharField()
    access_message = serializers.CharField()

