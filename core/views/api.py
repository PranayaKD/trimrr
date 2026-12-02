"""REST API views for owned link CRUD, pagination, and analytics stats."""
from django.db.models import Count, Q

from rest_framework import status
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from analytics.services import get_link_analytics
from core.ai.service import suggest_link_metadata
from core.models import ShortenedLink
from core.serializers import (
    AISuggestRequestSerializer,
    LinkCreateSerializer,
    LinkPagination,
    LinkSerializer,
    LinkUpdateSerializer,
)
from core.services.links import (
    create_authenticated_link,
    delete_owned_link,
    get_owned_link,
    update_owned_link,
)

_ALLOWED_SORTS = frozenset({'-created_at', 'created_at', '-total_clicks', 'total_clicks'})


class LinkListCreateAPIView(APIView):
    """List paginated user-owned links or create a new quota-checked link."""

    permission_classes = [IsAuthenticated]

    def get(self, request):
        links = ShortenedLink.objects.filter(owner=request.user)

        query = request.query_params.get('q', '').strip()
        if query:
            links = links.filter(
                Q(original_url__icontains=query)
                | Q(short_code__icontains=query)
                | Q(custom_alias__icontains=query)
                | Q(title__icontains=query)
            )

        raw_active = request.query_params.get('is_active')
        if raw_active is not None and raw_active.strip() != '':
            normalized_active = raw_active.strip().lower()
            if normalized_active == 'true':
                links = links.filter(is_active=True)
            elif normalized_active == 'false':
                links = links.filter(is_active=False)
            else:
                raise ValidationError({'is_active': ["Must be 'true' or 'false'."]})

        sort = (request.query_params.get('sort') or '-created_at').strip()
        if sort not in _ALLOWED_SORTS:
            raise ValidationError(
                {
                    'sort': [
                        "Invalid sort value. Allowed values: -created_at, created_at, -total_clicks, total_clicks."
                    ]
                }
            )

        links = links.annotate(total_clicks=Count('clicks')).order_by(sort, '-id')

        paginator = LinkPagination()
        page = paginator.paginate_queryset(links, request, view=self)
        serializer = LinkSerializer(page, many=True, context={'request': request})
        return paginator.get_paginated_response(serializer.data)

    def post(self, request):
        serializer = LinkCreateSerializer(data=request.data, context={'request': request})
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        link = create_authenticated_link(
            user=request.user,
            original_url=data['original_url'],
            custom_alias=data.get('custom_alias'),
            title=data.get('title', ''),
            expires_at=data.get('expires_at'),
            request=request,
        )
        # Newly created links have zero clicks; avoid an extra COUNT query during serialization.
        link.total_clicks = 0
        output = LinkSerializer(link, context={'request': request})
        return Response(output.data, status=status.HTTP_201_CREATED)


class LinkDetailAPIView(APIView):
    """Retrieve, partially update, or delete an owned link by short_code or custom_alias."""

    permission_classes = [IsAuthenticated]

    def get(self, request, short_code):
        link = get_owned_link(short_code, request.user)
        serializer = LinkSerializer(link, context={'request': request})
        return Response(serializer.data, status=status.HTTP_200_OK)

    def patch(self, request, short_code):
        link = get_owned_link(short_code, request.user)
        serializer = LinkUpdateSerializer(
            data=request.data,
            partial=True,
            context={'request': request},
        )
        serializer.is_valid(raise_exception=True)

        updated_link = update_owned_link(link, serializer.validated_data, request=request)
        output = LinkSerializer(updated_link, context={'request': request})
        return Response(output.data, status=status.HTTP_200_OK)

    def delete(self, request, short_code):
        link = get_owned_link(short_code, request.user)
        delete_owned_link(link)
        return Response(status=status.HTTP_204_NO_CONTENT)


class LinkStatsAPIView(APIView):
    """Return owner-scoped click analytics for a short_code or custom_alias."""

    permission_classes = [IsAuthenticated]

    def get(self, request, short_code):
        link = get_owned_link(short_code, request.user)
        return Response(get_link_analytics(link), status=status.HTTP_200_OK)


class AISuggestAPIView(APIView):
    """Generate schema-validated AI alias, title, and category suggestions."""

    permission_classes = [IsAuthenticated]
    throttle_scope = 'ai_suggest'

    def post(self, request):
        serializer = AISuggestRequestSerializer(
            data=request.data,
            context={'request': request},
        )
        serializer.is_valid(raise_exception=True)
        result = suggest_link_metadata(
            request.user,
            serializer.validated_data['url'],
            hint=serializer.validated_data.get('hint', ''),
            request=request,
        )
        return Response(result, status=status.HTTP_200_OK)
