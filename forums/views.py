from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_http_methods, require_POST

from accounts.roles import is_league_admin, require_league_admin
from chat.moderation import delete_post, moderate, report_form
from teams.models import Sport

from .forms import ReplyForm, TopicForm
from .models import Reply, Topic
from .selectors import topics_with_reply_counts

TOPICS_PER_PAGE = 20
GENERAL_FILTER = "general"


@login_required
def topic_list(request):
    topics = topics_with_reply_counts()
    sports = Sport.objects.order_by("name")

    # The filter is "" (all), "general" (no sport) or a sport id.
    selected = request.GET.get("sport", "")
    selected_label = ""
    if selected == GENERAL_FILTER:
        topics = topics.filter(sport__isnull=True)
        selected_label = "General"
    elif selected.isdecimal() and (sport := sports.filter(pk=int(selected)).first()):
        topics = topics.filter(sport=sport)
        selected_label = sport.name
    else:
        selected = ""

    page_obj = Paginator(topics, TOPICS_PER_PAGE).get_page(request.GET.get("page"))
    return render(
        request,
        "forums/topic_list.html",
        {
            "page_obj": page_obj,
            "sports": sports,
            "selected": selected,
            "selected_label": selected_label,
            "general_filter": GENERAL_FILTER,
        },
    )


@login_required
def topic_create(request):
    form = TopicForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        topic = form.save(commit=False)
        topic.author = request.user
        topic.save()
        messages.success(request, "Topic posted.")
        return redirect("forums:detail", pk=topic.pk)
    return render(request, "forums/topic_form.html", {"form": form})


@login_required
def topic_detail(request, pk):
    topic = get_object_or_404(Topic.objects.select_related("author", "sport"), pk=pk)
    form = ReplyForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        reply = form.save(commit=False)
        reply.topic = topic
        reply.author = request.user
        reply.save()
        messages.success(request, "Reply posted.")
        return redirect("forums:detail", pk=topic.pk)
    return render(
        request,
        "forums/topic_detail.html",
        {
            "topic": topic,
            "replies": topic.replies.select_related("author"),
            "form": form,
            "can_moderate": is_league_admin(request.user),
        },
    )


@login_required
@require_POST
def topic_delete(request, pk):
    require_league_admin(request.user, "Only League Admins can moderate forum posts.")
    topic = get_object_or_404(Topic, pk=pk)
    delete_post(request, topic)
    messages.success(request, "Topic deleted.")
    return redirect("forums:list")


@login_required
@require_POST
def reply_delete(request, pk, reply_pk):
    require_league_admin(request.user, "Only League Admins can moderate forum posts.")
    topic = get_object_or_404(Topic, pk=pk)
    reply = get_object_or_404(topic.replies, pk=reply_pk)
    delete_post(request, reply)
    messages.success(request, "Reply deleted.")
    return redirect("forums:detail", pk=topic.pk)


@login_required
@require_http_methods(["GET", "POST"])
def topic_report(request, pk):
    topic = get_object_or_404(Topic, pk=pk)
    return report_form(
        request, topic, "Topic", reverse("forums:detail", args=[topic.pk])
    )


@login_required
@require_http_methods(["GET", "POST"])
def reply_report(request, pk, reply_pk):
    topic = get_object_or_404(Topic, pk=pk)
    reply = get_object_or_404(topic.replies, pk=reply_pk)
    return_url = reverse("forums:detail", args=[topic.pk])
    return report_form(request, reply, "Reply", return_url)


@login_required
@require_POST
def topic_moderate(request, pk):
    require_league_admin(request.user, "Only League Admins can moderate forum posts.")
    return moderate(request, get_object_or_404(Topic, pk=pk), "Topic")


@login_required
@require_POST
def reply_moderate(request, reply_pk):
    require_league_admin(request.user, "Only League Admins can moderate forum posts.")
    return moderate(request, get_object_or_404(Reply, pk=reply_pk), "Reply")
