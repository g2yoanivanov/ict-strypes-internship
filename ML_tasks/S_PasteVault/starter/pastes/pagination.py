from django.core.paginator import InvalidPage
from rest_framework import status
from rest_framework.exceptions import (
    ValidationError,
    APIException
)
from rest_framework.response import Response
from rest_framework.pagination import PageNumberPagination


class SpecAPIException(APIException):
    def __init__(self, code, detail, status_code = status.HTTP_400_BAD_REQUEST):
        self.status_code = status_code
        self.detail = {'code': code, 'detail': detail}


class PastePagination(PageNumberPagination):
    page_size = 20
    page_size_query_param = 'page_size'
    max_page_size = 50

    def get_page_size(self, request):
        raw_page_size = request.query_params.get(self.page_size_query_param)
        if raw_page_size is None:
            return self.page_size

        try:
            page_size = int(raw_page_size)

        except (TypeError, ValueError):
            raise SpecAPIException(
                code='INVALID_PAGINATION',
                detail='page_size must be an integer between 1 and 50',
            )

        if page_size < 1 or page_size > self.max_page_size:
            raise SpecAPIException(
                code='INVALID_PAGINATION',
                detail='page_size must be between 1 and 50'
            )

        return page_size

    def paginate_queryset(self, queryset, request, view=None):
        page_size = self.get_page_size(request)
        if not page_size:
            return None

        raw_page_number = request.query_params.get(self.page_query_param, 1)
        try:
            page_number = int(raw_page_number)

        except (TypeError, ValueError):
            raise SpecAPIException(
                code='INVALID_PAGINATION',
                detail='page_size must be an integer of at least 1',
            )
        
        if page_number < 1:
            raise SpecAPIException(
                code='INVALID_PAGINATION',
                detail='page_size must be an integer of atleast 1',
            )

        self._page_number = page_number         
        paginator = self.django_paginator_class(queryset, page_size)
        self._total_count = paginator.count

        try:
            self.page = paginator.page(page_number)

        except InvalidPage:
            self.page = None
            return []

        return list(self.page)


    def get_paginated_response(self, data):
        return Response(
            {
                'count': getattr(self, '_total_count', 0),
                'page': getattr(self, '_page_number', 1),
                'results': data,
            },

            status=status.HTTP_200_OK,
        )
    