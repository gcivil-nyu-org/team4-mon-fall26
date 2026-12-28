"""Reports and moderation for chat messages, forum posts and match comments."""

from django.contrib import messages
from django.shortcuts import redirect, render

from audit.models import AuditLog
from forums.forms import ReportReasonForm
from forums.selectors import flagged_replies, flagged_topics
from matches.models import MatchComment

from .models import Conversation, Message
from .names import conversation_label


def flagged_messages():
    """Reported chat messages for the moderation queue."""
    return (
        Message.objects.filter(is_flagged=True, is_hidden=False)
        .select_related("conversation__team", "author")
        .prefetch_related("conversation__memberships__user")
    )


def flagged_comments():
    """Reported match comments for the moderation queue, newest first."""
    return (
        MatchComment.objects.filter(is_flagged=True)
        .select_related("author", "match__home_team", "match__away_team")
        .order_by("-created_at", "-pk")
    )


def flagged_content():
    """The moderation queue's rows, keyed by the name its template uses."""
    return {
        "flagged": flagged_messages(),
        "flagged_topics": flagged_topics(),
        "flagged_replies": flagged_replies(),
        "flagged_comments": flagged_comments(),
    }


def flagged_total():
    """How many rows the moderation queue lists. One COUNT per section."""
    return sum(rows.count() for rows in flagged_content().values())


def queue_label(conversation):
    """What the moderation queue calls one conversation."""
    if conversation.kind == Conversation.Kind.TEAM:
        return conversation.team.name
    if conversation.kind == Conversation.Kind.DIRECT:
        return "Direct message"
    return f"Group: {conversation_label(conversation, None)}"


def delete_post(request, instance):
    """Delete a topic, reply or match comment for a League Admin and write the audit row.

    Forum posts are not audit-watched models, so each admin delete logs here.
    """
    AuditLog.objects.create(
        actor=request.user,
        action=AuditLog.Action.DELETED,
        object_type=type(instance).__name__,
        object_id=str(instance.pk),
        object_repr=str(instance)[:200],
    )
    instance.delete()


def report_form(request, instance, label, return_url):
    if instance.author_id == request.user.pk:
        messages.error(request, "You can't report your own post.")
        return redirect(return_url)
    if instance.is_flagged:
        messages.info(request, f"This {label.lower()} is already reported.")
        return redirect(return_url)

    form = ReportReasonForm(request.POST if request.method == "POST" else None)
    if request.method == "POST" and form.is_valid():
        instance.is_flagged = True
        instance.report_reason = form.cleaned_data["reason"]
        instance.save(update_fields=["is_flagged", "report_reason"])
        messages.success(request, f"{label} reported for League Admin review.")
        return redirect(return_url)

    return render(
        request,
        "reports/report.html",
        {
            "form": form,
            "content_type": label.lower(),
            "content_author": instance.author,
            "content_title": getattr(instance, "title", ""),
            "content_body": instance.body,
            "cancel_url": return_url,
        },
    )


def moderate(request, instance, label):
    """Preserve hidden chat history. Public posts can be deleted with an audit row."""
    action = request.POST.get("action")
    is_message = isinstance(instance, Message)
    if action == "dismiss" or (is_message and action == "hide"):
        fields = ["is_flagged", "report_reason"]
        instance.is_flagged = False
        instance.report_reason = ""
        result = "Report dismissed."
        if action == "hide":
            instance.is_hidden = True
            fields.append("is_hidden")
            result = f"Message hidden from {queue_label(instance.conversation)}."
        instance.save(update_fields=fields)
        messages.success(request, result)
    elif not is_message and action == "delete":
        delete_post(request, instance)
        messages.success(request, f"{label} deleted.")
    else:
        choice = "hide" if is_message else "delete"
        messages.error(request, f"Choose dismiss or {choice}.")
    return redirect("chat:moderation_queue")
