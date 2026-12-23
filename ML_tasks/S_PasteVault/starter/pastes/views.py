"""Authentication is a completed example. Core exam endpoints remain candidate work."""
from datetime import date, datetime, time, timedelta, timezone as dt_timezone

from django.contrib.auth import authenticate
from django.db import transaction
from django.db.models import Q, Count
from django.db.models.functions import TruncDate
from django.utils import timezone
from rest_framework import status
from rest_framework.authtoken.models import Token
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from .visibility import may_read

from .models import (
    Paste,
    Comment,
    AuditEvent,
    CommentCreationEvent,
)

from .serializers import (
    RegistrationSerializer,
    LoginSerializer,
    PasteResponseSerializer,
    PasteWriteSerializer,
    CommentResponseSerializer,
    CommentWriteSerializer,
)
from .pagination import (
    SpecAPIException,
    PastePagination, 
)


def _format_errors(errors):
        if not isinstance(errors, dict):
            return str(errors)

        messages = []
        for field, field_errors in errors.items():
            text = ', '.join(str(e) for e in field_errors) if isinstance(field_errors, list) else str(field_errors)
            messages.append(text if field == 'non_field_errors' else f'{field}: {text}')

        return '; '.join(messages)


class HealthView(APIView):
    permission_classes = [AllowAny]
    def get(self, request):
        return Response({'status': 'ok', 'service': 'pastevault'})


class RegisterView(APIView):
    permission_classes = [AllowAny]
    def post(self, request):
        serializer = RegistrationSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = serializer.save()
        return Response({'id': user.id, 'username': user.username}, status=status.HTTP_201_CREATED)


class LoginView(APIView):
    permission_classes = [AllowAny]
    def post(self, request):
        serializer = LoginSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = authenticate(request, **serializer.validated_data)
        if user is None or not user.is_active:
            return Response({'code': 'INVALID_CREDENTIALS', 'detail': 'Invalid username or password'}, status=401)
        token, _ = Token.objects.get_or_create(user=user)
        return Response({'token': token.key, 'token_type': 'Token'})


class BaseAPIView(APIView):
    permission_classes = [AllowAny]

    def _record_audit_event(self, actor, paste_id, action):
        return AuditEvent.objects.create(
            actor=actor,
            paste_uuid=paste_id,
            action=action,
        )

    def _require_authenticated(self, request, detail):
        if not request.user or not request.user.is_authenticated:
            raise SpecAPIException(
                code='AUTHENTICATION_REQUIRED',
                detail=detail,
                status_code=status.HTTP_401_UNAUTHORIZED,
            )

    def _validate_serializer(self, serializer):
        if not serializer.is_valid():
            raise SpecAPIException(
                code='VALIDATION_ERROR',
                detail=_format_errors(serializer.errors),
                status_code=status.HTTP_400_BAD_REQUEST,
            )
        
        return serializer

    def _parse_bool_param(self, request, name, default=False):
        raw = request.query_params.get(name)
        if raw is None:
            return default

        normalized = raw.strip().lower()
        if normalized == 'true':
            return True
        if normalized == 'false':
            return False

        raise SpecAPIException(
            code='INVALID_QUERY_PARAM',
            detail=f'Invalid value for "{name}". Must be "true" or "false"',
            status_code=status.HTTP_400_BAD_REQUEST,
        )

    def _can_read(self, paste, user, *, direct_link=True):
        is_author = bool(
            user and 
            user.is_authenticated and 
            paste.author_id == user.id)
        
        is_expired = (
            paste.expires_at is not None and 
            paste.expires_at <= timezone.now()
        )
        
        return may_read(
            paste.visibility,
            is_author=is_author,
            is_expired=is_expired,
            direct_link=direct_link,
        )

    def _get_paste_or_404(self, paste_id):
        paste = Paste.objects.select_related('author').filter(id=paste_id).first()
        if paste is None:
            raise SpecAPIException(
                code='NOT_FOUND',
                detail='Paste not found',
                status_code=status.HTTP_404_NOT_FOUND,
            )
        
        return paste

    def _get_readable_paste_or_404(self, paste_id, user):
        paste = self._get_paste_or_404(paste_id)

        if not self._can_read(paste, user, direct_link=True):
            raise SpecAPIException(
                code='NOT_FOUND',
                detail='Paste not found',
                status_code=status.HTTP_404_NOT_FOUND,
            )
        
        return paste


class ExamEndpoint(BaseAPIView):
    def _not_implemented(self, method):
        raise SpecAPIException(
            code='NOT_IMPLEMENTED',
            detail=f'Implement {method}',
            status_code=status.HTTP_501_NOT_IMPLEMENTED,
        )

    def get(self, request, *args, **kwargs):
        self._not_implemented('GET')

    def post(self, request, *args, **kwargs):
        self._not_implemented('POST')

    def patch(self, request, *args, **kwargs):
        self._not_implemented('PATCH')

    def delete(self, request, *args, **kwargs):
        self._not_implemented('DELETE')


class PasteListCreateView(BaseAPIView):
    def get(self, request, *args, **kwargs):
        mine = self._parse_bool_param(request, 'mine', default=False)
        if mine:
            self._require_authenticated(
                request,
                'Authentication is required when mine=true'
            )

        now = timezone.now()
        queryset = (
            Paste.objects.select_related('author')
            .filter(Q(expires_at__isnull=True) | Q(expires_at__gt=now))
        )

        if mine:
            queryset = queryset.filter(author=request.user)
        else:
            queryset = queryset.filter(visibility='PUBLIC')

        q = request.query_params.get('q')
        if q:
            queryset = queryset.filter(title__icontains=q)

        queryset = queryset.order_by('-created_at', 'id')

        paginator = PastePagination()
        page = paginator.paginate_queryset(queryset, request, view=self)
        serializer = PasteResponseSerializer(page, many=True)
        
        return paginator.get_paginated_response(serializer.data)

    def post(self, request, *args, **kwargs):
        self._require_authenticated(
            request,
            'Authentication is required to create a paste'
        )

        serializer = self._validate_serializer(PasteWriteSerializer(data=request.data))

        with transaction.atomic():
            paste = serializer.save(author=request.user)
            self._record_audit_event(
                actor=request.user,
                paste_id=paste.id,
                action=AuditEvent.Action.CREATED,
            )

        return Response(
            PasteResponseSerializer(paste).data,
            status=status.HTTP_201_CREATED,
        )


class PasteDetailView(BaseAPIView):
    def get(self, request, paste_id, *args, **kwargs):
        paste = self._get_readable_paste_or_404(paste_id, request.user)
        
        return Response(
            PasteResponseSerializer(paste).data,
            status=status.HTTP_200_OK,
        )

    def patch(self, request, paste_id, *args, **kwargs):
        self._require_authenticated(
            request,
            'Authentication is required to update a paste'
        )

        paste = self._get_readable_paste_or_404(paste_id, request.user)

        if paste.author_id != request.user.id:
            raise SpecAPIException(
                code='PERMISSION_DENIED',
                detail='You do not have permission to modify this paste',
                status_code=status.HTTP_403_FORBIDDEN,
            )

        serializer = self._validate_serializer(
            PasteWriteSerializer(paste, data=request.data, partial=True)
        )

        with transaction.atomic():
            paste = serializer.save()
            self._record_audit_event(
                actor=request.user,
                paste_id=paste.id,
                action=AuditEvent.Action.UPDATED,
            )

        return Response(
            PasteResponseSerializer(paste).data,
            status=status.HTTP_200_OK,
        )


    def delete(self, request, paste_id, *args, **kwargs):
        self._require_authenticated(
            request,
            'Authentication is required to delete a paste'
        )
        paste = self._get_paste_or_404(paste_id)

        if paste.author_id != request.user.id:
            if not self._can_read(paste, request.user, direct_link=True):
                raise SpecAPIException(
                    code='NOT_FOUND',
                    detail='Paste not found',
                    status_code=status.HTTP_404_NOT_FOUND,
                )
            
            raise SpecAPIException(
                code='PERMISSION_DENIED',
                detail='You do not have permission to delete this paste',
                status_code=status.HTTP_403_FORBIDDEN,
            )

        paste_uuid = paste.id

        with transaction.atomic():
            paste.delete()
            self._record_audit_event(
                actor=request.user,
                paste_id=paste_uuid,
                action=AuditEvent.Action.DELETED,
            )

        return Response(status=status.HTTP_204_NO_CONTENT)


class PasteCommentsView(BaseAPIView):
    def get(self, request, paste_id, *args, **kwargs):
        paste = self._get_readable_paste_or_404(paste_id, request.user)
        comments = paste.comments.order_by('created_at', 'id')
        
        serializer = CommentResponseSerializer(comments, many=True)

        return Response(serializer.data, status=status.HTTP_200_OK)


    def post(self, request, paste_id, *args, **kwargs):
        self._require_authenticated(
            request,
            'Authentication is required to create a comment'
        )

        paste = self._get_readable_paste_or_404(paste_id, request.user)

        serializer = self._validate_serializer(CommentWriteSerializer(data=request.data))

        with transaction.atomic():
            comment = serializer.save(paste=paste, author=request.user)
            CommentCreationEvent.objects.create(
                actor=request.user,
                comment_id_snapshot=comment.id,
            )

        return Response(
            CommentResponseSerializer(comment).data,
            status=status.HTTP_201_CREATED,
        )


class CommentDetailView(BaseAPIView): 
    def delete(self, request, comment_id, *args, **kwargs):
        self._require_authenticated(
            request,
            'Authentication is required to delete a comment'
        )

        comment = Comment.objects.select_related('paste').filter(id=comment_id).first()
        if comment is None:
            raise SpecAPIException(
                code='NOT_FOUND',
                detail='Comment not found',
                status_code=status.HTTP_404_NOT_FOUND,
            )

        can_delete = (
            comment.author_id == request.user.id or
            comment.paste.author_id == request.user.id
        )

        if not can_delete:
            if not self._can_read(comment.paste, request.user, direct_link=True):
                raise SpecAPIException(
                    code='NOT_FOUND',
                    detail='Comment not found',
                    status_code=status.HTTP_404_NOT_FOUND,
                )
            
            raise SpecAPIException(
                code='PERMISSION_DENIED',
                detail='You do not have permission to delete this comment',
                status_code=status.HTTP_403_FORBIDDEN,
            )

        comment.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class DailyReportView(BaseAPIView):
    MAX_RANGE_DAYS = 31

    def _parse_date_param(self, request, name):
        raw = request.query_params.get(name)
        if not raw:
            raise SpecAPIException(
                code='MISSING_QUERY_PARAM',
                detail=f'Missing required query parameter "{name}"',
                status_code=status.HTTP_400_BAD_REQUEST,
            )

        try:
            parsed = datetime.strptime(raw, '%Y-%m-%d').date()
        except ValueError:
            parsed = None

        if parsed is None or parsed.isoformat() != raw:
            raise SpecAPIException(
                code='INVALID_QUERY_PARAM',
                detail=f'Invalid value for "{name}". Must be in YYYY-MM-DD format',
                status_code=status.HTTP_400_BAD_REQUEST,
            )

        return parsed

    def get(self, request, *args, **kwargs):
        self._require_authenticated(
            request,
            'Authentication is required to access the daily report'
        )

        start_date = self._parse_date_param(request, 'from')
        end_date = self._parse_date_param(request, 'to')

        if start_date > end_date:
            raise SpecAPIException(
                code='INVALID_QUERY_PARAM',
                detail='Invalid date range: "from" date must be before "to" date',
                status_code=status.HTTP_400_BAD_REQUEST,
            )

        total_days = (end_date - start_date).days + 1

        if total_days > self.MAX_RANGE_DAYS:
            raise SpecAPIException(
                code='INVALID_QUERY_PARAM',
                detail=f'Date range exceeds maximum of {self.MAX_RANGE_DAYS} days',
                status_code=status.HTTP_400_BAD_REQUEST,
            )

        start_dt = datetime.combine(
            start_date, time.min,
            tzinfo=dt_timezone.utc
        )
        end_dt_exclusive = datetime.combine(
            end_date + timedelta(days=1),
            time.min,
            tzinfo=dt_timezone.utc,
        )

        paste_rows = (
            AuditEvent.objects.filter(
                action=AuditEvent.Action.CREATED,
                created_at__gte=start_dt,
                created_at__lt=end_dt_exclusive,
            )
            .annotate(day=TruncDate('created_at', tzinfo=dt_timezone.utc))
            .values('day')
            .annotate(count=Count('id'))
            .order_by('day')
        )

        paste_counts = {row['day']: row['count'] for row in paste_rows}

        comment_rows = (
            CommentCreationEvent.objects.filter(
                created_at__gte=start_dt,
                created_at__lt=end_dt_exclusive,
            )
            .annotate(day=TruncDate('created_at', tzinfo=dt_timezone.utc))
            .values('day')
            .annotate(count=Count('id'))
            .order_by('day')
        )

        comment_counts = {row['day']: row['count'] for row in comment_rows}

        days = []
        for offset in range(total_days):
            day = start_date + timedelta(days=offset)
            days.append({
                'date': day.isoformat(),
                'pastes_created': paste_counts.get(day, 0),
                'comments_created': comment_counts.get(day, 0),
            })

        return Response(
            {
                'from': start_date.isoformat(),
                'to': end_date.isoformat(),
                'timezone': 'UTC',
                'days': days,
            },
            status=status.HTTP_200_OK,
        )
